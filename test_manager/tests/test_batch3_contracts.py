import json
import re
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
from django.contrib.auth.models import User
from django.core.exceptions import FieldDoesNotExist
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from generator.forms import MCPServerConfigForm
from generator.models import MCPServerConfig
from test_manager.async_executor import _execute_test_suite_thread
from test_manager.model.db_models import DatabaseConnection
from test_manager.model.models import (
    Environment,
    Project,
    TestCase as ApiTestCase,
    TestReport,
    TestResult,
    TestRun,
    TestSuite,
    TestSuiteCase,
    TestSuiteRun,
)
from test_manager.model.ui_models import UITestRun, UITestSuite, UITestSuiteCase, UITestResult
from test_manager.tasks import execute_test_suite_simple
from test_manager.utils import db as db_utils


class Batch3ViewBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='batch3-user', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='批三项目', created_by=self.user)
        self.environment = Environment.objects.create(
            name='测试环境', project=self.project, base_url='https://example.com',
        )
        self.api_case = ApiTestCase.objects.create(
            name='登录接口', project=self.project, request_method='POST',
            request_url='https://example.com/login', created_by=self.user,
        )


class SuiteReportGenerationTests(Batch3ViewBase):
    def setUp(self):
        super().setUp()
        self.suite = TestSuite.objects.create(
            name='回归套件', project=self.project, created_by=self.user,
        )
        self.suite_run = TestSuiteRun.objects.create(
            name='套件运行', project=self.project, test_suite=self.suite,
            environment=self.environment, status='completed', created_by=self.user,
        )
        self.run_one = TestRun.objects.create(
            name='子运行一', project=self.project, environment=self.environment,
            test_suite_run=self.suite_run, status='completed', created_by=self.user,
        )
        self.run_two = TestRun.objects.create(
            name='子运行二', project=self.project, environment=self.environment,
            test_suite_run=self.suite_run, status='failed', created_by=self.user,
        )
        self.result_one = TestResult.objects.create(
            test_run=self.run_one, test_case=self.api_case, environment=self.environment,
            status='passed', response_status_code=200, response_time=12.0,
        )
        self.result_two = TestResult.objects.create(
            test_run=self.run_two, test_case=self.api_case, environment=self.environment,
            status='failed', response_status_code=500, response_time=20.0,
            error_message='断言失败',
        )

    def test_suite_report_html_uses_shared_renderer_and_escapes_content(self):
        xss_case = ApiTestCase.objects.create(
            name='<script>alert(1)</script>', project=self.project, request_method='GET',
            request_url='https://example.com/xss', created_by=self.user,
        )
        TestResult.objects.create(
            test_run=self.run_one, test_case=xss_case, environment=self.environment,
            status='error', response_status_code=500, response_time=8.0,
        )

        response = self.client.post(
            reverse('generate_test_suite_run_report', args=[self.suite_run.pk]),
            {'name': '套件报告', 'description': '', 'report_format': 'html'},
        )

        self.assertEqual(response.status_code, 302)
        report = TestReport.objects.get(test_suite_run=self.suite_run, name='套件报告')
        self.assertEqual(report.report_type, 'test_suite_run')
        self.assertIn('treport', report.content)
        self.assertIn('stat-row', report.content)
        self.assertIn('回归套件', report.content)
        self.assertIn('子运行一', report.content)
        self.assertIn('子运行二', report.content)
        self.assertIn('登录接口', report.content)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', report.content)
        self.assertNotIn('<script>alert(1)</script>', report.content)

    def test_suite_report_json_preserves_contract_and_summary(self):
        response = self.client.post(
            reverse('generate_test_suite_run_report', args=[self.suite_run.pk]),
            {'name': '套件JSON', 'description': '', 'report_format': 'json'},
        )

        self.assertEqual(response.status_code, 302)
        report = TestReport.objects.get(test_suite_run=self.suite_run, name='套件JSON')
        payload = json.loads(report.content)
        self.assertEqual(payload['test_suite']['name'], '回归套件')
        self.assertEqual(payload['environment']['base_url'], 'https://example.com')
        self.assertEqual(payload['summary']['total'], 2)
        self.assertEqual(payload['summary']['passed'], 1)
        self.assertEqual(payload['summary']['failed'], 1)
        self.assertEqual(len(payload['test_runs']), 2)
        results = [item for run in payload['test_runs'] for item in run['results']]
        self.assertEqual(len(results), 2)
        self.assertTrue(any(item.get('error_message') == '断言失败' for item in results))

    def test_suite_report_generation_query_count_does_not_grow_with_runs(self):
        for index in range(15):
            run = TestRun.objects.create(
                name=f'批量子运行{index}', project=self.project,
                environment=self.environment, test_suite_run=self.suite_run,
                status='completed', created_by=self.user,
            )
            TestResult.objects.create(
                test_run=run, test_case=self.api_case, environment=self.environment,
                status='passed', response_status_code=200, response_time=5.0,
            )

        with CaptureQueriesContext(connection) as ctx:
            response = self.client.post(
                reverse('generate_test_suite_run_report', args=[self.suite_run.pk]),
                {'name': '大套件报告', 'description': '', 'report_format': 'html'},
            )

        self.assertEqual(response.status_code, 302)
        self.assertLessEqual(len(ctx), 20, f'expected bounded queries, got {len(ctx)}')

    def test_run_report_html_uses_shared_renderer(self):
        response = self.client.post(
            reverse('generate_test_run_report', args=[self.run_one.pk]),
            {'name': '运行报告', 'description': '', 'report_format': 'html'},
        )

        self.assertEqual(response.status_code, 302)
        report = TestReport.objects.get(test_run=self.run_one, name='运行报告')
        self.assertIn('treport', report.content)
        self.assertIn('stat-row', report.content)
        self.assertIn('登录接口', report.content)


