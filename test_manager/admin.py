from django import forms
from django.conf import settings
from django.contrib import admin
from django.db import transaction
from django.utils import timezone

from test_manager.model.db_models import DatabaseConnection
from test_manager.model.email import EmailConfig
from test_manager.model.mockdata import MockData
from test_manager.model.models import (
    Environment, Notification, Project, TestCase, TestCaseGroup, TestReport,
    TestResult, TestRun, TestSuite, TestSuiteCase, TestSuiteGroup, TestSuiteRun,
)
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog
from test_manager.model.ui_models import (
    UITestResult, UITestRun, UITestSession, UITestStep, UITestSuite, UITestSuiteCase,
)
from test_manager.model.visitor import VisitorLog


class MaskedSecretForm(forms.ModelForm):
    """以密码框呈现敏感字段，避免回显已存储的密钥。"""

    secret_fields = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.secret_fields:
            field = self.fields.get(name)
            if field is None:
                continue
            field.widget = forms.PasswordInput(
                render_value=False, attrs={'autocomplete': 'new-password'},
            )
            field.required = False
            field.help_text = '留空则保持原有值'


class PreservingSecretForm(MaskedSecretForm):
    """提交空值时保留原密钥（适用于明文存储的配置）。"""

    def clean(self):
        cleaned_data = super().clean()
        if self.instance.pk:
            for name in self.secret_fields:
                if not cleaned_data.get(name):
                    cleaned_data[name] = getattr(self.instance, name)
        return cleaned_data


class NoCreateChangeAdminMixin:
    """生成类/审计类数据仅允许查看与删除。"""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class EmailConfigAdminForm(PreservingSecretForm):
    secret_fields = ('smtp_password', 'api_key')


class DatabaseConnectionAdminForm(MaskedSecretForm):
    secret_fields = ('password',)


class UITestStepInline(admin.TabularInline):
    model = UITestStep
    extra = 0
    fields = (
        'step_number', 'action_type', 'action_value', 'element_selector',
        'selector_type', 'expected_result', 'timeout', 'description',
    )
    ordering = ('step_number',)


class TestSuiteCaseInline(admin.TabularInline):
    model = TestSuiteCase
    extra = 0
    autocomplete_fields = ('test_case', 'environment')
    ordering = ('order',)


class UITestSuiteCaseInline(admin.TabularInline):
    model = UITestSuiteCase
    extra = 0
    autocomplete_fields = ('test_case',)
    ordering = ('order',)


class ProjectAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'case_count_display', 'requirement_count_display',
        'created_by', 'created_at', 'updated_at',
    )
    search_fields = ('name', 'description')
    list_filter = ('created_at', 'updated_at')
    list_select_related = ('created_by',)
    readonly_fields = ('created_at', 'updated_at')
    list_per_page = 20

    @admin.display(description='用例数')
    def case_count_display(self, obj):
        return obj.case_count()

    @admin.display(description='需求数')
    def requirement_count_display(self, obj):
        return obj.requirement_count()


class EnvironmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'project', 'base_url', 'updated_at')
    ordering = ('-created_at',)
    search_fields = ('name', 'base_url', 'project__name')
    list_filter = ('project', 'created_at')
    autocomplete_fields = ('project',)
    list_select_related = ('project',)
    readonly_fields = ('created_at', 'updated_at')
    list_per_page = 20


class TestCaseAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'project', 'test_type', 'request_method', 'request_url',
        'expected_status_code', 'skip_test', 'run_count', 'created_by',
    )
    ordering = ('-created_at',)
    search_fields = ('name', 'description', 'request_url')
    list_filter = (
        'test_type', 'project', 'request_method', 'skip_test', 'created_at',
    )
    autocomplete_fields = ('project', 'group')
    list_select_related = ('project', 'group', 'created_by')
    readonly_fields = ('created_at', 'updated_at', 'run_count')
    inlines = (UITestStepInline,)
    list_per_page = 20


