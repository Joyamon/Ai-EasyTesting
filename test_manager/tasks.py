from celery import shared_task, current_app
from django.contrib.auth.models import User
from django.utils import timezone
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.conf import settings
from celery.utils.log import get_task_logger
import traceback
import time
from datetime import timedelta
import sys
import os
from test_manager.model.models import TestRun, TestResult, TestCase
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog

# 确保任务可以被正确导入
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 使用Celery专用的logger
logger = get_task_logger(__name__)


# 显式定义任务名称，确保一致性
# 主要的定时任务执行函数
@shared_task(bind=True)
def execute_scheduled_test_suite(self, scheduled_task_id):
    """执行定时测试套件任务"""
    # 在函数开始就立即记录
    logger.info(f"[TASK STARTED] 定时任务开始执行: ID={scheduled_task_id}")
    print(f"[TASK STARTED] 定时任务开始执行: ID={scheduled_task_id}")

    # 立即写入文件，确保任务被调用
    try:
        with open('../logs/celery_task_log.txt', 'a') as f:
            f.write(f"{timezone.now().isoformat()} - TASK STARTED: {scheduled_task_id}\n")
    except Exception as e:
        print(f"无法写入日志文件: {e}")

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
            logger.info(f"找到定时任务: {scheduled_task.name}")
            print(f"[TASK] 找到定时任务: {scheduled_task.name}")
        except ScheduledTask.DoesNotExist:
            error_msg = f"定时任务不存在: ID={scheduled_task_id}"
            logger.error(error_msg)
            print(f"[ERROR] {error_msg}")
            return {"success": False, "error": error_msg}

        # 检查任务状态
        if not scheduled_task.is_enabled:
            error_msg = f"定时任务已禁用: {scheduled_task.name}"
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

        # 创建测试运行记录（不绑定固定 environment，各用例会自行解析）
        run_name = f"定时任务: {scheduled_task.name} - {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}"
        test_run = TestRun.objects.create(
            name=run_name,
            project=scheduled_task.test_suite.project,
            test_suite=scheduled_task.test_suite,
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
            logger.info(f"开始执行测试套件: {scheduled_task.test_suite.name}")
            print(f"[TASK] 开始执行测试套件: {scheduled_task.test_suite.name}")

            # 使用简化的执行逻辑（不再传入 environment，各用例自行解析）
            result = execute_test_suite_simple(
                test_suite=scheduled_task.test_suite,
                test_run=test_run
            )

            logger.info(f"测试套件执行完成: {result}")
            print(f"[TASK] 测试套件执行完成: {result}")

        except Exception as e:
            logger.error(f"执行测试套件失败: {e}")
            print(f"[ERROR] 执行测试套件失败: {e}")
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

        if not result.get('success', False):
            execution_log.error_message = result.get('error', '执行失败')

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
        try:
            with open('../logs/celery_task_log.txt', 'a') as f:
                f.write(f"{timezone.now().isoformat()} - TASK COMPLETED: {scheduled_task_id}\n")
        except:
            pass

        logger.info(f"定时任务执行完成: {scheduled_task.name}")
        print(f"[TASK COMPLETED] 定时任务执行完成: {scheduled_task.name}")

        return {
            "success": True,
            "message": f"定时任务 {scheduled_task.name} 执行完成",
            "test_run_id": test_run.id,
            "execution_log_id": execution_log.id
        }

    except Exception as e:
        error_msg = f"执行定时任务异常: {str(e)}"
        logger.error(error_msg)
        logger.error(traceback.format_exc())
        print(f"[ERROR] {error_msg}")
        print(f"[ERROR] {traceback.format_exc()}")

        # 记录异常
        try:
            with open('../logs/celery_task_log.txt', 'a') as f:
                f.write(f"{timezone.now().isoformat()} - TASK ERROR: {scheduled_task_id} - {str(e)}\n")
        except:
            pass

        return {"success": False, "error": error_msg}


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
                    executor = UITestExecutor(test_case, case_env, headless=True)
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

        email_list = scheduled_task.get_notification_email_list()
        if not email_list:
            logger.warning(f"任务没有配置通知邮箱: {scheduled_task.name}")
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
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=email_list,
                fail_silently=False,
            )
            logger.info(f"定时任务通知邮件发送成功: {scheduled_task.name}")

            # 更新邮件发送状态
            execution_log.email_sent = True
            execution_log.email_sent_time = timezone.now()
            execution_log.save()
        except Exception as e:
            logger.error(f"发送邮件失败: {str(e)}")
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