class DeferredPdfGenerationTests(Batch3ViewBase):
    def test_pdf_request_schedules_background_task_without_inline_render(self):
        run = TestRun.objects.create(
            name='PDF运行', project=self.project, environment=self.environment,
            status='completed', created_by=self.user,
        )
        TestResult.objects.create(
            test_run=run, test_case=self.api_case, environment=self.environment,
            status='passed', response_status_code=200, response_time=10.0,
        )

        with patch('test_manager.views.report_views.start_report_pdf_generation') as mock_start, \
                patch('test_manager.utils.report_pdf.generate_pdf_from_html') as mock_inline, \
                self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse('generate_test_run_report', args=[run.pk]),
                {'name': 'PDF报告', 'description': '', 'report_format': 'pdf'},
            )

        self.assertEqual(response.status_code, 302)
        report = TestReport.objects.get(test_run=run, name='PDF报告')
        self.assertEqual(report.report_format, 'pdf')
        self.assertIn('treport', report.content)
        mock_inline.assert_not_called()
        mock_start.assert_called_once_with(report.pk, report.content, 'PDF报告')

    def test_background_pdf_task_falls_back_to_html_on_empty_bytes(self):
        from test_manager.utils.report_pdf import generate_report_pdf_task

        run = TestRun.objects.create(
            name='PDF失败运行', project=self.project, environment=self.environment,
            status='completed', created_by=self.user,
        )
        report = TestReport.objects.create(
            name='PDF失败报告', project=self.project, report_type='test_run',
            report_format='pdf', test_run=run, created_by=self.user,
            content='<div class="treport">fallback</div>',
        )

        with patch('test_manager.utils.report_pdf.generate_pdf_from_html', return_value=b''):
            generate_report_pdf_task(report.pk, report.content, report.name, reset_connection=False)

        report.refresh_from_db()
        self.assertEqual(report.report_format, 'html')
        self.assertIn('fallback', report.content)

    def test_background_pdf_task_saves_pdf_file_on_success(self):
        from test_manager.utils.report_pdf import generate_report_pdf_task

        run = TestRun.objects.create(
            name='PDF成功运行', project=self.project, environment=self.environment,
            status='completed', created_by=self.user,
        )
        report = TestReport.objects.create(
            name='PDF成功报告', project=self.project, report_type='test_run',
            report_format='pdf', test_run=run, created_by=self.user,
            content='<div class="treport">ok</div>',
        )
        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                with patch('test_manager.utils.report_pdf.generate_pdf_from_html', return_value=b'%PDF-1.4 test'):
                    generate_report_pdf_task(
                        report.pk, report.content, report.name, reset_connection=False,
                    )
                report.refresh_from_db()
                self.assertEqual(report.report_format, 'pdf')
                self.assertTrue(report.pdf_file.name.endswith('.pdf'))
                self.assertTrue(Path(report.pdf_file.path).exists())


