"""AI 测试平台增量数据模型（与 EasyTesting 现有 Project / TestRun / Requirement 关联）。"""
from django.conf import settings
from django.db import models
from django.utils import timezone

from .evidence import VERDICT_PASS, VERDICT_FAIL, VERDICT_UNKNOWN

VERDICT_CHOICES = [
    (VERDICT_PASS, '通过'),
    (VERDICT_FAIL, '失败'),
    (VERDICT_UNKNOWN, '无法判定'),
]


class AgentRun(models.Model):
    """Agent 执行记录。"""
    AGENT_CHOICES = [
        ('generator', '用例生成'),
        ('planner', '计划编排'),
        ('runner', '执行调度'),
        ('analyzer', '失败诊断'),
        ('healer', '自愈修复'),
        ('optimizer', '质量优化'),
    ]
    STATUS_CHOICES = [
        ('pending', '排队中'),
        ('running', '执行中'),
        ('success', '成功'),
        ('completed', '已完成'),
        ('failed', '失败'),
    ]

    agent_type = models.CharField('Agent 类型', max_length=20, choices=AGENT_CHOICES)
    project = models.ForeignKey(
        'test_manager.Project', on_delete=models.CASCADE, null=True, blank=True,
        related_name='agent_runs', verbose_name='所属项目',
    )
    trigger_source = models.CharField('触发来源', max_length=40, default='manual')
    input_summary = models.TextField('输入摘要', blank=True, default='')
    output_json = models.JSONField('结构化输出', default=dict, blank=True)
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default='running')
    verdict = models.CharField('判定', max_length=20, choices=VERDICT_CHOICES, blank=True, default=VERDICT_UNKNOWN)
    model_value = models.CharField('模型标识', max_length=150, blank=True, default='')
    error_message = models.TextField('错误信息', blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='agent_runs', verbose_name='触发人',
    )
    started_at = models.DateTimeField('开始时间', default=timezone.now)
    finished_at = models.DateTimeField('结束时间', null=True, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = 'Agent 执行记录'
        verbose_name_plural = 'Agent 执行记录'
        ordering = ['-id']

    def __str__(self):
        return f'{self.get_agent_type_display()} - {self.get_verdict_display()}'


class CaseContract(models.Model):
    """可版本化、可评审的用例契约（YAML）。"""
    STATUS_CHOICES = [
        ('draft', '待审阅'),
        ('reviewed', '已审阅'),
        ('active', '生效'),
        ('disabled', '停用'),
    ]
    SOURCE_CHOICES = [
        ('ai_generated', 'AI 生成'),
        ('manual', '人工编写'),
        ('recorded', '流量录制'),
        ('healed', '自愈修复'),
    ]

    project = models.ForeignKey(
        'test_manager.Project', on_delete=models.CASCADE, related_name='contracts',
        verbose_name='所属项目',
    )
    requirement = models.ForeignKey(
        'generator.Requirement', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='contracts', verbose_name='关联需求',
    )
    contract_id = models.CharField('契约编号', max_length=120, db_index=True)
    title = models.CharField('契约标题', max_length=500)
    version = models.PositiveIntegerField('版本号', default=1)
    schema_version = models.CharField('Schema 版本', max_length=60, default='ai-easytesting/v1')
    yaml_content = models.TextField('YAML 契约正文')
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default='draft')
    source = models.CharField('来源', max_length=20, choices=SOURCE_CHOICES, default='ai_generated')
    priority = models.CharField('优先级', max_length=10, default='P2')
    traceability = models.JSONField('需求追溯', default=dict, blank=True)
    tags = models.JSONField('标签', default=list, blank=True)
    evidence_complete = models.BooleanField('证据完整', default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='contracts', verbose_name='创建人',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '用例契约'
        verbose_name_plural = '用例契约'
        unique_together = [('project', 'contract_id')]
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.contract_id} · {self.title}'


class EvidenceBundle(models.Model):
    """步骤证据包与三态判定结果。"""
    contract = models.ForeignKey(
        CaseContract, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='evidence_bundles', verbose_name='关联契约',
    )
    test_run = models.ForeignKey(
        'test_manager.TestRun', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='evidence_bundles', verbose_name='关联运行',
    )
    agent_run = models.ForeignKey(
        AgentRun, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='evidence_bundles', verbose_name='关联 Agent 执行',
    )
    verdict = models.CharField('判定', max_length=20, choices=VERDICT_CHOICES, default=VERDICT_UNKNOWN)
    completeness = models.FloatField('证据完整度', default=0.0)
    reasons = models.JSONField('判定依据', default=list, blank=True)
    steps = models.JSONField('步骤证据', default=list, blank=True)
    screenshot_path = models.CharField('截图路径', max_length=500, blank=True, default='')
    dom_snapshot = models.TextField('DOM 快照', blank=True, default='')
    request_response = models.JSONField('请求响应', default=dict, blank=True)
    console_logs = models.JSONField('控制台日志', default=list, blank=True)
    app_state = models.JSONField('应用状态', default=dict, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '证据包'
        verbose_name_plural = '证据包'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_verdict_display()} ({self.completeness:.0%})'


