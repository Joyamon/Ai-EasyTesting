"""剩余 12 项修复的回归测试（安全/边界/异步执行）。"""
import asyncio
import importlib
import json
import os
import queue
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pandas as pd
from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.test import RequestFactory, SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse
from playwright.async_api import Error as PlaywrightError

from test_manager.async_executor import (
    _execute_ui_test_case_thread,
    _execute_ui_test_suite_thread,
)
from test_manager.automation.captcha.recognizer import _solve_arithmetic
from test_manager.automation.locators.element_locator import (
    ElementLocator,
    ElementNotFoundError,
    _js_string_literal,
)
from test_manager.middleware import VisitorTrackingMiddleware
from test_manager.model.db_models import DatabaseConnection
from test_manager.model.models import Project, TestCase as ApiTestCase, TestRun
from test_manager.model.ui_models import (
    UITestResult,
    UITestRun,
    UITestStep,
    UITestSuite,
    UITestSuiteCase,
)
from test_manager.utils.db import connect_mysql_page, create_pool_key
from test_manager.utils.gen_data import auto_gen_data, generate_sql


class _FakeUIExecutor:
    def __init__(self, **kwargs):
        self.kwargs = kwargs

    async def execute(self):
        return {
            'status': 'passed',
            'duration': 0.5,
            'steps_executed': 1,
            'steps_passed': 1,
            'steps_failed': 0,
            'error_message': '',
            'screenshots': [],
            'step_details': [],
            'page_metrics': {},
        }


def _create_ui_case(user, project, name='UICase'):
    return ApiTestCase.objects.create(
        name=name,
        project=project,
        test_type='ui',
        request_method='GET',
        request_url='/ui',
        created_by=user,
    )


# ── 10. 生产环境默认配置 ──────────────────────────────────────────