class BulkResultWriteTests(Batch3ViewBase):
    def setUp(self):
        super().setUp()
        self.env_two = Environment.objects.create(
            name='备用环境', project=self.project, base_url='https://backup.example.com',
        )
        self.suite = TestSuite.objects.create(
            name='异步套件', project=self.project, created_by=self.user,
        )

    def test_async_suite_thread_bulk_creates_results_with_single_env_query(self):
        test_run = TestRun.objects.create(
            name='异步运行', project=self.project, environment=self.environment,
            test_suite=self.suite, status='running', created_by=self.user,
        )

        def fake_execute(suite, env, case_envs, active_case_ids=None):
            return [
                {
                    'test_case_id': self.api_case.pk,
                    'environment_id': self.environment.pk,
                    'status': 'passed',
                    'response_status_code': 200,
                    'response_time': 11.0,
                },
                {
                    'test_case_id': self.api_case.pk,
                    'environment_id': self.env_two.pk,
                    'status': 'failed',
                    'response_status_code': 500,
                    'response_time': 22.0,
                    'error_message': 'boom',
                },
            ]

        with patch('test_manager.async_executor.create_test_suite_run_notification'), \
                CaptureQueriesContext(connection) as ctx:
            _execute_test_suite_thread(
                self.suite, self.environment, {}, test_run, self.user, fake_execute,
            )

        self.assertEqual(TestResult.objects.filter(test_run=test_run).count(), 2)
        env_selects = [
            query['sql'] for query in ctx.captured_queries
            if 'test_manager_environment' in query['sql']
            and query['sql'].lstrip().upper().startswith('SELECT')
        ]
        self.assertEqual(len(env_selects), 1, env_selects)
        results = list(TestResult.objects.filter(test_run=test_run).order_by('response_time'))
        self.assertEqual(results[0].environment_id, self.environment.pk)
        self.assertEqual(results[1].environment_id, self.env_two.pk)
        test_run.refresh_from_db()
        self.assertEqual(test_run.status, 'failed')

    def test_scheduled_simple_suite_bulk_creates_results_and_passes_extracted_vars(self):
        case_two = ApiTestCase.objects.create(
            name='查询接口', project=self.project, request_method='GET',
            request_url='https://example.com/query', created_by=self.user,
        )
        TestSuiteCase.objects.create(
            test_suite=self.suite, test_case=self.api_case, environment=self.environment, order=1,
        )
        TestSuiteCase.objects.create(
            test_suite=self.suite, test_case=case_two, environment=self.environment, order=2,
        )
        test_run = TestRun.objects.create(
            name='定时运行', project=self.project, environment=self.environment,
            test_suite=self.suite, status='running', created_by=self.user,
        )
        side_effect = [
            {'status': 'passed', 'response_status_code': 200, 'response_time': 5.0,
             'extracted_params': {'token': 'abc'}},
            {'status': 'passed', 'response_status_code': 200, 'response_time': 6.0},
        ]

        with patch('test_manager.utils.httprunner_executor.execute_test_case', side_effect=side_effect) as mock_exec, \
                CaptureQueriesContext(connection) as ctx:
            summary = execute_test_suite_simple(self.suite, test_run)

        self.assertTrue(summary['success'])
        self.assertEqual(TestResult.objects.filter(test_run=test_run).count(), 2)
        self.assertEqual(mock_exec.call_args_list[1].args[2], {'token': 'abc'})
        inserts = [
            query['sql'] for query in ctx.captured_queries
            if query['sql'].lstrip().upper().startswith('INSERT INTO "TEST_MANAGER_TESTRESULT"')
        ]
        self.assertEqual(len(inserts), 1, inserts)


class McpHttpOnlyTests(TestCase):
    def test_model_has_no_dead_stdio_fields(self):
        for field_name in ('transport', 'command', 'arguments', 'working_directory', 'environment'):
            with self.subTest(field=field_name):
                with self.assertRaises(FieldDoesNotExist):
                    MCPServerConfig._meta.get_field(field_name)

    def test_form_saves_http_configuration_and_preserves_token(self):
        server = MCPServerConfig.objects.create(
            name='远端 MCP', service_url='https://mcp.example.com', token='existing-token',
            timeout_seconds=30,
        )
        form = MCPServerConfigForm(data={
            'name': '远端 MCP',
            'description': '',
            'service_url': 'https://mcp.example.com',
            'token': '',
            'timeout_seconds': '45',
            'is_active': 'on',
        }, instance=server)
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save()
        saved.refresh_from_db()
        self.assertEqual(saved.token, 'existing-token')
        self.assertEqual(saved.timeout_seconds, 45)
        self.assertFalse(hasattr(saved, 'transport'))


