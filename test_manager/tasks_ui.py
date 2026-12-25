import asyncio
import uuid

from celery.utils.log import get_task_logger
from django.utils import timezone

from test_manager.automation.executors.ui_executors import UITestExecutor
from test_manager.model.ui_models import UITestSuiteCase, UITestResult
from test_manager.utils.metrics import apply_ui_page_metrics

logger = get_task_logger(__name__)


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
                    apply_ui_page_metrics(ui_result, page_metrics)
                    ui_result.save()

            except Exception as e:  # aqg: top-level boundary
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

    except Exception as e:  # aqg: top-level boundary
        logger.exception(f"执行 UI 测试套件异常: {str(e)}")
        return {"success": False, "error": str(e), "ui_suite_run_id": ui_suite_run_id}
