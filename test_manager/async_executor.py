import threading
import logging
import traceback
from django.utils import timezone
from django.shortcuts import get_object_or_404

from test_manager.model.models import TestSuiteCase
from test_manager.utils.notification import create_test_run_notification, create_test_suite_run_notification

logger = logging.getLogger(__name__)


def execute_test_suite_async(test_suite, environment, case_environments, test_run, user,
                             execute_test_suite_func, active_case_ids = None):
    """
    在后台线程中执行测试套件

    Args:
        test_suite: 测试套件对象
        environment: 环境对象
        case_environments: 测试用例环境映射字典
        test_run: 测试运行对象
        user: 当前用户
        execute_test_suite_func: 执行测试套件的函数
    """
    if active_case_ids:
        thread = threading.Thread(
            target=_execute_test_suite_thread,
            args=(test_suite, environment, case_environments, test_run, user,
                  execute_test_suite_func, active_case_ids),
            daemon=True  # 设置线程为守护线程
        )
        thread.start()
        return thread
    else:
        thread = threading.Thread(
            target=_execute_test_suite_thread,
            args=(test_suite, environment, case_environments, test_run, user,
                  execute_test_suite_func),
            daemon=True  # 设置线程为守护线程
        )
        thread.start()
        return thread


def _execute_test_suite_thread(test_suite, environment, case_environments, test_run, user,
                               execute_test_suite_func,active_case_ids=None):
    """
    执行测试套件的线程函数
    """
    from django.db import connection

    # 在新线程中关闭旧的数据库连接并创建新的连接
    connection.close()

    try:
        logger.info(f"开始异步执行测试套件: {test_suite.name} (ID: {test_suite.id})")

        # 执行测试套件
        results = execute_test_suite_func(test_suite, environment, case_environments,active_case_ids)

        # 导入需要的模型
        from django.apps import apps
        TestResult = apps.get_model('test_manager', 'TestResult')
        Environment = apps.get_model('test_manager', 'Environment')

        # 创建测试结果
        env_ids = {result.get('environment_id', environment.id) for result in results}
        env_map = Environment.objects.in_bulk(env_ids)
        pending_results = []
        for result in results:
            # 获取测试用例使用的环境
            env_id = result.get('environment_id', environment.id)
            test_env = env_map.get(env_id) or get_object_or_404(Environment, id=env_id)

            pending_results.append(TestResult(
                test_run=test_run,
                test_case_id=result['test_case_id'],
                environment=test_env,
                status=result['status'],
                response_time=result.get('response_time'),
                response_status_code=result.get('response_status_code'),
                response_headers=result.get('response_headers', {}),
                response_body=result.get('response_body'),
                request_headers=result.get('request_headers', {}),
                request_body=result.get('request_body'),
                error_message=result.get('error_message', ''),
                extracted_params=result.get('extracted_params', {}),
                validators=result.get('validators', [])
            ))
        if pending_results:
            TestResult.objects.bulk_create(pending_results)

        # 更新测试运行状态
        failed_results = [r for r in results if r['status'] != 'passed']
        test_run.status = 'failed' if failed_results else 'completed'
        test_run.end_time = timezone.now()
        test_run.save()
        create_test_suite_run_notification(user=user, test_suite_run=test_run, status=test_run.status)
        logger.info(
            f"测试套件异步执行完成: {test_suite.name} (ID: {test_suite.id}), "
            f"结果: {len(results) - len(failed_results)}/{len(results)} 通过"
        )

    except Exception as e:
        create_test_suite_run_notification(user=user, test_suite_run=test_run, status=test_run.status)
        logger.error(f"测试套件异步执行出错: {test_suite.name} (ID: {test_suite.id}), 错误: {str(e)}")
        logger.error(traceback.format_exc())

        # 更新测试运行状态为失败
        test_run.status = 'failed'
        test_run.end_time = timezone.now()
        test_run.error_message = f"执行出错: {str(e)}"
        test_run.save()