class ProductionDefaultsTests(SimpleTestCase):
    def _import_settings(self, overrides):
        env = os.environ.copy()
        env.update(overrides)
        return subprocess.run(
            [sys.executable, '-c', 'import EasyTesting.settings'],
            cwd=str(settings.BASE_DIR),
            env=env,
            capture_output=True,
            text=True,
        )

    def test_non_debug_without_secret_key_fails(self):
        result = self._import_settings({'DJANGO_DEBUG': 'False', 'DJANGO_SECRET_KEY': ''})

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('DJANGO_SECRET_KEY', result.stderr)

    def test_non_debug_with_weak_secret_key_fails(self):
        result = self._import_settings({'DJANGO_DEBUG': 'False', 'DJANGO_SECRET_KEY': 'change-me'})

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('DJANGO_SECRET_KEY', result.stderr)

    def test_non_debug_with_strong_key_uses_safe_defaults(self):
        result = subprocess.run(
            [
                sys.executable, '-c',
                'import json, EasyTesting.settings as s;'
                'print(json.dumps([s.DEBUG, s.ALLOWED_HOSTS]))',
            ],
            cwd=str(settings.BASE_DIR),
            env={
                **os.environ,
                'DJANGO_DEBUG': 'False',
                'DJANGO_SECRET_KEY': 'k' * 50,
                'DJANGO_ALLOWED_HOSTS': '',
            },
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        debug, allowed_hosts = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertFalse(debug)
        self.assertNotIn('*', allowed_hosts)
        self.assertEqual(allowed_hosts, ['localhost', '127.0.0.1'])


# ── 25. UI 用例/套件改为后台执行 ─────────────────────────────────

class UIAsyncDispatchTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='ui-async', password='pass123')
        self.project = Project.objects.create(name='UI Async', created_by=self.user)
        self.test_case = _create_ui_case(self.user, self.project)
        self.client.force_login(self.user)

    @patch('test_manager.views.ui_views.execute_ui_test_case_async')
    def test_case_run_returns_before_execution(self, mock_dispatch):
        response = self.client.post(
            reverse('ui_test_run', args=[self.test_case.pk]),
            data=json.dumps({}), content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['async'])
        test_run = TestRun.objects.get(pk=payload['test_run_id'])
        self.assertEqual(test_run.status, 'running')
        self.assertFalse(UITestResult.objects.filter(test_run=test_run).exists())
        mock_dispatch.assert_called_once()
        self.assertEqual(mock_dispatch.call_args.kwargs['test_run_id'], test_run.pk)

    @patch('test_manager.views.ui_suite_views.execute_ui_test_suite_async')
    def test_suite_run_returns_before_execution(self, mock_dispatch):
        suite = UITestSuite.objects.create(
            name='AsyncSuite', project=self.project, created_by=self.user,
        )
        UITestSuiteCase.objects.create(
            ui_test_suite=suite, test_case=self.test_case, order=1,
        )

        response = self.client.post(
            reverse('ui_suite_run', args=[suite.pk]),
            data=json.dumps({}), content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['async'])
        ui_test_run = UITestRun.objects.get(pk=payload['ui_test_run_id'])
        self.assertEqual(ui_test_run.status, 'running')
        self.assertEqual(ui_test_run.total_cases, 1)
        mock_dispatch.assert_called_once()

    def test_case_status_endpoint_is_scoped_to_owner(self):
        test_run = TestRun.objects.create(
            name='case-run', project=self.project, created_by=self.user, status='completed',
        )
        UITestResult.objects.create(
            test_run=test_run, test_case=self.test_case, status='passed',
            steps_executed=1, steps_passed=1,
        )
        other = User.objects.create_user(username='ui-other', password='pass123')

        response = self.client.get(reverse('ui_test_run_status', args=[test_run.pk]))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['done'])
        self.assertTrue(payload['result_id'])
        self.assertEqual(payload['result']['status'], 'passed')

        self.client.force_login(other)
        response = self.client.get(reverse('ui_test_run_status', args=[test_run.pk]))
        self.assertEqual(response.status_code, 404)

    def test_suite_status_endpoint_is_scoped_to_owner(self):
        suite = UITestSuite.objects.create(
            name='StatusSuite', project=self.project, created_by=self.user,
        )
        ui_test_run = UITestRun.objects.create(
            name='suite-run', project=self.project, ui_test_suite=suite,
            created_by=self.user, status='completed',
            total_cases=1, passed_cases=1,
        )
        UITestResult.objects.create(
            ui_test_suite=suite, ui_test_run=ui_test_run, test_case=self.test_case,
            status='passed', duration=1.5,
        )
        other = User.objects.create_user(username='ui-other2', password='pass123')

        response = self.client.get(reverse('ui_suite_run_status', args=[ui_test_run.pk]))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['done'])
        self.assertEqual(payload['summary']['passed'], 1)
        self.assertEqual(len(payload['results']), 1)

        self.client.force_login(other)
        response = self.client.get(reverse('ui_suite_run_status', args=[ui_test_run.pk]))
        self.assertEqual(response.status_code, 404)


class UIAsyncThreadTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='ui-thread', password='pass123')
        self.project = Project.objects.create(name='UI Thread', created_by=self.user)
        self.test_case = _create_ui_case(self.user, self.project)
        UITestStep.objects.create(
            test_case=self.test_case, step_number=1, action_type='navigate',
            action_value='http://localhost/', element_selector='',
        )

    def test_case_thread_persists_result_and_run_status(self):
        test_run = TestRun.objects.create(
            name='case-run', project=self.project, created_by=self.user, status='running',
        )

        with patch(
            'test_manager.automation.executors.ui_executors.UITestExecutor',
            _FakeUIExecutor,
        ):
            _execute_ui_test_case_thread(
                self.test_case.pk, None, test_run.pk, self.user.pk, False, 0,
            )

        test_run.refresh_from_db()
        self.assertEqual(test_run.status, 'passed')
        self.assertIsNotNone(test_run.end_time)
        result = UITestResult.objects.get(test_run=test_run)
        self.assertEqual(result.status, 'passed')
        self.assertEqual(result.execution_source, 'web_single')

    def test_suite_thread_persists_run_and_results(self):
        suite = UITestSuite.objects.create(
            name='ThreadSuite', project=self.project, created_by=self.user,
        )
        UITestSuiteCase.objects.create(
            ui_test_suite=suite, test_case=self.test_case, order=1,
        )
        ui_test_run = UITestRun.objects.create(
            name='suite-run', project=self.project, ui_test_suite=suite,
            created_by=self.user, status='running', total_cases=1,
        )

        with patch(
            'test_manager.automation.executors.ui_executors.UITestExecutor',
            _FakeUIExecutor,
        ):
            _execute_ui_test_suite_thread(
                suite.pk, self.user.pk, ui_test_run.pk, True, 0,
            )

        ui_test_run.refresh_from_db()
        self.assertEqual(ui_test_run.status, 'completed')
        self.assertEqual(ui_test_run.total_cases, 1)
        self.assertEqual(ui_test_run.passed_cases, 1)
        result = UITestResult.objects.get(ui_test_run=ui_test_run)
        self.assertEqual(result.status, 'passed')
        self.assertEqual(result.execution_source, 'web_suite')