class TestSuiteAdmin(admin.ModelAdmin):
    list_display = ('name', 'project', 'case_count_display', 'created_by', 'created_at')
    ordering = ('-created_at',)
    search_fields = ('name', 'description', 'project__name')
    list_filter = ('project', 'created_at')
    autocomplete_fields = ('project', 'group')
    list_select_related = ('project', 'group', 'created_by')
    readonly_fields = ('created_at', 'updated_at')
    inlines = (TestSuiteCaseInline,)
    list_per_page = 20

    @admin.display(description='用例数')
    def case_count_display(self, obj):
        return obj.testsuitecase_set.count()


class TestCaseGroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'project', 'parent', 'created_at')
    search_fields = ('name',)
    list_filter = ('project', 'created_at')
    autocomplete_fields = ('project', 'parent')
    list_select_related = ('project', 'parent')
    readonly_fields = ('created_at', 'updated_at')
    list_per_page = 20


class TestSuiteGroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'project', 'parent', 'created_at')
    search_fields = ('name',)
    list_filter = ('project', 'created_at')
    autocomplete_fields = ('project', 'parent')
    list_select_related = ('project', 'parent')
    readonly_fields = ('created_at', 'updated_at')
    list_per_page = 20


class TestSuiteCaseAdmin(admin.ModelAdmin):
    list_display = ('test_suite', 'test_case', 'environment', 'order')
    search_fields = ('test_suite__name', 'test_case__name')
    list_filter = ('test_suite',)
    autocomplete_fields = ('test_suite', 'test_case', 'environment')
    list_select_related = ('test_suite', 'test_case', 'environment')
    list_per_page = 20


class TestRunAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'project', 'test_suite', 'environment', 'status',
        'start_time', 'end_time', 'created_by',
    )
    ordering = ('-created_at',)
    search_fields = ('name', 'project__name', 'test_suite__name')
    list_filter = ('project', 'status', 'created_at')
    autocomplete_fields = ('project', 'test_suite', 'test_suite_run', 'environment')
    list_select_related = ('project', 'test_suite', 'environment', 'created_by')
    readonly_fields = ('created_at',)
    date_hierarchy = 'created_at'
    list_per_page = 20


class TestResultAdmin(NoCreateChangeAdminMixin, admin.ModelAdmin):
    list_display = (
        'test_run', 'test_case', 'status', 'response_time',
        'response_status_code', 'created_at',
    )
    ordering = ('-created_at',)
    search_fields = ('test_case__name', 'test_run__name', 'error_message')
    list_filter = ('status', 'created_at')
    autocomplete_fields = ('test_run', 'test_case', 'environment')
    list_select_related = ('test_run', 'test_case', 'environment')
    date_hierarchy = 'created_at'
    list_per_page = 20


class TestSuiteRunAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'project', 'test_suite', 'environment', 'status',
        'start_time', 'end_time', 'created_by',
    )
    ordering = ('-created_at',)
    search_fields = ('name', 'project__name', 'test_suite__name')
    list_filter = ('project', 'status', 'created_at')
    autocomplete_fields = ('project', 'test_suite', 'environment', 'created_by')
    list_select_related = ('project', 'test_suite', 'environment')
    date_hierarchy = 'created_at'
    list_per_page = 20


class TestReportAdmin(NoCreateChangeAdminMixin, admin.ModelAdmin):
    list_display = (
        'name', 'project', 'report_type', 'report_format',
        'created_by', 'created_at',
    )
    search_fields = ('name', 'description')
    list_filter = ('project', 'report_type', 'report_format', 'created_at')
    autocomplete_fields = ('project', 'test_run', 'test_suite_run', 'test_results', 'created_by')
    list_select_related = ('project', 'created_by')
    date_hierarchy = 'created_at'
    list_per_page = 20