def execute_ui_test_case_async(test_case_id, environment_id, test_run_id, user_id,
                                headless=False, slow_mo=0):
    """在后台线程中执行单个 UI 测试用例（Playwright 同步调用不再阻塞请求）。"""
    thread = threading.Thread(
        target=_execute_ui_test_case_thread,
        args=(test_case_id, environment_id, test_run_id, user_id, headless, slow_mo),
        daemon=True
    )
    thread.start()
    return thread


def _execute_ui_test_case_thread(test_case_id, environment_id, test_run_id, user_id,
                                 headless, slow_mo):
    from django.db import connection
    connection.close()

    from asgiref.sync import async_to_sync
    from django.utils import timezone as tz
    from django.contrib.auth import get_user_model

    from test_manager.model.models import TestCase, TestRun, Environment
    from test_manager.model.ui_models import UITestResult
    from test_manager.automation.executors.ui_executors import UITestExecutor
    from test_manager.utils.metrics import apply_ui_page_metrics
    from test_manager.utils.notification import create_ui_test_run_notification

    test_run = TestRun.objects.get(pk=test_run_id)

    try:
        test_case = TestCase.objects.get(pk=test_case_id)
        environment = Environment.objects.filter(pk=environment_id).first() if environment_id else None
        user = get_user_model().objects.filter(pk=user_id).first()

        logger.info(f"开始异步执行 UI 测试用例: {test_case.name} (ID: {test_case.id})")

        executor = UITestExecutor(
            test_case=test_case,
            environment=environment,
            headless=headless,
            slow_mo=slow_mo,
            preloaded_steps=list(test_case.ui_steps.all().order_by('step_number')),
        )
        result = async_to_sync(executor.execute)()

        test_case.run_count += 1
        test_case.save(update_fields=['run_count'])

        ui_result = UITestResult.objects.create(
            test_run=test_run,
            test_case=test_case,
            environment=environment,
            status=result.get('status', 'error'),
            duration=result.get('duration', 0),
            steps_executed=result.get('steps_executed', 0),
            steps_passed=result.get('steps_passed', 0),
            steps_failed=result.get('steps_failed', 0),
            error_message=result.get('error_message', ''),
            screenshots=result.get('screenshots', []),
            step_details=result.get('step_details', []),
            execution_source='web_single',
            browser_type=getattr(test_case, 'browser_type', 'chromium'),
            created_by=user,
        )

        page_metrics = result.get('page_metrics', {})
        if page_metrics:
            apply_ui_page_metrics(ui_result, page_metrics)
            ui_result.save()

        test_run.status = result.get('status', 'error')
        test_run.end_time = tz.now()
        test_run.save(update_fields=['status', 'end_time'])

        if user:
            try:
                create_ui_test_run_notification(user=user, test_run=test_run, ui_result=ui_result)
            # aqg: top-level boundary — notification failure must not fail the run
            except Exception as notify_error:
                logger.warning(f"发送 UI 测试通知失败: {notify_error}")

        logger.info(
            f"UI 测试用例异步执行完成: {test_case.name} (ID: {test_case.id}), "
            f"状态: {ui_result.status}"
        )

    # aqg: top-level boundary — background thread must record failures in the run row
    except Exception as exc:
        logger.error(f"UI 测试用例异步执行出错: test_run={test_run_id}, 错误: {exc}")
        logger.error(traceback.format_exc())
        test_run.status = 'failed'
        test_run.end_time = tz.now()
        test_run.error_message = f"执行出错: {exc}"
        test_run.save(update_fields=['status', 'end_time', 'error_message'])


def execute_ui_test_suite_async(suite_id, user_id, ui_test_run_id, headless=True, slow_mo=0):
    """在后台线程中按顺序执行 UI 测试套件中的所有用例。"""
    thread = threading.Thread(
        target=_execute_ui_test_suite_thread,
        args=(suite_id, user_id, ui_test_run_id, headless, slow_mo),
        daemon=True
    )
    thread.start()
    return thread


