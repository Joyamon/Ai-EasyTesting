from celery import shared_task, current_app
from django.contrib.auth.models import User
from django.utils import timezone
from django.core.mail import send_mail
from django.core.mail.message import sanitize_address
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.template.loader import render_to_string
from django.conf import settings
from celery.utils.log import get_task_logger
import traceback
import time
import asyncio
import smtplib
from datetime import timedelta
import sys
import os
from test_manager.model.models import TestRun, TestResult, TestCase, Project
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog

# 确保任务可以被正确导入
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 使用Celery专用的logger
logger = get_task_logger(__name__)


def _get_default_from_email():
    """Return a usable sender address from Django email settings."""
    candidates = [
        getattr(settings, "DEFAULT_FROM_EMAIL", ""),
        getattr(settings, "EMAIL_HOST_USER", ""),
    ]
    for candidate in candidates:
        email = (candidate or "").strip()
        if not email:
            continue
        try:
            sanitize_address(email, getattr(settings, "DEFAULT_CHARSET", "utf-8"))
        except (ValueError, TypeError):
            logger.warning(f"Invalid email sender ignored: {email}")
            continue
        return email
    return ""


def _clean_email_list(email_list):
    """Filter empty or invalid recipient addresses before calling send_mail."""
    valid_emails = []
    invalid_emails = []
    for email in email_list or []:
        address = (email or "").strip()
        if not address:
            continue
        try:
            validate_email(address)
        except ValidationError:
            invalid_emails.append(address)
            continue
        valid_emails.append(address)

    if invalid_emails:
        logger.warning(f"Invalid notification recipients ignored: {', '.join(invalid_emails)}")
    return valid_emails


def _log_email_failure(exc):
    """Log SMTP configuration context for common email delivery failures."""
    logger.error(f"发送邮件失败: {exc}")
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        logger.error(
            "SMTP server disconnected during send/login. "
            f"host={getattr(settings, 'EMAIL_HOST', '')}, "
            f"port={getattr(settings, 'EMAIL_PORT', '')}, "
            f"use_ssl={getattr(settings, 'EMAIL_USE_SSL', False)}, "
            f"use_tls={getattr(settings, 'EMAIL_USE_TLS', False)}. "
            "For QQ Mail, use an SMTP authorization code and usually EMAIL_PORT=465, "
            "EMAIL_USE_SSL=True, EMAIL_USE_TLS=False; or EMAIL_PORT=587 with STARTTLS."
        )

# Celery 任务日志文件（绝对路径）
_CELERY_LOG_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'logs', 'celery_task_log.txt'
)