class EmailConfigAdmin(admin.ModelAdmin):
    form = EmailConfigAdminForm
    list_display = (
        'name', 'email_backend', 'default_from_email', 'default_from_name',
        'smtp_host', 'smtp_port', 'smtp_username', 'is_active', 'updated_at',
    )
    ordering = ('-created_at',)
    search_fields = ('name', 'email_backend', 'default_from_email', 'default_from_name')
    list_filter = ('email_backend', 'is_active', 'created_at')
    readonly_fields = ('created_at', 'updated_at')
    actions = ('activate_configs',)
    fieldsets = (
        ('基本信息', {'fields': ('name', 'is_active', 'email_backend')}),
        ('SMTP 设置', {
            'fields': (
                'smtp_host', 'smtp_port', 'smtp_username', 'smtp_password',
                'smtp_use_tls', 'smtp_use_ssl',
            ),
        }),
        ('API 设置', {'fields': ('api_key',)}),
        ('发件人', {'fields': ('default_from_email', 'default_from_name')}),
        ('时间', {'fields': ('created_at', 'updated_at')}),
    )
    list_per_page = 20

    @admin.action(description='激活所选邮件配置')
    def activate_configs(self, request, queryset):
        selected = list(queryset.values_list('pk', flat=True))
        with transaction.atomic():
            EmailConfig.objects.filter(is_active=True).exclude(pk__in=selected).update(is_active=False)
            updated = EmailConfig.objects.filter(pk__in=selected).update(is_active=True)
        self.message_user(request, f'已激活 {updated} 个邮件配置')


class VisitorLogAdmin(NoCreateChangeAdminMixin, admin.ModelAdmin):
    list_display = ('created_at', 'user', 'ip_address', 'path', 'method', 'browser', 'os')
    search_fields = ('ip_address', 'path', 'user__username', 'user_agent')
    list_filter = ('method', 'created_at')
    date_hierarchy = 'created_at'
    list_select_related = ('user',)
    list_per_page = 50

    @admin.display(description='浏览器')
    def browser(self, obj):
        return obj.browser

    @admin.display(description='操作系统')
    def os(self, obj):
        return obj.os


class NotificationAdmin(admin.ModelAdmin):
    list_display = ('user', 'title', 'notification_type', 'is_read', 'created_at')
    search_fields = ('user__username', 'title', 'message')
    list_filter = ('notification_type', 'is_read', 'created_at')
    date_hierarchy = 'created_at'
    autocomplete_fields = ('user',)
    list_select_related = ('user',)
    readonly_fields = ('created_at', 'read_at')
    actions = ('mark_as_read',)
    list_per_page = 20

    @admin.action(description='标记所选通知为已读')
    def mark_as_read(self, request, queryset):
        updated = queryset.filter(is_read=False).update(is_read=True, read_at=timezone.now())
        self.message_user(request, f'已标记 {updated} 条通知为已读')


class MockDataAdmin(admin.ModelAdmin):
    list_display = ('aim', 'description', 'count_data_display', 'created_by', 'created_at')
    ordering = ('-created_at',)
    search_fields = ('aim', 'description', 'data')
    list_filter = ('created_by', 'created_at')
    autocomplete_fields = ('created_by',)
    list_select_related = ('created_by',)
    readonly_fields = ('created_at', 'updated_at')
    list_per_page = 20

    @admin.display(description='数据条数')
    def count_data_display(self, obj):
        return obj.count_data


