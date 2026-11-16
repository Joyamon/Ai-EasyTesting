from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone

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
        ('P0', 'P0'),
        ('P1', 'P1'),
        ('P2', 'P2'),
        ('P3', 'P3'),
        ('P4', 'P4'),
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
    priority = models.CharField('优先级', max_length=10, choices=PRIORITY_CHOICES, default='P2')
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


class Skill(models.Model):
    """用户上传的生成技能（Markdown 提示词包）"""
    name = models.CharField('技能名称', max_length=100, unique=True)
    description = models.TextField('技能描述', blank=True, default='')
    prompt_text = models.TextField('提示词正文')
    source_filename = models.CharField('来源文件', max_length=255, blank=True, default='')
    package_file = models.FileField('技能包', upload_to='skill_packages/', blank=True, null=True)
    package_dir = models.CharField('解包目录', max_length=255, blank=True, default='')
    package_file_count = models.PositiveIntegerField('包内文件数', default=0)
    is_active = models.BooleanField('启用状态', default=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        related_name='generation_skills',
        verbose_name='上传人',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '生成技能'
        verbose_name_plural = '生成技能'
        ordering = ['-is_active', 'name']

    def __str__(self):
        return self.name

    @property
    def prompt_preview(self):
        text = self.prompt_text.strip()
        return text[:120] + ('...' if len(text) > 120 else '')

    @property
    def package_files(self):
        """技能包内的文件列表（相对路径，最多 50 条）"""
        if not self.package_dir:
            return []
        from pathlib import Path as _Path
        from django.conf import settings as _settings

        root = _Path(_settings.MEDIA_ROOT) / self.package_dir
        if not root.is_dir():
            return []
        return sorted(
            str(path.relative_to(root)).replace('\\', '/')
            for path in root.rglob('*') if path.is_file()
        )[:50]


class LLMConfig(models.Model):
    """大模型供应商配置"""

    PROVIDER_QWEN = 'qwen'
    PROVIDER_DEEPSEEK = 'deepseek'
    PROVIDER_CHOICES = [
        (PROVIDER_QWEN, '通义千问'),
        (PROVIDER_DEEPSEEK, 'DeepSeek'),
    ]

    name = models.CharField('配置名称', max_length=100, unique=True)
    provider = models.CharField('供应商', max_length=20, choices=PROVIDER_CHOICES)
    api_key = models.TextField('API Key', blank=True, default='')
    base_url = models.CharField('Base URL', max_length=500, blank=True, default='')
    is_default = models.BooleanField('默认配置', default=False)
    is_active = models.BooleanField('启用状态', default=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        related_name='llm_configs',
        verbose_name='创建人',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)
    models = models.JSONField('模型清单', default=list, blank=True)

    class Meta:
        verbose_name = '大模型配置'
        verbose_name_plural = '大模型配置'

    def __str__(self):
        return f'{self.name} ({self.get_provider_display()})'

    @property
    def masked_api_key(self):
        key = self.api_key or ''
        if not key:
            return ''
        if len(key) <= 8:
            return '****'
        return f'{key[:4]}****{key[-4:]}'


GENERATION_STALE_SECONDS = 600
GENERATION_FAILED_CARD_MINUTES = 30


class GenerationTask(models.Model):
    """AI 生成用例的异步任务"""

    STATUS_PENDING = 'pending'
    STATUS_RUNNING = 'running'
    STATUS_SUCCESS = 'success'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [
        (STATUS_PENDING, '排队中'),
        (STATUS_RUNNING, '执行中'),
        (STATUS_SUCCESS, '成功'),
        (STATUS_FAILED, '失败'),
    ]

    STAGE_QUEUED = 'queued'
    STAGE_CALLING = 'calling_model'
    STAGE_PARSING = 'parsing'
    STAGE_SAVING = 'saving'
    STAGE_DONE = 'done'
    STAGE_FAILED = 'failed'
    STAGE_CHOICES = [
        (STAGE_QUEUED, '排队中'),
        (STAGE_CALLING, '正在调用模型'),
        (STAGE_PARSING, '解析模型响应'),
        (STAGE_SAVING, '写入测试用例'),
        (STAGE_DONE, '已完成'),
        (STAGE_FAILED, '失败'),
    ]

    requirement = models.ForeignKey(
        Requirement, on_delete=models.CASCADE, related_name='generation_tasks',
    )
    skill_name = models.CharField('技能名称', max_length=100)
    skill_prompt = models.TextField('技能提示词快照', blank=True, default='')
    model_label = models.CharField('模型', max_length=150)
    model_value = models.CharField('模型标识', max_length=100)
    clear_existing = models.BooleanField('重新生成', default=False)
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    stage = models.CharField('阶段', max_length=30, choices=STAGE_CHOICES, default=STAGE_QUEUED)
    error_message = models.TextField('失败原因', blank=True, default='')
    cases_created = models.IntegerField('写入条数', default=0)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='generation_tasks',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    started_at = models.DateTimeField('开始时间', null=True, blank=True)
    finished_at = models.DateTimeField('结束时间', null=True, blank=True)

    class Meta:
        verbose_name = '用例生成任务'
        verbose_name_plural = '用例生成任务'
        ordering = ['-id']

    def __str__(self):
        return f'{self.requirement.title} - {self.stage_label}'

    @property
    def stage_label(self):
        return dict(self.STAGE_CHOICES).get(self.stage, self.stage)

    @property
    def is_active(self):
        return self.status in (self.STATUS_PENDING, self.STATUS_RUNNING)

    @property
    def elapsed_seconds(self):
        if not self.started_at:
            return 0
        end = self.finished_at or timezone.now()
        return max(0, int((end - self.started_at).total_seconds()))

    @property
    def is_stale(self):
        return self.is_active and self.elapsed_seconds > GENERATION_STALE_SECONDS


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