def _write_task_log(msg: str):
    """安全写入 Celery 任务日志文件"""
    try:
        os.makedirs(os.path.dirname(_CELERY_LOG_FILE), exist_ok=True)
        with open(_CELERY_LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(f"{timezone.now().isoformat()} - {msg}\n")
    except Exception as e:
        print(f"无法写入日志文件: {e}")


# 显式定义任务名称，确保一致性
# 主要的定时任务执行函数
@shared_task(bind=True)
def execute_scheduled_test_suite(self, scheduled_task_id):
    """执行定时测试套件任务"""
    # 在函数开始就立即记录
    logger.info(f"[TASK STARTED] 定时任务开始执行: ID={scheduled_task_id}")
    print(f"[TASK STARTED] 定时任务开始执行: ID={scheduled_task_id}")
    _write_task_log(f"TASK STARTED: {scheduled_task_id}")

    # 导入模型（避免循环导入）
    try:

        logger.info("成功导入模型")
    except Exception as e:
        logger.error(f"导入模型失败: {e}")
        return {"success": False, "error": f"导入模型失败: {e}"}

    try:
        # 获取定时任务
        try:
            scheduled_task = ScheduledTask.objects.get(id=scheduled_task_id)
        except ScheduledTask.DoesNotExist:
            error_msg = f"定时任务不存在: ID={scheduled_task_id}"
            logger.error(error_msg)
            print(f"[ERROR] {error_msg}")
            return {"success": False, "error": error_msg}

        # 安全获取外键关联对象（通过 _id 字段判断避免 RelatedObjectDoesNotExist）
        test_suite = scheduled_task.test_suite if scheduled_task.test_suite_id else None
        ui_test_suite = scheduled_task.ui_test_suite if scheduled_task.ui_test_suite_id else None

        suite_type = scheduled_task.suite_type  # CharField 不会抛异常
        task_name = scheduled_task.name

        logger.info(f"找到定时任务: {task_name} (suite_type={suite_type})")
        print(f"[TASK] 找到定时任务: {task_name} (suite_type={suite_type})")

        # 检查任务状态
        if not scheduled_task.is_enabled:
            error_msg = f"定时任务已禁用: {task_name}"
            logger.warning(error_msg)
            print(f"[WARNING] {error_msg}")
            return {"success": False, "error": error_msg}

        # 创建执行日志
        execution_log = TaskExecutionLog.objects.create(
            scheduled_task=scheduled_task,
            status='running'
        )
        logger.info(f"创建执行日志: ID={execution_log.id}")
        print(f"[TASK] 创建执行日志: ID={execution_log.id}")

        # 根据套件类型分别处理
        if suite_type == 'ui':
            # ===== UI 测试套件执行 =====
            if not ui_test_suite:
                error_msg = "UI 任务未关联 UI 测试套件"
                logger.error(error_msg)
                execution_log.status = 'failed'
                execution_log.end_time = timezone.now()
                execution_log.error_message = error_msg
                execution_log.save()
                
                scheduled_task.last_run_time = timezone.now()
                scheduled_task.total_runs += 1
                scheduled_task.failed_runs += 1
                scheduled_task.update_next_run_time()
                scheduled_task.save()
                
                return {"success": False, "error": error_msg}
            
            # 生成本次执行的批次 ID，先写入 execution_log 以便后续关联
            import uuid
            ui_suite_run_id = str(uuid.uuid4())
            execution_log.ui_suite_run_id = ui_suite_run_id
            execution_log.save(update_fields=['ui_suite_run_id'])

            # 创建 UI 测试运行记录
            from test_manager.model.ui_models import UITestRun
            run_name = f"定时任务: {task_name} - {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}"
            ui_test_run = UITestRun.objects.create(
                name=run_name,
                project=ui_test_suite.project,
                ui_test_suite=ui_test_suite,
                status='running',
                start_time=timezone.now(),
                created_by=scheduled_task.created_by,
                ui_suite_run_id=ui_suite_run_id,
            )
            logger.info(f"创建 UI 测试运行: ID={ui_test_run.id}")
            print(f"[TASK] 创建 UI 测试运行: ID={ui_test_run.id}")

            # 关联 UI 测试运行到执行日志
            execution_log.ui_test_run = ui_test_run
            execution_log.save()

            logger.info(f"开始执行 UI 测试套件: {ui_test_suite.name} (run_id={ui_suite_run_id})")
            print(f"[TASK] 开始执行 UI 测试套件: {ui_test_suite.name}")
            
            try:
                result = execute_ui_test_suite(
                    ui_test_suite=ui_test_suite,
                    created_by=scheduled_task.created_by,
                    ui_suite_run_id=ui_suite_run_id,
                    ui_test_run_id=ui_test_run.id,  # 传入 UITestRun ID
                )
                logger.info(f"UI 测试套件执行完成: {result}")
                print(f"[TASK] UI 测试套件执行完成: {result}")
            except Exception as e:
                logger.error(f"执行 UI 测试套件失败: {e}")
                print(f"[ERROR] 执行 UI 测试套件失败: {e}")
                result = {"success": False, "error": str(e), "ui_suite_run_id": ui_suite_run_id}
            
            # 更新 UI 测试运行状态
            ui_test_run.status = 'completed' if result.get('success', False) else 'failed'
            ui_test_run.end_time = timezone.now()
            ui_test_run.total_cases = result.get('total', 0)
            ui_test_run.passed_cases = result.get('passed', 0)
            ui_test_run.failed_cases = result.get('failed', 0)
            ui_test_run.error_cases = result.get('error', 0)
            ui_test_run.save()
            logger.info(f"更新 UI 测试运行状态: ID={ui_test_run.id}, status={ui_test_run.status}")
            
            # 更新执行日志
            execution_log.status = 'success' if result.get('success', False) else 'failed'
            execution_log.end_time = timezone.now()
            execution_log.calculate_duration()
            
            # 统计 UI 测试结果（使用本次执行的结果）
            execution_log.total_test_cases = result.get('total', 0)
            execution_log.passed_test_cases = result.get('passed', 0)
            execution_log.failed_test_cases = result.get('failed', 0)
            execution_log.error_test_cases = result.get('error', 0)
            
        else:
            # ===== API 测试套件执行（原逻辑）=====
            if not test_suite:
                error_msg = "API 任务未关联测试套件"
                logger.error(error_msg)
                execution_log.status = 'failed'
                execution_log.end_time = timezone.now()
                execution_log.error_message = error_msg
                execution_log.save()
                
                scheduled_task.last_run_time = timezone.now()
                scheduled_task.total_runs += 1
                scheduled_task.failed_runs += 1
                scheduled_task.update_next_run_time()
                scheduled_task.save()
                
                return {"success": False, "error": error_msg}
            
            # 创建测试运行记录
            run_name = f"定时任务: {task_name} - {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}"
            test_run = TestRun.objects.create(
                name=run_name,
                project=test_suite.project,
                test_suite=test_suite,
                environment=None,
                status='running',
                start_time=timezone.now(),
                created_by=scheduled_task.created_by
            )
            logger.info(f"创建测试运行: ID={test_run.id}")
            print(f"[TASK] 创建测试运行: ID={test_run.id}")

            # 关联执行日志和测试运行
            execution_log.test_run = test_run
            execution_log.save()

            # 执行测试套件
            try:
                logger.info(f"开始执行 API 测试套件: {test_suite.name}")
                print(f"[TASK] 开始执行 API 测试套件: {test_suite.name}")

                result = execute_test_suite_simple(
                    test_suite=test_suite,
                    test_run=test_run
                )

                logger.info(f"API 测试套件执行完成: {result}")
                print(f"[TASK] API 测试套件执行完成: {result}")

            except Exception as e:
                logger.error(f"执行 API 测试套件失败: {e}")
                print(f"[ERROR] 执行 API 测试套件失败: {e}")
                result = {"success": False, "error": str(e)}

            # 更新测试运行状态
            test_run.status = 'completed' if result.get('success', False) else 'failed'
            test_run.end_time = timezone.now()
            test_run.save()

            # 更新执行日志
            execution_log.status = 'success' if result.get('success', False) else 'failed'
            execution_log.end_time = timezone.now()
            execution_log.calculate_duration()

            # 统计测试结果
            test_results = test_run.test_results.all()
            execution_log.total_test_cases = test_results.count()
            execution_log.passed_test_cases = test_results.filter(status='passed').count()
            execution_log.failed_test_cases = test_results.filter(status='failed').count()
            execution_log.error_test_cases = test_results.filter(status='error').count()

        # 设置错误信息（如果有）
        if not result.get('success', False):
            error_msg = result.get('error', '执行失败')
            execution_log.error_message = error_msg
            logger.error(f"任务执行失败: {error_msg}")

        execution_log.save()

        # 更新定时任务统计
        scheduled_task.last_run_time = timezone.now()
        scheduled_task.total_runs += 1
        if result.get('success', False):
            scheduled_task.successful_runs += 1
        else:
            scheduled_task.failed_runs += 1

        scheduled_task.update_next_run_time()
        scheduled_task.save()

        # 发送通知邮件
        if scheduled_task.send_email_notification:
            should_notify = (
                    (result.get('success', False) and scheduled_task.notify_on_success) or
                    (not result.get('success', False) and scheduled_task.notify_on_failure)
            )

            if should_notify:
                try:
                    send_task_notification_email.delay(execution_log.id)
                    logger.info("通知邮件已发送")
                except Exception as e:
                    logger.error(f"发送通知邮件失败: {e}")

        # 记录任务完成
        _write_task_log(f"TASK COMPLETED: {scheduled_task_id}")

        logger.info(f"定时任务执行完成: {scheduled_task.name}")
        print(f"[TASK COMPLETED] 定时任务执行完成: {scheduled_task.name}")

        # 构建返回结果
        return_data = {
            "success": True,
            "message": f"定时任务 {scheduled_task.name} 执行完成",
            "execution_log_id": execution_log.id
        }
        if scheduled_task.suite_type == 'api' and test_run:
            return_data["test_run_id"] = test_run.id
        elif scheduled_task.suite_type == 'ui' and ui_test_run:
            return_data["ui_test_run_id"] = ui_test_run.id
        return return_data

    except Exception as e:
        error_msg = f"执行定时任务异常: {str(e)}"
        logger.error(error_msg)
        logger.error(traceback.format_exc())
        print(f"[ERROR] {error_msg}")
        print(f"[ERROR] {traceback.format_exc()}")

        # 记录异常
        _write_task_log(f"TASK ERROR: {scheduled_task_id} - {str(e)}")

        return {"success": False, "error": error_msg}


def execute_ui_test_suite(ui_test_suite, created_by, ui_suite_run_id=None, ui_test_run_id=None):
    """执行 UI 测试套件（同步执行，用于定时任务）

    顺序执行套件中所有 UI 测试用例，结果保存到 UITestResult，
    并关联到 UITestRun（如果有）。

    参数：
        ui_suite_run_id: 本次执行批次 UUID（由调用方传入以便关联 TaskExecutionLog）。
                         若为 None，则内部生成一个。
        ui_test_run_id: UITestRun 的 ID（用于关联 UITestResult）。

    注意：使用 asyncio.run() 而非 async_to_sync()，避免 Celery Worker
    中已有 event loop 导致的 RuntimeError: This event loop is already running。
    """
    import uuid
    from test_manager.model.ui_models import UITestSuiteCase, UITestResult
    from test_manager.automation.executors.ui_executors import UITestExecutor

    if not ui_suite_run_id:
        ui_suite_run_id = str(uuid.uuid4())

    logger.info(f"开始执行 UI 测试套件: {ui_test_suite.name} (run_id={ui_suite_run_id})")

    try:
        suite_cases = (
            UITestSuiteCase.objects
            .filter(ui_test_suite=ui_test_suite)
            .select_related('test_case')
            .order_by('order')
        )

        if not suite_cases.exists():
            logger.warning("UI 测试套件中没有测试用例")
            return {"success": False, "error": "UI 测试套件中没有测试用例",
                    "ui_suite_run_id": ui_suite_run_id}

        total = suite_cases.count()
        passed = failed = error_count = 0
        suite_start_time = timezone.now()

        for idx, suite_case in enumerate(suite_cases, 1):
            test_case = suite_case.test_case
            logger.info(f"执行 UI 用例 {idx}/{total}: {test_case.name}")

            try:
                executor = UITestExecutor(
                    test_case=test_case,
                    environment=None,
                    headless=True,
                    slow_mo=0,
                )
                # 【关键修复】在进入异步上下文之前，在同步环境中预取步骤列表。
                # asyncio.run() 创建的异步上下文中，Django ORM 操作会触发
                # SynchronousOnlyOperation 异常（即使包裹在 sync_to_async 里，
                # 因为 sync_to_async 的主线程感知机制与 asyncio.run() 的事件循环冲突）。
                preloaded_steps = list(test_case.ui_steps.all().order_by('step_number'))
                executor.preloaded_steps = preloaded_steps
                logger.info(f"预加载 {len(preloaded_steps)} 个步骤: {test_case.name}")

                # 使用 asyncio.run() 创建全新事件循环
                result = asyncio.run(executor.execute())

                status = result.get('status', 'error')
                page_metrics = result.get('page_metrics', {})

                # 更新用例运行次数
                test_case.run_count += 1
                test_case.save(update_fields=['run_count'])

                if status == 'passed':
                    passed += 1
                elif status == 'failed':
                    failed += 1
                else:
                    error_count += 1

                # 创建 UI 测试结果（关联 ui_test_suite 和 ui_suite_run_id 和 ui_test_run）
                ui_result = UITestResult.objects.create(
                    ui_test_suite=ui_test_suite,
                    ui_test_run_id=ui_test_run_id,  # 关联 UITestRun
                    test_case=test_case,
                    environment=None,
                    status=status,
                    duration=result.get('duration', 0),
                    steps_executed=result.get('steps_executed', 0),
                    steps_passed=result.get('steps_passed', 0),
                    steps_failed=result.get('steps_failed', 0),
                    error_message=result.get('error_message', ''),
                    screenshots=result.get('screenshots', []),
                    step_details=result.get('step_details', []),
                    execution_source='scheduled',
                    ui_suite_run_id=ui_suite_run_id,
                    suite_start_time=suite_start_time,
                    suite_end_time=timezone.now(),
                    suite_total_cases=total,
                    suite_passed_cases=passed,
                    suite_failed_cases=failed,
                    created_by=created_by,
                )

                # 更新性能数据
                if page_metrics:
                    ui_result.page_load_time = page_metrics.get('page_load_time')
                    ui_result.first_contentful_paint = page_metrics.get('first_contentful_paint')
                    ui_result.largest_contentful_paint = page_metrics.get('largest_contentful_paint')
                    ui_result.save()

            except Exception as e:
                logger.exception(f"用例 {test_case.name} 执行异常: {e}")
                error_count += 1

                # 异常用例也创建记录
                UITestResult.objects.create(
                    ui_test_suite=ui_test_suite,
                    ui_test_run_id=ui_test_run_id,  # 关联 UITestRun
                    test_case=test_case,
                    environment=None,
                    status='error',
                    error_message=str(e),
                    execution_source='scheduled',
                    ui_suite_run_id=ui_suite_run_id,
                    suite_start_time=suite_start_time,
                    suite_end_time=timezone.now(),
                    suite_total_cases=total,
                    suite_passed_cases=passed,
                    suite_failed_cases=failed,
                    created_by=created_by,
                )

        # 套件执行完成后，统一更新所有结果的汇总数据
        suite_end_time = timezone.now()

        # 通过 ui_suite_run_id 精确查询本次执行的所有结果
        ui_results = UITestResult.objects.filter(ui_suite_run_id=ui_suite_run_id)

        # 从数据库重新获取统计数据以确保准确性
        actual_total = ui_results.count()
        actual_passed = ui_results.filter(status='passed').count()
        actual_failed = ui_results.filter(status='failed').count()
        actual_error = ui_results.filter(status='error').count()

        # 更新所有结果的汇总数据
        ui_results.update(
            suite_end_time=suite_end_time,
            suite_total_cases=actual_total,
            suite_passed_cases=actual_passed,
            suite_failed_cases=actual_failed + actual_error,
        )

        success_flag = (actual_failed == 0 and actual_error == 0)
        logger.info(
            f"UI 测试套件执行完成: 总计={actual_total}, 通过={actual_passed}, "
            f"失败={actual_failed}, 错误={actual_error}"
        )

        return {
            "success": success_flag,
            "total": actual_total,
            "passed": actual_passed,
            "failed": actual_failed,
            "error": actual_error,
            "ui_suite_run_id": ui_suite_run_id,
        }

    except Exception as e:
        logger.exception(f"执行 UI 测试套件异常: {str(e)}")
        return {"success": False, "error": str(e), "ui_suite_run_id": ui_suite_run_id}


def execute_test_suite_simple(test_suite, test_run):
    """
    执行测试套件（真实执行，支持 API 和 UI 测试用例）。

    按照 TestSuiteCase 的 order 顺序逐个执行套件内的测试用例：
    - API 用例：通过 httprunner_executor.execute_test_case 发送真实 HTTP 请求；
    - UI  用例：通过 UITestExecutor 驱动 Playwright 执行；
    前一个用例提取的参数会自动传递给后续用例（extracted_variables）。

    环境解析优先级：
      1. TestSuiteCase.environment（套件-用例关联中显式指定的环境）
      2. 所属 Project 的第一个可用环境（兜底）
      3. 均无则记录 error、跳过该用例
    """
    from test_manager.model.models import TestSuiteCase
    from test_manager.utils.httprunner_executor import execute_test_case
    from test_manager.model.ui_models import UITestResult

    logger.info(f"执行测试套件: {test_suite.name}")
    print(f"[EXEC] 执行测试套件: {test_suite.name}")

    # 预解析项目兜底环境（避免循环内每次查 DB）
    project_fallback_env = (
        test_suite.project.environments.first()
        if hasattr(test_suite.project, 'environments')
        else None
    )
    if project_fallback_env:
        logger.info(f"项目兜底环境: {project_fallback_env.name}")
    else:
        logger.warning("项目下没有可用的兜底环境，无环境的用例将被跳过")

    try:
        # 按 order 顺序获取套件中的测试用例
        test_suite_cases = (
            TestSuiteCase.objects
            .filter(test_suite=test_suite)
            .select_related('test_case', 'environment')
            .order_by('order')
        )

        if not test_suite_cases.exists():
            logger.warning("测试套件中没有测试用例")
            return {"success": False, "error": "测试套件中没有测试用例"}

        total_count = test_suite_cases.count()
        logger.info(f"找到 {total_count} 个测试用例")
        print(f"[EXEC] 找到 {total_count} 个测试用例")

        success_count = 0
        extracted_variables = {}  # 跨用例变量传递

        for i, suite_case in enumerate(test_suite_cases, 1):
            test_case = suite_case.test_case

            # 环境解析：套件关联指定 > 项目兜底
            case_env = suite_case.environment or project_fallback_env

            if not case_env:
                # 无可用环境，记录 error 并跳过
                err_msg = f"用例 '{test_case.name}' 无可用执行环境（套件未指定且项目无环境），已跳过"
                logger.error(err_msg)
                print(f"[SKIP] {err_msg}")
                TestResult.objects.create(
                    test_run=test_run,
                    test_case=test_case,
                    environment=None,
                    status='error',
                    error_message=err_msg,
                )
                continue

            logger.info(
                f"执行测试用例 {i}/{total_count}: {test_case.name} "
                f"(类型={test_case.test_type}, 环境={case_env.name}, "
                f"来源={'suite' if suite_case.environment else 'project'})"
            )
            print(f"[EXEC] 执行测试用例 {i}/{total_count}: {test_case.name} [环境: {case_env.name}]")

            try:
                if test_case.test_type == 'ui':
                    # ---- UI 测试 ----
                    import asyncio
                    from test_manager.automation.executors.ui_executors import UITestExecutor
                    # 【关键修复】在同步上下文中预取步骤，避免 asyncio.run() 内部
                    # 触发 Django SynchronousOnlyOperation 异常
                    preloaded_steps = list(test_case.ui_steps.all().order_by('step_number'))
                    executor = UITestExecutor(
                        test_case, case_env, headless=True,
                        preloaded_steps=preloaded_steps
                    )
                    result = asyncio.run(executor.execute())
                    status = result.get('status', 'error')

                    # 保存 UI 测试结果到专用表
                    UITestResult.objects.create(
                        test_run=test_run,
                        test_case=test_case,
                        environment=case_env,
                        status=status,
                        duration=result.get('duration', 0),
                        steps_executed=result.get('steps_executed', 0),
                        steps_passed=result.get('steps_passed', 0),
                        steps_failed=result.get('steps_failed', 0),
                        error_message=result.get('error_message', ''),
                        screenshots=result.get('screenshots', []),
                        step_details=result.get('step_details', []),
                        execution_source='api_suite',  # API-套件
                        created_by=test_run.created_by,
                    )

                    # 同时写一条通用 TestResult，以便统计汇总
                    TestResult.objects.create(
                        test_run=test_run,
                        test_case=test_case,
                        environment=case_env,
                        status=status,
                        response_time=result.get('duration', 0) * 1000,
                        error_message=result.get('error_message', ''),
                    )

                else:
                    # ---- API 测试 ----
                    result = execute_test_case(test_case, case_env, extracted_variables)
                    status = result.get('status', 'error')

                    TestResult.objects.create(
                        test_run=test_run,
                        test_case=test_case,
                        environment=case_env,
                        status=status,
                        response_time=result.get('response_time'),
                        response_status_code=result.get('response_status_code'),
                        response_headers=result.get('response_headers', {}),
                        response_body=result.get('response_body'),
                        request_headers=result.get('request_headers', {}),
                        request_body=result.get('request_body'),
                        error_message=result.get('error_message', ''),
                        extracted_params=result.get('extracted_params', {}),
                        validators=result.get('validators', []),
                    )

                    # 将本次提取的参数传递给后续用例
                    if result.get('extracted_params'):
                        extracted_variables.update(result['extracted_params'])
                        logger.info(f"更新跨用例变量: {extracted_variables}")

                if status == 'passed':
                    success_count += 1

                logger.info(f"测试用例 {test_case.name} 执行完成: {status}")
                print(f"[EXEC] 测试用例 {test_case.name} 执行完成: {status}")

            except Exception as e:
                logger.error(f"执行测试用例 {test_case.name} 出错: {e}")
                logger.error(traceback.format_exc())
                print(f"[ERROR] 执行测试用例 {test_case.name} 出错: {e}")

                TestResult.objects.create(
                    test_run=test_run,
                    test_case=test_case,
                    environment=case_env,
                    status='error',
                    error_message=str(e),
                )

        success_rate = (success_count / total_count) * 100 if total_count > 0 else 0
        is_overall_success = success_rate >= 70  # 70% 以上算整体成功

        result_summary = {
            "success": is_overall_success,
            "total": total_count,
            "passed": success_count,
            "failed": total_count - success_count,
            "success_rate": round(success_rate, 2),
        }

        logger.info(f"测试套件执行完成: {result_summary}")
        print(f"[EXEC] 测试套件执行完成: {result_summary}")

        return result_summary

    except Exception as e:
        error_msg = f"执行测试套件失败: {str(e)}"
        logger.error(error_msg)
        logger.error(traceback.format_exc())
        print(f"[ERROR] {error_msg}")
        return {"success": False, "error": error_msg}


@shared_task
def send_task_notification_email(execution_log_id):
    """发送任务执行通知邮件"""
    logger.info(f"准备发送任务通知邮件: execution_log_id={execution_log_id}")
    try:
        execution_log = TaskExecutionLog.objects.get(id=execution_log_id)
        scheduled_task = execution_log.scheduled_task

        if not scheduled_task.send_email_notification:
            logger.info(f"任务未配置发送邮件通知: {scheduled_task.name}")
            return

        email_list = _clean_email_list(scheduled_task.get_notification_email_list())
        if not email_list:
            logger.warning(f"任务没有配置通知邮箱: {scheduled_task.name}")
            return

        from_email = _get_default_from_email()
        if not from_email:
            logger.error(
                "No valid email sender configured; skipped scheduled task notification email. "
                "Set DEFAULT_FROM_EMAIL or EMAIL_HOST_USER."
            )
            return

        logger.info(f"将发送通知邮件到: {', '.join(email_list)}")

        # 准备邮件内容
        subject = f"EasyTesting 定时任务执行通知 - {scheduled_task.name}"

        context = {
            'scheduled_task': scheduled_task,
            'execution_log': execution_log,
            'test_run': execution_log.test_run,
            'success': execution_log.status == 'success',
            'timestamp': timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
        }

        # 渲染邮件模板
        try:
            html_message = render_to_string('emails/task_notification.html', context)
            plain_message = render_to_string('emails/task_notification.txt', context)
        except Exception as e:
            logger.error(f"渲染邮件模板失败: {str(e)}")
            # 使用简单的邮件内容作为备用
            status_text = "成功" if execution_log.status == 'success' else "失败"
            plain_message = f"""
            EasyTesting 定时任务执行通知

            任务名称: {scheduled_task.name}
            执行状态: {status_text}
            开始时间: {execution_log.start_time}
            结束时间: {execution_log.end_time}
            执行时长: {execution_log.duration} 秒

            测试用例统计:
            - 总数: {execution_log.total_test_cases}
            - 通过: {execution_log.passed_test_cases}
            - 失败: {execution_log.failed_test_cases}
            - 错误: {execution_log.error_test_cases}

            {execution_log.error_message if execution_log.error_message else ''}
            """
            html_message = plain_message.replace('\n', '<br>')

        # 发送邮件
        try:
            send_mail(
                subject=subject,
                message=plain_message,
                html_message=html_message,
                from_email=from_email,
                recipient_list=email_list,
                fail_silently=False,
            )
            logger.info(f"定时任务通知邮件发送成功: {scheduled_task.name}")

            # 更新邮件发送状态
            execution_log.email_sent = True
            execution_log.email_sent_time = timezone.now()
            execution_log.save()
        except Exception as e:
            _log_email_failure(e)
            logger.error(traceback.format_exc())

    except Exception as e:
        logger.error(f"发送定时任务通知邮件失败: {str(e)}")
        logger.error(traceback.format_exc())


@shared_task(name='test_manager.tasks.cleanup_old_execution_logs')
def cleanup_old_execution_logs():
    """清理旧的执行日志"""
    logger.info("开始清理旧的执行日志")

    try:
        # 删除30天前的执行日志
        cutoff_date = timezone.now() - timedelta(days=30)
        deleted_count = TaskExecutionLog.objects.filter(start_time__lt=cutoff_date).delete()[0]

        logger.info(f"清理了 {deleted_count} 条旧的执行日志")
        return deleted_count
    except Exception as e:
        logger.error(f"清理旧的执行日志失败: {str(e)}")
        logger.error(traceback.format_exc())
        return 0


@shared_task(name='test_manager.tasks.update_scheduled_tasks_next_run_time')
def update_scheduled_tasks_next_run_time():
    """更新所有定时任务的下次执行时间"""
    logger.info("开始更新定时任务的下次执行时间")

    try:
        active_tasks = ScheduledTask.objects.filter(is_enabled=True, status='active')
        logger.info(f"找到 {active_tasks.count()} 个活动的定时任务")

        updated_count = 0
        for task in active_tasks:
            try:
                old_next_run = task.next_run_time
                task.update_next_run_time()
                if task.next_run_time != old_next_run:
                    logger.info(f"更新任务 {task.name} 的下次执行时间: {old_next_run} -> {task.next_run_time}")
                    updated_count += 1
            except Exception as e:
                logger.error(f"更新任务 {task.name} 的下次执行时间失败: {str(e)}")

        logger.info(f"更新了 {updated_count} 个定时任务的下次执行时间")
        return updated_count
    except Exception as e:
        logger.error(f"更新定时任务下次执行时间失败: {str(e)}")
        logger.error(traceback.format_exc())
        return 0


@shared_task(name='test_manager.tasks.run_scheduled_task_now')
def run_scheduled_task_now(scheduled_task_id):
    """立即执行指定的定时任务"""
    logger.info(f"立即执行定时任务: ID={scheduled_task_id}")

    try:
        # 获取定时任务
        scheduled_task = ScheduledTask.objects.get(id=scheduled_task_id)

        # 检查任务是否有效
        if not scheduled_task.is_enabled:
            logger.warning(f"定时任务已禁用，无法立即执行: {scheduled_task.name}")
            return {'success': False, 'message': f'定时任务已禁用: {scheduled_task.name}'}

        # 执行任务
        result = execute_scheduled_test_suite.delay(scheduled_task_id)

        logger.info(f"已触发定时任务立即执行: {scheduled_task.name}, task_id={result.id}")
        return {
            'success': True,
            'message': f'已触发定时任务立即执行: {scheduled_task.name}',
            'task_id': result.id
        }
    except ScheduledTask.DoesNotExist:
        logger.error(f"定时任务不存在: ID={scheduled_task_id}")
        return {'success': False, 'message': f'定时任务不存在: ID={scheduled_task_id}'}
    except Exception as e:
        logger.error(f"立即执行定时任务失败: {str(e)}")
        logger.error(traceback.format_exc())
        return {'success': False, 'message': str(e), 'error': traceback.format_exc()}


@shared_task(name='test_manager.tasks.check_celery_status')
def check_celery_status():
    """检查Celery状态"""
    logger.info("检查Celery状态")

    try:
        # 检查Celery是否正常运行
        i = current_app.control.inspect()

        # 获取活动的worker
        active_workers = i.active()
        if not active_workers:
            logger.warning("没有活动的Celery worker")
            return {'status': 'warning', 'message': '没有活动的Celery worker'}

        # 获取已注册的任务
        registered_tasks = i.registered()
        if not registered_tasks:
            logger.warning("没有已注册的Celery任务")
            return {'status': 'warning', 'message': '没有已注册的Celery任务'}

        # 检查我们的任务是否已注册
        our_tasks = [
            'test_manager.tasks.execute_scheduled_test_suite',
            'test_manager.tasks.send_task_notification_email',
            'test_manager.tasks.cleanup_old_execution_logs',
            'test_manager.tasks.update_scheduled_tasks_next_run_time',
            'test_manager.tasks.run_scheduled_task_now',
            'test_manager.tasks.check_celery_status',
        ]

        all_registered = True
        missing_tasks = []

        for worker, tasks in registered_tasks.items():
            for task in our_tasks:
                if task not in tasks:
                    all_registered = False
                    missing_tasks.append(task)

        if not all_registered:
            logger.warning(f"以下任务未注册: {', '.join(set(missing_tasks))}")
            return {
                'status': 'warning',
                'message': f'以下任务未注册: {", ".join(set(missing_tasks))}',
                'workers': list(active_workers.keys()),
                'missing_tasks': list(set(missing_tasks))
            }

        logger.info(f"Celery状态正常，活动的worker: {', '.join(active_workers.keys())}")
        return {
            'status': 'ok',
            'message': 'Celery状态正常',
            'workers': list(active_workers.keys()),
            'tasks': our_tasks
        }
    except Exception as e:
        logger.error(f"检查Celery状态失败: {str(e)}")
        logger.error(traceback.format_exc())
        return {'status': 'error', 'message': str(e), 'error': traceback.format_exc()}


# 确保任务被正确注册
task_list = [
    execute_scheduled_test_suite,
    send_task_notification_email,
    cleanup_old_execution_logs,
    update_scheduled_tasks_next_run_time,
    run_scheduled_task_now,
    check_celery_status
]


# ==================== 项目推送注册任务 ====================
@shared_task(name='test_manager.tasks.register_pushed_project')
def register_pushed_project(push_data: dict):
    """
    异步注册/更新任务管理系统推送的项目

    push_data 包含：task_id, title, project_name, system, project_manager,
                    product_manager, dev_engineer, test_engineer, start_date,
                    end_date, due_date, status, test_progress, demand_link, test_link
    """
    from django.contrib.auth.models import User

    logger.info(f"[PUSH PROJECT] 开始处理项目推送: task_id={push_data.get('task_id')}")

    try:
        task_id = push_data.get('task_id')
        if not task_id:
            logger.error("[PUSH PROJECT] 缺少 task_id")
            return {'success': False, 'error': '缺少 task_id'}

        # 确定项目名称
        name = (
            push_data.get('project_name') or
            push_data.get('title') or
            f'项目-{task_id}'
        )

        # 获取系统用户（用于 created_by）
        system_user = User.objects.filter(username='system').first()
        if not system_user:
            # 创建系统用户
            system_user = User.objects.create_user(
                username='system',
                password=None,
                first_name='系统'
            )
            logger.info(f"[PUSH PROJECT] 创建系统用户: id={system_user.id}")

        # 尝试查找已有项目
        existing = Project.objects.filter(data__task_id=str(task_id)).first()

        if existing:
            # 更新现有项目
            existing.name = name
            existing.description = push_data.get('title', '') or ''
            existing.data = push_data
            existing.save()
            project = existing
            created = False
            logger.info(f"[PUSH PROJECT] 更新项目: id={project.id}, name={project.name}")
        else:
            # 创建新项目
            project = Project.objects.create(
                name=name,
                description=push_data.get('title', '') or '',
                data=push_data,
                created_by=system_user
            )
            created = True
            logger.info(f"[PUSH PROJECT] 创建项目: id={project.id}, name={project.name}")

        return {
            'success': True,
            'created': created,
            'project_id': project.id,
            'project_name': project.name,
            'message': f'项目{"创建" if created else "更新"}成功'
        }

    except Exception as e:
        error_msg = f"[PUSH PROJECT] 处理项目推送失败: {str(e)}"
        logger.error(error_msg)
        logger.error(traceback.format_exc())
        return {'success': False, 'error': error_msg}