class DatabaseConnectionAdmin(admin.ModelAdmin):
    form = DatabaseConnectionAdminForm
    list_display = (
        'name', 'db_type', 'host', 'port', 'database',
        'has_password_display', 'is_default', 'is_active', 'created_by', 'updated_at',
    )
    search_fields = ('name', 'host', 'database', 'username')
    list_filter = ('db_type', 'is_default', 'is_active', 'ssl_enabled')
    autocomplete_fields = ('created_by',)
    list_select_related = ('created_by',)
    readonly_fields = ('created_at', 'updated_at', 'last_tested_at', 'last_connected_at')
    fieldsets = (
        ('基本信息', {'fields': ('name', 'db_type', 'is_default', 'is_active', 'description')}),
        ('连接信息', {'fields': ('host', 'port', 'username', 'password', 'database', 'charset')}),
        ('超时设置', {'fields': ('connection_timeout', 'query_timeout')}),
        ('SSL 配置', {'fields': ('ssl_enabled', 'ssl_ca', 'ssl_cert', 'ssl_key')}),
        ('时间', {
            'fields': (
                'created_at', 'updated_at', 'last_tested_at', 'last_connected_at',
                'created_by',
            ),
        }),
    )
    list_per_page = 20

    @admin.display(boolean=True, description='已设置密码')
    def has_password_display(self, obj):
        return bool(obj.password)

    def save_model(self, request, obj, form, change):
        raw_password = form.cleaned_data.get('password') or ''
        if raw_password:
            obj.set_password(raw_password)
        elif change:
            obj.password = DatabaseConnection.objects.only('password').get(pk=obj.pk).password
        else:
            obj.password = ''
        super().save_model(request, obj, form, change)


class ScheduledTaskAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'suite_type', 'suite_display', 'environment',
        'schedule_type', 'status', 'is_enabled', 'next_run_time', 'created_by',
    )
    search_fields = ('name', 'description')
    list_filter = ('suite_type', 'schedule_type', 'status', 'is_enabled')
    autocomplete_fields = ('test_suite', 'ui_test_suite', 'environment', 'created_by')
    list_select_related = ('test_suite', 'ui_test_suite', 'environment', 'created_by')
    readonly_fields = (
        'celery_task_id', 'last_run_time', 'next_run_time', 'total_runs',
        'successful_runs', 'failed_runs', 'created_at', 'updated_at',
    )
    date_hierarchy = 'created_at'
    actions = ('enable_tasks', 'disable_tasks')
    list_per_page = 20

    @admin.display(description='关联套件')
    def suite_display(self, obj):
        return obj.suite_name

    @admin.action(description='启用所选任务')
    def enable_tasks(self, request, queryset):
        updated = queryset.update(is_enabled=True, status='active')
        self.message_user(request, f'已启用 {updated} 个任务')

    @admin.action(description='停用所选任务')
    def disable_tasks(self, request, queryset):
        updated = queryset.update(is_enabled=False, status='inactive')
        self.message_user(request, f'已停用 {updated} 个任务')


class TaskExecutionLogAdmin(NoCreateChangeAdminMixin, admin.ModelAdmin):
    list_display = (
        'scheduled_task', 'status', 'start_time', 'end_time', 'duration',
        'total_test_cases', 'passed_test_cases', 'failed_test_cases',
    )
    search_fields = ('scheduled_task__name', 'error_message')
    list_filter = ('status', 'start_time')
    autocomplete_fields = ('scheduled_task', 'test_run', 'ui_test_run')
    list_select_related = ('scheduled_task', 'test_run', 'ui_test_run')
    date_hierarchy = 'start_time'
    list_per_page = 20


class UITestSuiteAdmin(admin.ModelAdmin):
    list_display = ('name', 'project', 'case_count_display', 'created_by', 'created_at')
    search_fields = ('name', 'description', 'project__name')
    list_filter = ('project', 'created_at')
    autocomplete_fields = ('project', 'created_by')
    list_select_related = ('project', 'created_by')
    readonly_fields = ('created_at', 'updated_at')
    inlines = (UITestSuiteCaseInline,)
    list_per_page = 20

    @admin.display(description='用例数')
    def case_count_display(self, obj):
        return obj.case_count


class UITestSuiteCaseAdmin(admin.ModelAdmin):
    list_display = ('ui_test_suite', 'test_case', 'order')
    search_fields = ('ui_test_suite__name', 'test_case__name')
    list_filter = ('ui_test_suite',)
    autocomplete_fields = ('ui_test_suite', 'test_case')
    list_select_related = ('ui_test_suite', 'test_case')
    list_per_page = 20