class DbPoolLifecycleTests(TestCase):
    def setUp(self):
        self._saved_pools = dict(db_utils._connection_pools)
        self._saved_max = getattr(db_utils, 'MAX_POOLS', None)
        db_utils._connection_pools.clear()

    def tearDown(self):
        for pool in db_utils._connection_pools.values():
            try:
                pool.close()
            except Exception:  # aqg: top-level boundary
                pass
        db_utils._connection_pools.clear()
        db_utils._connection_pools.update(self._saved_pools)
        if self._saved_max is not None:
            db_utils.MAX_POOLS = self._saved_max

    def test_pool_cache_evicts_oldest_beyond_limit(self):
        created = []

        def fake_pooled_db(**kwargs):
            pool = Mock(name=f'pool-{kwargs.get("database")}')
            created.append(pool)
            return pool

        with patch.object(db_utils, 'PooledDB', side_effect=fake_pooled_db), \
                patch.object(db_utils, 'MAX_POOLS', 2):
            first = db_utils.get_or_create_pool(host='h1', database='db1')
            db_utils.get_or_create_pool(host='h2', database='db2')
            db_utils.get_or_create_pool(host='h3', database='db3')

        self.assertEqual(len(db_utils._connection_pools), 2)
        first.close.assert_called_once_with()
        self.assertNotIn(db_utils.create_pool_key(host='h1', database='db1'), db_utils._connection_pools)

    def test_invalidate_pool_removes_and_closes_pool(self):
        fake = Mock()
        with patch.object(db_utils, 'PooledDB', return_value=fake):
            db_utils.get_or_create_pool(host='h1', database='db1')
            removed = db_utils.invalidate_pool(host='h1', database='db1')

        self.assertTrue(removed)
        fake.close.assert_called_once_with()
        self.assertFalse(db_utils.invalidate_pool(host='h1', database='db1'))

    def test_connect_mysql_logs_instead_of_prints(self):
        with patch('test_manager.utils.db.get_connection_from_pool', side_effect=RuntimeError('db down')), \
                patch('builtins.print') as mock_print, \
                patch('test_manager.utils.db.logger') as mock_logger:
            with self.assertRaises(RuntimeError):
                db_utils.connect_mysql('SELECT 1')

        mock_print.assert_not_called()
        mock_logger.exception.assert_called_once()


class ReadOnlySqlGuardTests(Batch3ViewBase):
    def setUp(self):
        super().setUp()
        self.connection = DatabaseConnection.objects.create(
            name='只读库', host='127.0.0.1', username='u', password='p',
            database='demo', created_by=self.user,
        )

    def _post_query(self, sql):
        with patch('test_manager.views.tools_views.connect_mysql_page', return_value=(pd.DataFrame(), 0)), \
                patch('test_manager.views.tools_views.connect_mysql', return_value=pd.DataFrame()):
            return self.client.post(
                reverse('con-db'),
                data=json.dumps({'connection_id': self.connection.pk, 'sql': sql}),
                content_type='application/json',
            )

    def test_keyword_inside_string_literal_is_allowed(self):
        response = self._post_query("SELECT * FROM demo WHERE note = 'delete'")
        self.assertEqual(response.status_code, 200)

    def test_keyword_in_comment_does_not_false_positive(self):
        response = self._post_query("SELECT * FROM demo /* do not delete */")
        self.assertEqual(response.status_code, 200)

    def test_select_into_outfile_is_rejected(self):
        response = self._post_query("SELECT * FROM demo INTO OUTFILE '/tmp/x'")
        self.assertEqual(response.status_code, 400)

    def test_select_for_update_is_rejected(self):
        response = self._post_query("SELECT * FROM demo WHERE id = 1 FOR UPDATE")
        self.assertEqual(response.status_code, 400)

    def test_connection_delete_invalidates_pool(self):
        with patch('test_manager.views.tools_views.invalidate_pool') as mock_invalidate:
            response = self.client.delete(reverse('db-connection-delete', args=[self.connection.pk]))
        self.assertEqual(response.status_code, 200)
        mock_invalidate.assert_called_once()


class RequirementsManifestTests(SimpleTestCase):
    def test_requirements_deduplicated_and_declare_pytz(self):
        text = (Path(__file__).resolve().parents[2] / 'requirements.txt').read_text(encoding='utf-8')
        names = []
        entries = {}
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            name = re.split(r'[=<>!~]', line, maxsplit=1)[0].strip().lower()
            names.append(name)
            entries[name] = line

        self.assertEqual(names.count('django-cors-headers'), 1)
        self.assertIn('pytz', entries)
        self.assertEqual(entries['django'], 'Django==4.2.30')
        self.assertEqual(entries['pillow'], 'Pillow==10.4.0')


class TemplateAssetTests(Batch3ViewBase):
    def test_base_template_loads_extracted_assets(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'css/base.css')
        self.assertContains(response, 'js/notifications-realtime.js')
        self.assertContains(response, 'js/page-messages.js')

    def test_case_form_template_loads_extracted_script_config(self):
        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'js/test-case-form.js')
        self.assertContains(response, 'css/test-case-form.css')
        self.assertContains(response, 'window.testCaseFormConfig')