class QualityGate(models.Model):
    """质量门禁规则配置。"""
    GATE_CHOICES = [('pr', 'PR 门禁'), ('release', '发布门禁')]

    project = models.ForeignKey(
        'test_manager.Project', on_delete=models.CASCADE, related_name='quality_gates',
        verbose_name='所属项目',
    )
    name = models.CharField('门禁名称', max_length=120)
    gate_type = models.CharField('门禁类型', max_length=20, choices=GATE_CHOICES, default='pr')
    rules = models.JSONField('规则配置', default=dict, blank=True)
    is_active = models.BooleanField('启用', default=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '质量门禁'
        verbose_name_plural = '质量门禁'
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.name} ({self.get_gate_type_display()})'


class GateEvaluation(models.Model):
    """门禁评估记录。"""
    gate = models.ForeignKey(
        QualityGate, on_delete=models.CASCADE, related_name='evaluations',
        verbose_name='质量门禁',
    )
    test_run = models.ForeignKey(
        'test_manager.TestRun', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='gate_evaluations', verbose_name='关联运行',
    )
    verdict = models.CharField('判定', max_length=20, choices=VERDICT_CHOICES, default=VERDICT_UNKNOWN)
    passed = models.BooleanField('是否放行', default=False)
    metrics = models.JSONField('指标快照', default=dict, blank=True)
    checks = models.JSONField('规则明细', default=list, blank=True)
    junit_xml = models.TextField('JUnit XML', blank=True, default='')
    evaluated_at = models.DateTimeField('评估时间', auto_now_add=True)

    class Meta:
        verbose_name = '门禁评估记录'
        verbose_name_plural = '门禁评估记录'
        ordering = ['-evaluated_at']

    def __str__(self):
        return f'{self.gate.name} - {self.get_verdict_display()}'


class FailureCluster(models.Model):
    """失败聚类与根因归类。"""
    CATEGORY_CHOICES = [
        ('product_bug', '产品缺陷'),
        ('stale_case', '用例/定位器过期'),
        ('env_issue', '环境故障'),
        ('flaky', '不稳定用例'),
        ('unknown', '待补充证据'),
    ]
    STATUS_CHOICES = [
        ('open', '待处理'), ('triaged', '已分诊'), ('resolved', '已解决'), ('ignored', '已忽略'),
    ]

    project = models.ForeignKey(
        'test_manager.Project', on_delete=models.CASCADE, related_name='failure_clusters',
        verbose_name='所属项目',
    )
    fingerprint = models.CharField('失败指纹', max_length=32, db_index=True)
    category = models.CharField('归类', max_length=20, choices=CATEGORY_CHOICES, default='unknown')
    summary = models.TextField('摘要', blank=True, default='')
    root_cause = models.JSONField('根因线索', default=dict, blank=True)
    code_location = models.CharField('代码位置', max_length=500, blank=True, default='')
    occurrences = models.PositiveIntegerField('出现次数', default=1)
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default='open')
    first_seen = models.DateTimeField('首次出现', auto_now_add=True)
    last_seen = models.DateTimeField('最近出现', auto_now=True)

    class Meta:
        verbose_name = '失败聚类'
        verbose_name_plural = '失败聚类'
        unique_together = [('project', 'fingerprint')]
        ordering = ['-occurrences', '-last_seen']

    def __str__(self):
        return f'{self.fingerprint} · {self.get_category_display()} x{self.occurrences}'


class HealingSuggestion(models.Model):
    """候选自愈修复（必须经校验与人工审批）。"""
    STATUS_CHOICES = [
        ('proposed', '待校验'), ('approved', '待应用'), ('rejected', '已拒绝'), ('applied', '已应用'),
    ]

    cluster = models.ForeignKey(
        FailureCluster, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='healing_suggestions', verbose_name='关联聚类',
    )
    contract = models.ForeignKey(
        CaseContract, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='healing_suggestions', verbose_name='关联契约',
    )
    target_field = models.CharField('目标字段', max_length=120, blank=True, default='locator')
    original_locator = models.TextField('原定位器')
    suggested_locator = models.TextField('建议定位器')
    strategy = models.CharField('定位策略', max_length=20, default='text')
    verified = models.BooleanField('已实时校验', default=False)
    confidence = models.FloatField('置信度', default=0.0)
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default='proposed')
    diff_text = models.TextField('变更摘要', blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='healing_suggestions', verbose_name='提出人',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '自愈建议'
        verbose_name_plural = '自愈建议'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_strategy_display()} · {self.get_status_display()}'