class UITestStepAdmin(admin.ModelAdmin):
    list_display = (
        'test_case', 'step_number', 'action_type', 'selector_type',
        'element_selector', 'timeout', 'updated_at',
    )
    search_fields = ('test_case__name', 'element_selector', 'action_value', 'description')
    list_filter = ('action_type', 'selector_type')
    autocomplete_fields = ('test_case',)
    list_select_related = ('test_case',)
    readonly_fields = ('created_at', 'updated_at')
    list_per_page = 20


class UITestResultAdmin(NoCreateChangeAdminMixin, admin.ModelAdmin):
    list_display = (
        'test_case', 'status', 'execution_source', 'browser_type',
        'duration', 'steps_passed', 'steps_failed', 'created_at',
    )
    search_fields = ('test_case__name', 'error_message')
    list_filter = ('status', 'execution_source', 'browser_type', 'created_at')
    autocomplete_fields = (
        'test_run', 'ui_test_run', 'ui_test_suite', 'test_case', 'environment',
    )
    list_select_related = ('test_case', 'ui_test_suite', 'environment')
    date_hierarchy = 'created_at'
    list_per_page = 20


class UITestRunAdmin(NoCreateChangeAdminMixin, admin.ModelAdmin):
    list_display = (
        'name', 'project', 'ui_test_suite', 'status', 'total_cases',
        'passed_cases', 'failed_cases', 'error_cases', 'start_time', 'end_time',
    )
    search_fields = ('name', 'project__name', 'ui_test_suite__name')
    list_filter = ('project', 'status', 'created_at')
    autocomplete_fields = ('project', 'ui_test_suite', 'created_by')
    list_select_related = ('project', 'ui_test_suite', 'created_by')
    date_hierarchy = 'created_at'
    list_per_page = 20


class UITestSessionAdmin(admin.ModelAdmin):
    list_display = (
        'session_id', 'browser_type', 'status', 'user', 'project',
        'process_id', 'last_activity_at',
    )
    search_fields = ('session_id', 'user__username')
    list_filter = ('status', 'browser_type')
    autocomplete_fields = ('user', 'project')
    list_select_related = ('user', 'project')
    list_per_page = 20


admin.site.register(Project, ProjectAdmin)
admin.site.register(Environment, EnvironmentAdmin)
admin.site.register(TestCase, TestCaseAdmin)
admin.site.register(TestSuite, TestSuiteAdmin)
admin.site.register(TestCaseGroup, TestCaseGroupAdmin)
admin.site.register(TestSuiteGroup, TestSuiteGroupAdmin)
admin.site.register(TestSuiteCase, TestSuiteCaseAdmin)
admin.site.register(TestRun, TestRunAdmin)
admin.site.register(TestSuiteRun, TestSuiteRunAdmin)
admin.site.register(TestResult, TestResultAdmin)
admin.site.register(TestReport, TestReportAdmin)
admin.site.register(EmailConfig, EmailConfigAdmin)
admin.site.register(VisitorLog, VisitorLogAdmin)
admin.site.register(Notification, NotificationAdmin)
admin.site.register(MockData, MockDataAdmin)
admin.site.register(DatabaseConnection, DatabaseConnectionAdmin)
admin.site.register(ScheduledTask, ScheduledTaskAdmin)
admin.site.register(TaskExecutionLog, TaskExecutionLogAdmin)
admin.site.register(UITestSuite, UITestSuiteAdmin)
admin.site.register(UITestSuiteCase, UITestSuiteCaseAdmin)
admin.site.register(UITestStep, UITestStepAdmin)
admin.site.register(UITestRun, UITestRunAdmin)
admin.site.register(UITestResult, UITestResultAdmin)
admin.site.register(UITestSession, UITestSessionAdmin)

admin.site.site_header = f'{settings.APP_NAME}测试管理后台'
admin.site.site_title = f'{settings.APP_NAME}测试管理后台'
admin.site.index_title = f'{settings.APP_NAME}测试管理后台'