def _execute_ui_test_suite_thread(suite_id, user_id, ui_test_run_id, headless, slow_mo):
    from django.db import connection
    connection.close()

    from asgiref.sync import async_to_sync
    from django.utils import timezone as tz
    from django.contrib.auth import get_user_model

    from test_manager.model.ui_models import (
        UITestSuite, UITestSuiteCase, UITestResult, UITestRun,
    )
    from test_manager.automation.executors.ui_executors import UITestExecutor
    from test_manager.utils.metrics import apply_ui_page_metrics
    from test_manager.utils.notification import create_system_notification

    ui_test_run = UITestRun.objects.get(pk=ui_test_run_id)

    try:
        suite = UITestSuite.objects.select_related('project').get(pk=suite_id)
        user = get_user_model().objects.filter(pk=user_id).first()

        suite_cases = list(
            UITestSuiteCase.objects
            .filter(ui_test_suite=suite)
            .select_related('test_case')
            .order_by('order')
        )
        if not suite_cases:
            raise ValueError("套件中没有任何用例")

        logger.info(f"开始异步执行 UI 测试套件: {suite.name} (ID: {suite.id})")

        suite_start_time = tz.now()
        total = len(suite_cases)
        passed = failed = error_count = 0

        for idx, suite_case in enumerate(suite_cases, 1):
            test_case = suite_case.test_case
            logger.info(f"[UI套件] 执行用例 {idx}/{total}: {test_case.name}")

            try:
                executor = UITestExecutor(
                    test_case=test_case,
                    environment=None,
                    headless=headless,
                    slow_mo=slow_mo,
                    preloaded_steps=list(test_case.ui_steps.all().order_by('step_number')),
                )
                result = async_to_sync(executor.execute)()

                status = result.get('status', 'error')
                page_metrics = result.get('page_metrics', {})

                test_case.run_count += 1
                test_case.save(update_fields=['run_count'])

                if status == 'passed':
                    passed += 1
                elif status == 'failed':
                    failed += 1
                else:
                    error_count += 1

                ui_result = UITestResult.objects.create(
                    ui_test_suite=suite,
                    ui_test_run=ui_test_run,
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
                    execution_source='web_suite',
                    suite_start_time=suite_start_time,
                    suite_end_time=tz.now(),
                    suite_total_cases=total,
                    suite_passed_cases=passed,
                    suite_failed_cases=failed,
                    created_by=user,
                )

                if page_metrics:
                    apply_ui_page_metrics(ui_result, page_metrics)
                    ui_result.save()

            # aqg: top-level boundary — one case failure must not abort the suite
            except Exception as exc:
                logger.exception(f"用例 {test_case.name} 执行异常")
                error_count += 1

                UITestResult.objects.create(
                    ui_test_suite=suite,
                    ui_test_run=ui_test_run,
                    test_case=test_case,
                    environment=None,
                    status='error',
                    error_message=str(exc),
                    execution_source='web_suite',
                    suite_start_time=suite_start_time,
                    suite_end_time=tz.now(),
                    suite_total_cases=total,
                    suite_passed_cases=passed,
                    suite_failed_cases=failed,
                    created_by=user,
                )

        suite_end_time = tz.now()
        results = UITestResult.objects.filter(ui_test_run=ui_test_run)
        actual_total = results.count()
        actual_passed = results.filter(status='passed').count()
        actual_failed = results.filter(status='failed').count()
        actual_error = results.filter(status='error').count()
        results.update(
            suite_end_time=suite_end_time,
            suite_total_cases=actual_total,
            suite_passed_cases=actual_passed,
            suite_failed_cases=actual_failed + actual_error,
        )

        ui_test_run.status = 'completed' if (actual_failed == 0 and actual_error == 0) else 'failed'
        ui_test_run.end_time = suite_end_time
        ui_test_run.total_cases = actual_total
        ui_test_run.passed_cases = actual_passed
        ui_test_run.failed_cases = actual_failed
        ui_test_run.error_cases = actual_error
        ui_test_run.save(update_fields=[
            'status', 'end_time', 'total_cases', 'passed_cases', 'failed_cases', 'error_cases',
        ])

        if user:
            try:
                create_system_notification(
                    user=user,
                    title=f"UI 测试套件: {suite.name}",
                    message=(
                        f"套件 '{suite.name}' 执行完成，共 {actual_total} 个用例："
                        f"通过 {actual_passed}，失败 {actual_failed}，异常 {actual_error}"
                    ),
                    related_url=f'/ui-test-runs/{ui_test_run_id}/',
                )
            # aqg: top-level boundary — notification failure must not fail the run
            except Exception as notify_error:
                logger.warning(f"发送 UI 套件通知失败: {notify_error}")

        logger.info(
            f"UI 测试套件异步执行完成: {suite.name} (ID: {suite.id}), "
            f"通过 {actual_passed}/{actual_total}"
        )

    # aqg: top-level boundary — background thread must record failures in the run row
    except Exception as exc:
        logger.error(f"UI 测试套件异步执行出错: ui_test_run={ui_test_run_id}, 错误: {exc}")
        logger.error(traceback.format_exc())
        ui_test_run.status = 'failed'
        ui_test_run.end_time = timezone.now()
        ui_test_run.save(update_fields=['status', 'end_time'])