# ── 30. 欢迎邮件改为 on_commit + 后台线程 ────────────────────────

class WelcomeEmailSignalTests(TestCase):
    @patch('test_manager.signals.threading.Thread')
    @patch('test_manager.signals.transaction.on_commit')
    @patch('test_manager.signals.send_mail')
    def test_email_is_deferred_until_commit(self, mock_send_mail, mock_on_commit, mock_thread):
        User.objects.create_user(
            username='mail-user', email='mail@example.com', password='pass123',
        )

        mock_send_mail.assert_not_called()
        mock_on_commit.assert_called_once()
        mock_thread.assert_not_called()

        mock_on_commit.call_args.args[0]()
        mock_thread.assert_called_once()
        mock_thread.return_value.start.assert_called_once()


# ── 32. 步骤重排不残留负数序号 ──────────────────────────────────

class StepReorderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='reorder', password='pass123')
        self.project = Project.objects.create(name='Reorder', created_by=self.user)
        self.test_case = _create_ui_case(self.user, self.project)
        self.steps = [
            UITestStep.objects.create(
                test_case=self.test_case, step_number=index, action_type='click',
                element_selector=f'#s{index}',
            )
            for index in (1, 2, 3)
        ]
        self.client.force_login(self.user)

    def test_partial_reorder_keeps_positive_unique_numbers(self):
        first, second, third = self.steps
        response = self.client.post(
            reverse('ui_test_case_reorder_steps', args=[self.test_case.pk]),
            data=json.dumps({'steps': [{'id': third.pk}, {'id': first.pk}]}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        numbers = {
            step.pk: step.step_number
            for step in UITestStep.objects.filter(test_case=self.test_case)
        }
        self.assertEqual(sorted(numbers.values()), [1, 2, 3])
        self.assertEqual(numbers[third.pk], 1)
        self.assertEqual(numbers[first.pk], 2)
        self.assertEqual(numbers[second.pk], 3)


# ── 34. 算术验证码除法与并发保护 ────────────────────────────────

class CaptchaArithmeticTests(SimpleTestCase):
    def test_division_keeps_fraction(self):
        self.assertEqual(_solve_arithmetic('7 / 2 = ?'), '3.5')

    def test_division_of_integers_is_integer(self):
        self.assertEqual(_solve_arithmetic('8 ÷ 2 = ?'), '4')

    def test_division_by_zero_is_guarded(self):
        self.assertEqual(_solve_arithmetic('5 / 0 = ?'), '0')


# ── 35. 定位器异常收敛与选择器转义 ──────────────────────────────

class LocatorSafetyTests(SimpleTestCase):
    def test_js_string_literal_escapes_quotes_and_newlines(self):
        raw = "a'b\"c\nd"
        literal = _js_string_literal(raw)

        self.assertTrue(literal.startswith('"'))
        self.assertEqual(json.loads(literal), raw)

    def test_find_element_propagates_invalid_selector_type(self):
        locator = ElementLocator(page=Mock())

        with self.assertRaises(ValueError):
            asyncio.run(locator.find_element('div', selector_type='unknown'))

    def test_find_element_converts_playwright_error(self):
        page = Mock()
        page.locator.return_value.wait_for = AsyncMock(
            side_effect=PlaywrightError('not found'),
        )
        locator = ElementLocator(page=page)

        with self.assertRaises(ElementNotFoundError):
            asyncio.run(locator.find_element('div'))

    def test_wait_for_disabled_escapes_selector(self):
        page = Mock()
        page.wait_for_function = AsyncMock()
        locator = ElementLocator(page=page)
        selector = "div[data-x='1']"

        asyncio.run(locator.wait_for_disabled(selector))

        script = page.wait_for_function.call_args.args[0]
        self.assertIn(json.dumps(selector), script)

    def test_highlight_element_escapes_selector(self):
        page = Mock()
        page.evaluate = AsyncMock()
        locator = ElementLocator(page=page)
        selector = "div[title=\"it's\"]"

        asyncio.run(locator.highlight_element(selector))

        script = page.evaluate.call_args.args[0]
        self.assertIn(json.dumps(selector), script)


# ── 37. 查询在数据库侧分页 ─────────────────────────────────────

class _FakeCursor:
    def __init__(self):
        self.executed = []
        self.description = [('id',)]
        self.rows = [(1,), (2,)]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return (3,)

    def fetchall(self):
        return self.rows


class _FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


class PaginationTests(TestCase):
    @patch('test_manager.utils.db.get_connection_from_pool')
    def test_connect_mysql_page_uses_limit_offset(self, mock_pool):
        cursor = _FakeCursor()
        mock_pool.return_value.__enter__.return_value = _FakeConnection(cursor)

        df, total = connect_mysql_page('SELECT id FROM demo;', page=2, page_size=500)

        self.assertEqual(total, 3)
        self.assertEqual(len(df), 2)
        count_sql, page_sql = (sql for sql, _ in cursor.executed)
        self.assertIn('COUNT(*)', count_sql)
        self.assertIn('LIMIT %s OFFSET %s', page_sql)
        self.assertEqual(cursor.executed[1][1], (500, 500))

    @patch('test_manager.views.tools_views.connect_mysql_page')
    def test_query_view_delegates_pagination(self, mock_page_query):
        user = User.objects.create_user(username='db-page', password='pass123')
        connection = DatabaseConnection.objects.create(
            name='PagingDB', host='localhost', port=3306, username='u',
            database='demo', created_by=user,
        )
        mock_page_query.return_value = (pd.DataFrame([{'id': 1}]), 10)

        self.client.force_login(user)
        response = self.client.post(
            reverse('con-db'),
            data=json.dumps({
                'sql': 'SELECT id FROM demo',
                'connection_id': connection.pk,
                'page': 2,
                'page_size': 100,
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        mock_page_query.assert_called_once()
        self.assertEqual(mock_page_query.call_args.kwargs['page'], 2)
        self.assertEqual(mock_page_query.call_args.kwargs['page_size'], 100)
        payload = response.json()
        self.assertEqual(payload['row_count'], 10)
        self.assertEqual(payload['data'], [{'id': 1}])


# ── 45. 访客日志单消费者队列 ────────────────────────────────────

class VisitorQueueTests(SimpleTestCase):
    def setUp(self):
        import test_manager.middleware as middleware_module

        self.middleware_module = middleware_module
        self.addCleanup(
            setattr, middleware_module, '_visitor_queue', queue.Queue(maxsize=1000),
        )
        self.addCleanup(setattr, middleware_module, '_visitor_worker_started', False)

    def test_process_request_enqueues_without_new_thread(self):
        middleware_module = self.middleware_module
        middleware_module._visitor_worker_started = True
        middleware_module._visitor_queue = queue.Queue(maxsize=10)

        request = RequestFactory().get('/some/page')
        request.user = AnonymousUser()
        request.session = SimpleNamespace(session_key='sess-1')

        with patch.object(middleware_module, '_enqueue_visitor_log') as mock_enqueue, \
                patch.object(middleware_module.threading, 'Thread') as mock_thread:
            VisitorTrackingMiddleware(lambda request: None).process_request(request)

        mock_enqueue.assert_called_once()
        mock_thread.assert_not_called()

    def test_worker_thread_starts_only_once(self):
        middleware_module = self.middleware_module
        middleware_module._visitor_worker_started = False
        middleware_module._visitor_queue = queue.Queue(maxsize=10)

        with patch.object(middleware_module.threading, 'Thread') as mock_thread:
            middleware_module._enqueue_visitor_log(
                None, '127.0.0.1', 'ua', '/p', 'GET', '', 's', 'win', 'chrome',
            )
            middleware_module._enqueue_visitor_log(
                None, '127.0.0.1', 'ua', '/p2', 'GET', '', 's', 'win', 'chrome',
            )

        self.assertEqual(mock_thread.call_count, 1)

    def test_full_queue_drops_record_instead_of_raising(self):
        middleware_module = self.middleware_module
        middleware_module._visitor_worker_started = True
        middleware_module._visitor_queue = queue.Queue(maxsize=1)
        middleware_module._visitor_queue.put_nowait(('existing',))

        with patch.object(middleware_module.threading, 'Thread'):
            middleware_module._enqueue_visitor_log(
                None, '127.0.0.1', 'ua', '/p', 'GET', '', 's', 'win', 'chrome',
            )

        self.assertEqual(middleware_module._visitor_queue.qsize(), 1)


# ── 51. 移除无鉴权的 Python 执行入口 ───────────────────────────

class ExecutePythonRemovalTests(SimpleTestCase):
    def test_execute_python_module_is_removed(self):
        with self.assertRaises(ModuleNotFoundError):
            importlib.import_module('test_manager.views.execute_python')


# ── 56. 造数输入校验 ──────────────────────────────────────────

class GenDataValidationTests(SimpleTestCase):
    FIELDS = [{'name': 'username', 'type': 'string'}]

    def test_rejects_invalid_table_name(self):
        with self.assertRaises(ValueError):
            generate_sql(self.FIELDS, num=1, table_name='demo; DROP TABLE users')

    def test_rejects_invalid_field_name(self):
        with self.assertRaises(ValueError):
            auto_gen_data([{'name': 'bad name', 'type': 'string'}], num=1)

    def test_rejects_empty_enum_values(self):
        with self.assertRaises(ValueError):
            auto_gen_data([{'name': 'status', 'type': 'enum', 'values': []}], num=1)

    def test_rejects_inverted_range(self):
        with self.assertRaises(ValueError):
            auto_gen_data(
                [{'name': 'age', 'type': 'integer', 'min': 10, 'max': 1}], num=1,
            )

    def test_rejects_excessive_row_count(self):
        with self.assertRaises(ValueError):
            auto_gen_data(self.FIELDS, num=10001)


# ── 57. 连接池键不包含明文密码 ─────────────────────────────────

class PoolKeyTests(SimpleTestCase):
    def test_pool_key_hides_password_and_is_deterministic(self):
        first = create_pool_key(host='h', port=3306, user='u', password='s3cret')
        second = create_pool_key(password='s3cret', user='u', port=3306, host='h')
        rotated = create_pool_key(host='h', port=3306, user='u', password='other')

        self.assertNotIn('s3cret', first)
        self.assertEqual(len(first), 64)
        self.assertEqual(first, second)
        self.assertNotEqual(first, rotated)


# ── 58. SSL 证书路径脱敏 ───────────────────────────────────────

class SslMaskingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='ssl-owner', password='pass123')
        self.connection = DatabaseConnection.objects.create(
            name='SSLDB', host='localhost', port=3306, username='u',
            database='demo', ssl_enabled=True,
            ssl_ca='/etc/ssl/ca.pem',
            ssl_cert='/etc/ssl/client.pem',
            ssl_key='/etc/ssl/client.key',
            created_by=self.user,
        )
        self.client.force_login(self.user)

    def test_detail_masks_certificate_paths(self):
        response = self.client.get(
            reverse('db-connection-detail', args=[self.connection.pk]),
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['ssl_ca'], '********')
        self.assertEqual(data['ssl_cert'], '********')
        self.assertEqual(data['ssl_key'], '********')

    def test_update_keeps_paths_when_masked_values_submitted(self):
        response = self.client.put(
            reverse('db-connection-update', args=[self.connection.pk]),
            data=json.dumps({
                'name': 'SSLDB',
                'db_type': 'mysql',
                'host': 'localhost',
                'port': 3306,
                'username': 'u',
                'password': 'secret',
                'database': 'demo',
                'charset': 'utf8mb4',
                'ssl_enabled': True,
                'ssl_ca': '********',
                'ssl_cert': '********',
                'ssl_key': '********',
                'connection_timeout': 30,
                'query_timeout': 60,
                'description': '',
                'is_default': False,
                'is_active': True,
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.connection.refresh_from_db()
        self.assertEqual(self.connection.ssl_ca, '/etc/ssl/ca.pem')
        self.assertEqual(self.connection.ssl_cert, '/etc/ssl/client.pem')
        self.assertEqual(self.connection.ssl_key, '/etc/ssl/client.key')
