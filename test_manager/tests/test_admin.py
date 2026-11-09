from django.contrib import admin
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import resolve, reverse

from EasyTesting import settings
from generator.models import MCPServerConfig, MCPToolCallLog, Requirement
from generator.models import TestCase as GeneratedTestCase
from test_manager.model.db_models import DatabaseConnection
from test_manager.model.email import EmailConfig
from test_manager.model.mockdata import MockData
from test_manager.model.models import (
    Environment, Notification, Project, TestCase as ApiTestCase, TestCaseGroup,
    TestReport, TestResult, TestRun, TestSuite, TestSuiteCase, TestSuiteGroup,
    TestSuiteRun,
)
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog
from test_manager.model.ui_models import (
    UITestResult, UITestRun, UITestSession, UITestStep, UITestSuite, UITestSuiteCase,
)
from test_manager.model.visitor import VisitorLog

BUSINESS_MODELS = [
    Project, Environment, ApiTestCase, TestCaseGroup, TestSuite, TestSuiteGroup,
    TestSuiteCase, TestRun, TestResult, TestSuiteRun, TestReport, Notification,
    EmailConfig, VisitorLog, MockData, DatabaseConnection,
    ScheduledTask, TaskExecutionLog,
    UITestRun, UITestStep, UITestResult, UITestSession, UITestSuite, UITestSuiteCase,
    Requirement, GeneratedTestCase, MCPServerConfig, MCPToolCallLog,
]

READ_ONLY_MODELS = [
    TestResult, TestReport, UITestRun, UITestResult, VisitorLog,
    TaskExecutionLog, MCPToolCallLog,
]


def admin_url(model, suffix):
    opts = model._meta
    return reverse(f'admin:{opts.app_label}_{opts.model_name}_{suffix}')


class AdminTestBase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='admin-user', password='pass12345',
        )
        self.client.force_login(self.admin)


