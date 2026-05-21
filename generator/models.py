from django.db import models
from django.contrib.auth.models import User

from test_manager.model.models import Project


# class Project(models.Model):
#     """项目"""
#     name = models.CharField('项目名称', max_length=200)
#     description = models.TextField('项目描述', blank=True)
#     created_at = models.DateTimeField('创建时间', auto_now_add=True)
#     updated_at = models.DateTimeField('更新时间', auto_now=True)
#
#     class Meta:
#         verbose_name = '项目'
#         verbose_name_plural = '项目'
#         ordering = ['-created_at']
#
#     def __str__(self):
#         return self.name
#
#     def requirement_count(self):
#         return self.requirement_set.count()
#
#     def case_count(self):
#         return TestCase.objects.filter(requirement__project=self).count()


class Requirement(models.Model):
    """需求"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, verbose_name='所属项目')
    title = models.CharField('需求标题', max_length=300, default='未命名需求')
    raw_text = models.TextField('需求描述', blank=True, default='')
    extracted_features = models.JSONField('提取的功能点', default=dict, blank=True)
    # 附件支持
    attachment = models.FileField(
        '需求附件', upload_to='requirement_attachments/', blank=True, null=True
    )
    attachment_name = models.CharField('附件文件名', max_length=255, blank=True, default='')
    attachment_text = models.TextField('附件解析文本', blank=True, default='')
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '需求'
        verbose_name_plural = '需求'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.project.name} - {self.title}'

    def case_count(self):
        return self.testcase_set.count()


class TestCase(models.Model):
    """测试用例"""
    PRIORITY_CHOICES = [
        ('High', '高'),
        ('Medium', '中'),
        ('Low', '低'),
    ]
    CATEGORY_CHOICES = [
        ('功能测试', '功能测试'),
        ('边界值', '边界值'),
        ('异常测试', '异常测试'),
        ('格式校验', '格式校验'),
        ('权限测试', '权限测试'),
        ('性能测试', '性能测试'),
        ('其他', '其他'),
    ]

    requirement = models.ForeignKey(Requirement, on_delete=models.CASCADE, verbose_name='所属需求')
    title = models.CharField('用例标题', max_length=500)
    preconditions = models.TextField('前置条件', blank=True)
    steps = models.JSONField('测试步骤', default=list)
    expected_result = models.TextField('预期结果')
    priority = models.CharField('优先级', max_length=10, choices=PRIORITY_CHOICES, default='Medium')
    category = models.CharField('用例类别', max_length=50, choices=CATEGORY_CHOICES, blank=True, default='功能测试')
    is_auto_generated = models.BooleanField('自动生成', default=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '测试用例'
        verbose_name_plural = '测试用例'
        ordering = ['priority', 'category', 'id']

    def __str__(self):
        return self.title

    def steps_display(self):
        """步骤列表显示"""
        if isinstance(self.steps, list):
            return self.steps
        return []


class MCPServerConfig(models.Model):
    """MCP 服务配置"""

    TRANSPORT_HTTP = 'http'
    TRANSPORT_STDIO = 'stdio'
    TRANSPORT_CHOICES = [
        (TRANSPORT_HTTP, 'Streamable HTTP'),
        (TRANSPORT_STDIO, 'stdio'),
    ]

    name = models.CharField('配置名称', max_length=120)
    description = models.TextField('描述', blank=True, default='')
    service_url = models.URLField('服务 URL', max_length=500, blank=True, default='')
    token = models.TextField('访问 Token', blank=True, default='')
    transport = models.CharField('传输方式', max_length=20, choices=TRANSPORT_CHOICES, default=TRANSPORT_HTTP)
    command = models.CharField('启动命令', max_length=255, blank=True, default='')
    arguments = models.JSONField('启动参数', default=list, blank=True)
    working_directory = models.CharField('工作目录', max_length=500, blank=True, default='')
    environment = models.JSONField('环境变量', default=dict, blank=True)
    timeout_seconds = models.PositiveIntegerField('请求超时(秒)', default=30)
    is_active = models.BooleanField('启用状态', default=True)
    last_tested_at = models.DateTimeField('最后测试时间', null=True, blank=True)
    last_test_success = models.BooleanField('最后测试结果', null=True, blank=True)
    last_test_message = models.TextField('最后测试信息', blank=True, default='')
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        related_name='mcp_server_configs',
        verbose_name='创建人',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = 'MCP 服务配置'
        verbose_name_plural = 'MCP 服务配置'
        ordering = ['-is_active', '-updated_at']

    def __str__(self):
        return self.name

    def get_target_display(self):
        if self.service_url:
            return self.service_url
        parts = [self.command] + [str(arg) for arg in (self.arguments or [])]
        return ' '.join(parts)

    @property
    def has_token(self):
        return bool((self.token or '').strip())


class MCPToolCallLog(models.Model):
    """MCP 工具调用记录"""

    server = models.ForeignKey(
        MCPServerConfig,
        on_delete=models.CASCADE,
        related_name='call_logs',
        verbose_name='MCP 服务',
    )
    tool_name = models.CharField('工具名称', max_length=255)
    arguments = models.JSONField('调用参数', default=dict, blank=True)
    success = models.BooleanField('是否成功', default=False)
    response_data = models.JSONField('响应数据', default=dict, blank=True)
    response_text = models.TextField('响应文本', blank=True, default='')
    error_message = models.TextField('错误信息', blank=True, default='')
    duration_ms = models.PositiveIntegerField('耗时(ms)', default=0)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        related_name='mcp_tool_call_logs',
        verbose_name='调用人',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField('调用时间', auto_now_add=True)

    class Meta:
        verbose_name = 'MCP 工具调用记录'
        verbose_name_plural = 'MCP 工具调用记录'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.server.name} - {self.tool_name}'
