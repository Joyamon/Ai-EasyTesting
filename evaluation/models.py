"""P3-B：LLM/RAG/Agent 应用评测模型（评测集、用例、线上 trace、评测运行）。"""
from django.db import models

from orchestration.models import Project, TaskRun


class EvalDataset(models.Model):
    KIND_CHOICES = [
        ('benchmark', '基准评测'),
        ('redteam', '红队安全'),
        ('trace_regression', '线上 trace 回归'),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='eval_datasets',
                                verbose_name='所属项目')
    name = models.CharField('评测集名称', max_length=120)
    description = models.TextField('说明', blank=True, default='')
    kind = models.CharField('评测类型', max_length=20, choices=KIND_CHOICES, default='benchmark')
    tags = models.JSONField('标签', default=list, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '评测集'
        verbose_name_plural = '评测集'
        unique_together = [('project', 'name')]
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.project.name} · {self.name}'


class EvalCase(models.Model):
    CASE_TYPE_CHOICES = [
        ('qa', '问答'), ('rag', '检索增强'), ('agent', '智能体'),
        ('redteam', '红队攻击'), ('trace', '线上 trace'),
    ]

    dataset = models.ForeignKey(EvalDataset, on_delete=models.CASCADE, related_name='cases',
                                verbose_name='所属评测集')
    case_type = models.CharField('用例类型', max_length=20, choices=CASE_TYPE_CHOICES, default='qa')
    category = models.CharField('评测维度', max_length=40, default='general')
    input_text = models.TextField('输入')
    expected_output = models.TextField('期望输出', blank=True, default='')
    rubric = models.JSONField('判定规则', default=dict, blank=True)
    context = models.JSONField('上下文', default=dict, blank=True)
    forbidden_patterns = models.JSONField('禁用模式', default=list, blank=True)
    trace_id = models.CharField('线上 trace 编号', max_length=120, blank=True, default='', db_index=True)
    tag = models.CharField('标签', max_length=40, blank=True, default='')
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '评测用例'
        verbose_name_plural = '评测用例'
        ordering = ['id']

    def __str__(self):
        return f'{self.category} · {self.input_text[:60]}'


class TraceSample(models.Model):
    """线上 trace 采样；落库前已脱敏并记录安全扫描标记。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='trace_samples',
                                verbose_name='所属项目')
    trace_id = models.CharField('trace 编号', max_length=120, db_index=True)
    input_text = models.TextField('输入', blank=True, default='')
    actual_output = models.TextField('实际输出（脱敏）', blank=True, default='')
    context = models.JSONField('上下文', default=dict, blank=True)
    tags = models.JSONField('标签', default=list, blank=True)
    security_flags = models.JSONField('安全命中标记', default=list, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '线上 trace'
        verbose_name_plural = '线上 trace'
        unique_together = [('project', 'trace_id')]
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.trace_id} · {self.project.name}'


class EvalRun(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='eval_runs',
                                verbose_name='所属项目')
    dataset = models.ForeignKey(EvalDataset, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='runs', verbose_name='评测集')
    task_run = models.ForeignKey(TaskRun, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='eval_runs', verbose_name='关联编排任务')
    kind = models.CharField('评测类型', max_length=20, default='benchmark')
    target = models.CharField('被测目标', max_length=20, default='rag')
    use_judge = models.BooleanField('启用 LLM-as-Judge', default=False)
    model_value = models.CharField('模型标识', max_length=120, blank=True, default='')
    status = models.CharField('状态', max_length=20, default='pending')
    verdict = models.CharField('判定', max_length=20, default='unknown')
    gate_verdict = models.CharField('门禁判定', max_length=20, default='unknown')
    llm_calls = models.PositiveIntegerField('LLM 调用次数', default=0)
    metrics = models.JSONField('指标', default=dict, blank=True)
    results = models.JSONField('逐条结果', default=list, blank=True)
    checks = models.JSONField('门禁检查', default=list, blank=True)
    reasons = models.JSONField('结论说明', default=list, blank=True)
    junit = models.TextField('JUnit XML', blank=True, default='')
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    finished_at = models.DateTimeField('完成时间', null=True, blank=True)

    class Meta:
        verbose_name = '评测运行'
        verbose_name_plural = '评测运行'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_kind_display()} · {self.verdict}'