def execute_test_case_async(test_case, environment, test_run, user, execute_test_case_func):
    """
    在后台线程中执行测试用例

    Args:
        test_case: 测试用例对象
        environment: 环境对象
        test_run: 测试运行对象
        user: 当前用户
        execute_test_case_func: 执行测试用例的函数
    """
    thread = threading.Thread(
        target=_execute_test_case_thread,
        args=(test_case, environment, test_run, user, execute_test_case_func),
        daemon=True
    )
    thread.start()
    return thread


def execute_test_case_multiple_async(test_case, environment, test_run, user,
                                     execute_test_case_func, times):
    """在同一个后台线程中按顺序执行多次，避免多个线程并发改写同一个 TestRun"""
    thread = threading.Thread(
        target=_execute_test_case_thread,
        args=(test_case, environment, test_run, user, execute_test_case_func, max(times, 1)),
        daemon=True
    )
    thread.start()
    return thread


def _execute_test_case_thread(test_case, environment, test_run, user, execute_test_case_func, times=1):
    """
    执行测试用例的线程函数
    """
    from django.db import connection

    # 在新线程中关闭旧的数据库连接并创建新的连接
    connection.close()

    try:
        logger.info(f"开始异步执行测试用例: {test_case.name} (ID: {test_case.id}), 次数={times}")

        # 导入需要的模型
        from django.apps import apps
        TestResult = apps.get_model('test_manager', 'TestResult')

        statuses = []
        for iteration in range(times):
            try:
                result = execute_test_case_func(test_case, environment)
            # aqg: top-level boundary — isolate one iteration's failure from the batch
            except Exception as exc:
                logger.error(
                    f"测试用例执行出错: {test_case.name} (ID={test_case.id}), "
                    f"第 {iteration + 1}/{times} 次: {exc}"
                )
                logger.error(traceback.format_exc())
                result = {'status': 'error', 'error_message': f'执行出错: {exc}'}

            TestResult.objects.create(
                test_run=test_run,
                test_case=test_case,
                environment=environment,
                status=result['status'],
                response_time=result.get('response_time'),
                response_status_code=result.get('response_status_code'),
                response_headers=result.get('response_headers', {}),
                response_body=result.get('response_body'),
                request_headers=result.get('request_headers', {}),
                request_body=result.get('request_body'),
                error_message=result.get('error_message', ''),
                extracted_params=result.get('extracted_params', {}),
                validators=result.get('validators', [])
            )
            statuses.append(result['status'])

        test_run.status = 'completed' if all(s == 'passed' for s in statuses) else 'failed'
        test_run.end_time = timezone.now()
        test_run.save()
        create_test_run_notification(user=user, test_run=test_run, status=test_run.status)
        logger.info(
            f"测试用例异步执行完成: {test_case.name} (ID: {test_case.id}), "
            f"结果: {statuses}"
        )

    except Exception as e:
        create_test_run_notification(user=user, test_run=test_run, status=test_run.status)
        logger.error(f"测试用例异步执行出错: {test_case.name} (ID: {test_case.id}), 错误: {str(e)}")
        logger.error(traceback.format_exc())

        # 更新测试运行状态为失败
        test_run.status = 'failed'
        test_run.end_time = timezone.now()
        test_run.error_message = f"执行出错: {str(e)}"
        test_run.save()
