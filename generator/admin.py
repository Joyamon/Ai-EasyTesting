from django.contrib import admin

from generator.models import MCPServerConfig, MCPToolCallLog, Requirement, TestCase
from test_manager.admin import (
    NoCreateChangeAdminMixin, PreservingSecretForm,
)


class MCPServerConfigAdminForm(PreservingSecretForm):
    secret_fields = ('token',)


class GeneratedTestCaseInline(admin.TabularInline):
    model = TestCase
    fk_name = 'requirement'
    extra = 0
    fields = ('title', 'priority', 'category', 'expected_result', 'is_auto_generated')
    ordering = ('priority', 'id')


class RequirementAdmin(admin.ModelAdmin):
    list_display = ('title', 'project', 'case_count_display', 'created_at', 'updated_at')
    search_fields = ('title', 'raw_text', 'project__name')
    list_filter = ('project', 'created_at')
    autocomplete_fields = ('project',)
    list_select_related = ('project',)
    readonly_fields = ('created_at', 'updated_at')
    inlines = (GeneratedTestCaseInline,)
    list_per_page = 20

    @admin.display(description='生成用例数')
    def case_count_display(self, obj):
        return obj.case_count()


class GeneratedTestCaseAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'requirement', 'priority', 'category',
        'is_auto_generated', 'created_at',
    )
    search_fields = ('title', 'expected_result', 'requirement__title')
    list_filter = ('priority', 'category', 'is_auto_generated', 'created_at')
    autocomplete_fields = ('requirement',)
    list_select_related = ('requirement',)
    readonly_fields = ('created_at', 'updated_at')
    list_per_page = 20


class MCPServerConfigAdmin(admin.ModelAdmin):
    form = MCPServerConfigAdminForm
    list_display = (
        'name', 'transport', 'target_display', 'token_configured',
        'timeout_seconds', 'is_active', 'last_test_success', 'updated_at',
    )
    search_fields = ('name', 'description', 'service_url', 'command')
    list_filter = ('transport', 'is_active', 'last_test_success')
    autocomplete_fields = ('created_by',)
    list_select_related = ('created_by',)
    readonly_fields = ('created_at', 'updated_at', 'last_tested_at', 'last_test_success', 'last_test_message')
    list_per_page = 20

    @admin.display(description='目标地址')
    def target_display(self, obj):
        return obj.get_target_display()

    @admin.display(boolean=True, description='已配置 Token')
    def token_configured(self, obj):
        return obj.has_token


class MCPToolCallLogAdmin(NoCreateChangeAdminMixin, admin.ModelAdmin):
    list_display = ('server', 'tool_name', 'success', 'duration_ms', 'created_by', 'created_at')
    search_fields = ('server__name', 'tool_name', 'error_message')
    list_filter = ('success', 'created_at')
    autocomplete_fields = ('server', 'created_by')
    list_select_related = ('server', 'created_by')
    date_hierarchy = 'created_at'
    list_per_page = 20


admin.site.register(Requirement, RequirementAdmin)
admin.site.register(TestCase, GeneratedTestCaseAdmin)
admin.site.register(MCPServerConfig, MCPServerConfigAdmin)
admin.site.register(MCPToolCallLog, MCPToolCallLogAdmin)