class AdminRegistrationTests(AdminTestBase):
    def test_business_models_are_registered(self):
        registered = set(admin.site._registry)
        missing = [model.__name__ for model in BUSINESS_MODELS if model not in registered]
        self.assertEqual(missing, [])

    def test_every_registered_changelist_renders(self):
        for model in admin.site._registry:
            with self.subTest(model=model.__name__):
                response = self.client.get(admin_url(model, 'changelist'))
                self.assertEqual(response.status_code, 200)

    def test_site_branding_uses_product_name(self):
        self.assertIn('EasyTesting', admin.site.site_header)

    def test_admin_index_renders(self):
        response = self.client.get(reverse('admin:index'))
        self.assertEqual(response.status_code, 200)

    def test_anonymous_admin_index_redirects_to_login(self):
        self.client.logout()
        response = self.client.get(reverse('admin:index'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login/', response['Location'])


class SecretMaskingTests(AdminTestBase):
    def setUp(self):
        super().setUp()
        self.email_config = EmailConfig.objects.create(
            name='smtp-config',
            email_backend='smtp',
            smtp_host='smtp.example.com',
            smtp_port=587,
            smtp_username='mailer',
            smtp_password='smtp-secret-value',
            api_key='api-secret-value',
            default_from_email='noreply@example.com',
            default_from_name='EasyTesting',
        )
        self.connection = DatabaseConnection.objects.create(
            name='owned-db', host='127.0.0.1', port=3306,
            username='dbuser', database='demo', created_by=self.admin,
        )
        self.connection.set_password('db-secret-value')
        self.connection.save()
        self.mcp = MCPServerConfig.objects.create(
            name='mcp-server', service_url='https://mcp.example.com',
            token='mcp-secret-token', timeout_seconds=30,
        )

    def _change_url(self, model, pk):
        return reverse(f'admin:{model._meta.app_label}_{model._meta.model_name}_change', args=[pk])

    def _assert_body_excludes(self, response, *values):
        body = response.content.decode('utf-8')
        for value in values:
            self.assertNotIn(value, body)

    def test_email_change_page_does_not_render_secrets(self):
        response = self.client.get(self._change_url(EmailConfig, self.email_config.pk))
        self.assertEqual(response.status_code, 200)
        self._assert_body_excludes(response, 'smtp-secret-value', 'api-secret-value')

    def test_blank_email_secrets_are_preserved(self):
        response = self.client.post(self._change_url(EmailConfig, self.email_config.pk), {
            'name': self.email_config.name,
            'email_backend': 'smtp',
            'smtp_host': self.email_config.smtp_host,
            'smtp_port': '587',
            'smtp_username': self.email_config.smtp_username,
            'smtp_password': '',
            'smtp_use_tls': 'on',
            'api_key': '',
            'default_from_email': self.email_config.default_from_email,
            'default_from_name': self.email_config.default_from_name,
            'is_active': '',
            '_save': '保存',
        })
        self.assertEqual(response.status_code, 302)
        self.email_config.refresh_from_db()
        self.assertEqual(self.email_config.smtp_password, 'smtp-secret-value')
        self.assertEqual(self.email_config.api_key, 'api-secret-value')

    def test_new_email_secret_is_stored(self):
        response = self.client.post(self._change_url(EmailConfig, self.email_config.pk), {
            'name': self.email_config.name,
            'email_backend': 'smtp',
            'smtp_host': self.email_config.smtp_host,
            'smtp_port': '587',
            'smtp_username': self.email_config.smtp_username,
            'smtp_password': 'rotated-secret',
            'smtp_use_tls': 'on',
            'api_key': '',
            'default_from_email': self.email_config.default_from_email,
            'default_from_name': self.email_config.default_from_name,
            'is_active': '',
            '_save': '保存',
        })
        self.assertEqual(response.status_code, 302)
        self.email_config.refresh_from_db()
        self.assertEqual(self.email_config.smtp_password, 'rotated-secret')

    def test_database_change_page_does_not_render_password(self):
        response = self.client.get(self._change_url(DatabaseConnection, self.connection.pk))
        self.assertEqual(response.status_code, 200)
        self._assert_body_excludes(
            response, 'db-secret-value', self.connection.password,
        )

    def test_blank_database_password_is_preserved(self):
        stored = self.connection.password
        response = self.client.post(self._change_url(DatabaseConnection, self.connection.pk), {
            'name': self.connection.name,
            'db_type': 'mysql',
            'host': '127.0.0.1',
            'port': '3306',
            'username': 'dbuser',
            'password': '',
            'database': 'demo',
            'charset': 'utf8mb4',
            'connection_timeout': '30',
            'query_timeout': '60',
            'description': '',
            'is_default': '',
            'is_active': 'on',
            '_save': '保存',
        })
        self.assertEqual(response.status_code, 302)
        self.connection.refresh_from_db()
        self.assertEqual(self.connection.password, stored)
        self.assertEqual(self.connection.get_password(), 'db-secret-value')

    def test_database_connection_encrypts_new_admin_password(self):
        response = self.client.post(self._change_url(DatabaseConnection, self.connection.pk), {
            'name': self.connection.name,
            'db_type': 'mysql',
            'host': '127.0.0.1',
            'port': '3306',
            'username': 'dbuser',
            'password': 'rotated-db-secret',
            'database': 'demo',
            'charset': 'utf8mb4',
            'connection_timeout': '30',
            'query_timeout': '60',
            'description': '',
            'is_default': '',
            'is_active': 'on',
            '_save': '保存',
        })
        self.assertEqual(response.status_code, 302)
        self.connection.refresh_from_db()
        self.assertNotEqual(self.connection.password, 'rotated-db-secret')
        self.assertEqual(self.connection.get_password(), 'rotated-db-secret')

    def test_mcp_change_page_does_not_render_token(self):
        response = self.client.get(self._change_url(MCPServerConfig, self.mcp.pk))
        self.assertEqual(response.status_code, 200)
        self._assert_body_excludes(response, 'mcp-secret-token')

    def test_blank_mcp_token_is_preserved(self):
        response = self.client.post(self._change_url(MCPServerConfig, self.mcp.pk), {
            'name': self.mcp.name,
            'description': '',
            'service_url': self.mcp.service_url,
            'token': '',
            'transport': 'http',
            'command': '',
            'working_directory': '',
            'timeout_seconds': '30',
            'is_active': 'on',
            '_save': '保存',
        })
        self.assertEqual(response.status_code, 302)
        self.mcp.refresh_from_db()
        self.assertEqual(self.mcp.token, 'mcp-secret-token')


class ReadOnlyAdminTests(AdminTestBase):
    def test_add_page_is_rejected(self):
        for model in READ_ONLY_MODELS:
            with self.subTest(model=model.__name__):
                response = self.client.get(admin_url(model, 'add'))
                self.assertEqual(response.status_code, 403)

    def test_change_page_is_view_only(self):
        project = Project.objects.create(name='p', created_by=self.admin)
        suite = TestSuite.objects.create(name='s', project=project, created_by=self.admin)
        run = TestRun.objects.create(name='r', project=project, created_by=self.admin)
        test_case = ApiTestCase.objects.create(
            name='c', project=project, request_method='GET', request_url='/',
            created_by=self.admin,
        )
        result = TestResult.objects.create(
            test_run=run, test_case=test_case, status='passed',
        )
        response = self.client.get(reverse(
            'admin:test_manager_testresult_change', args=[result.pk],
        ))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('name="_save"', response.content.decode('utf-8'))


class BulkActionTests(AdminTestBase):
    def test_mark_notifications_read(self):
        unread = [
            Notification.objects.create(
                user=self.admin, notification_type='system',
                title=f'notice-{i}', message='body',
            )
            for i in range(2)
        ]
        response = self.client.post(admin_url(Notification, 'changelist'), {
            'action': 'mark_as_read',
            '_selected_action': [str(item.pk) for item in unread],
            'select_across': '0',
            'index': '0',
        })
        self.assertEqual(response.status_code, 302)
        for item in unread:
            item.refresh_from_db()
            self.assertTrue(item.is_read)
            self.assertIsNotNone(item.read_at)

    def test_toggle_scheduled_tasks(self):
        task = ScheduledTask.objects.create(
            name='nightly', suite_type='api', status='inactive',
            is_enabled=False, created_by=self.admin,
        )
        changelist = admin_url(ScheduledTask, 'changelist')
        response = self.client.post(changelist, {
            'action': 'enable_tasks',
            '_selected_action': [str(task.pk)],
            'select_across': '0',
            'index': '0',
        })
        self.assertEqual(response.status_code, 302)
        task.refresh_from_db()
        self.assertTrue(task.is_enabled)
        self.assertEqual(task.status, 'active')

        response = self.client.post(changelist, {
            'action': 'disable_tasks',
            '_selected_action': [str(task.pk)],
            'select_across': '0',
            'index': '0',
        })
        self.assertEqual(response.status_code, 302)
        task.refresh_from_db()
        self.assertFalse(task.is_enabled)
        self.assertEqual(task.status, 'inactive')


class ChangelistWithRowsTests(AdminTestBase):
    """Regression: display callables must resolve against real related rows."""

    def setUp(self):
        super().setUp()
        self.project = Project.objects.create(name='后台校验项目', created_by=self.admin)
        self.ui_case = ApiTestCase.objects.create(
            name='UI 用例', project=self.project, test_type='ui',
            request_method='GET', request_url='https://example.com', created_by=self.admin,
        )
        self.suite = TestSuite.objects.create(
            name='接口套件', project=self.project, created_by=self.admin,
        )
        TestSuiteCase.objects.create(test_suite=self.suite, test_case=self.ui_case)
        self.ui_suite = UITestSuite.objects.create(
            name='UI 套件', project=self.project, created_by=self.admin,
        )
        UITestSuiteCase.objects.create(ui_test_suite=self.ui_suite, test_case=self.ui_case)
        self.scheduled_task = ScheduledTask.objects.create(
            name='定时任务', suite_type='api', test_suite=self.suite, created_by=self.admin,
        )
        MockData.objects.create(aim='登录数据', data='[1, 2]', created_by=self.admin)

    def test_suite_case_count_matches_related_rows(self):
        suite_admin = admin.site._registry[TestSuite]
        self.assertEqual(suite_admin.case_count_display(self.suite), 1)

    def test_populated_changelists_render(self):
        models = [
            Project, ApiTestCase, TestSuite, TestSuiteCase, UITestSuite,
            UITestSuiteCase, ScheduledTask, MockData,
        ]
        for model in models:
            with self.subTest(model=model.__name__):
                response = self.client.get(admin_url(model, 'changelist'))
                self.assertEqual(response.status_code, 200)

    def test_paginated_changelists_define_ordering(self):
        for model in BUSINESS_MODELS:
            if model._meta.ordering:
                continue
            model_admin = admin.site._registry.get(model)
            if model_admin is None:
                continue
            with self.subTest(model=model.__name__):
                self.assertTrue(model_admin.ordering, '分页列表必须显式指定 ordering')


class SimpleUiMenuTests(AdminTestBase):
    def _menu_urls(self):
        urls = []
        for menu in settings.SIMPLEUI_CONFIG['menus']:
            for model in menu.get('models', []):
                url = model.get('url', '')
                if url.startswith('/'):
                    urls.append(url)
        return urls

    def test_menu_urls_resolve_and_render(self):
        urls = self._menu_urls()
        self.assertTrue(urls)
        for url in urls:
            with self.subTest(url=url):
                self.assertIsNotNone(resolve(url))
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_menu_covers_every_business_model(self):
        urls = set(self._menu_urls())
        for model in admin.site._registry:
            opts = model._meta
            if opts.app_label not in {'test_manager', 'generator', 'auth'}:
                continue
            with self.subTest(model=model.__name__):
                self.assertIn(
                    reverse(f'admin:{opts.app_label}_{opts.model_name}_changelist'),
                    urls,
                )


class GeneratedModelAdminTests(AdminTestBase):
    def test_generator_models_have_search_and_inline_configuration(self):
        requirement_admin = admin.site._registry[Requirement]
        self.assertTrue(requirement_admin.search_fields)
        self.assertTrue(requirement_admin.inlines)

    def test_scheduled_task_suite_column_shows_ui_suite(self):
        project = Project.objects.create(name='p2', created_by=self.admin)
        ui_suite = UITestSuite.objects.create(name='ui-suite', project=project, created_by=self.admin)
        task = ScheduledTask.objects.create(
            name='ui-task', suite_type='ui', ui_test_suite=ui_suite,
            created_by=self.admin,
        )
        model_admin = admin.site._registry[ScheduledTask]
        self.assertIn('suite_display', model_admin.list_display)
        self.assertEqual(model_admin.suite_display(task), 'ui-suite')
