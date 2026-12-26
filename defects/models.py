"""P3 探索式测试与缺陷闭环模型。"""
from django.db import models
from django.utils import timezone

from orchestration.models import Project, TaskRun


class Defect(models.Model):
    """自动复现确认后生成的缺陷单；按稳定指纹去重。"""
    SEVERITY_CHOICES = [('P0', '阻塞'), ('P1', '严重'), ('P2', '一般'), ('P3', '轻微')]
    STATUS_CHOICES = [('open', '待处理'), ('triaged', '已分诊'),
                      ('fixed', '已修复'), ('closed', '已关闭'), ('dismissed', '已忽略')]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='defects',
                                verbose_name='所属项目')
    contract = models.ForeignKey('execution.CaseContract', on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name='defects', verbose_name='关联契约')
    evidence = models.ForeignKey('evidence.EvidenceBundle', on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name='defects', verbose_name='复现证据')
    title = models.CharField('缺陷标题', max_length=300)
    category = models.CharField('根因类别', max_length=40, default='unknown')
    severity = models.CharField('严重程度', max_length=10, choices=SEVERITY_CHOICES, default='P2')
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default='open')
    fingerprint = models.CharField('去重指纹', max_length=64, db_index=True)
    reason = models.TextField('失败原因', blank=True, default='')
    reproduction = models.JSONField('复现步骤', default=list, blank=True)
    occurrences = models.PositiveIntegerField('复现次数', default=1)
    auto_created = models.BooleanField('自动提单', default=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '缺陷'
        verbose_name_plural = '缺陷'
        unique_together = [('project', 'fingerprint')]
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.category} · {self.title[:80]}'


class ExplorationRun(models.Model):
    """按角色/业务目标执行的探索巡检记录。"""
    ROLE_CHOICES = [('qa', '测试工程师'), ('developer', '研发工程师'),
                    ('product', '产品经理'), ('guest', '访客视角')]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='exploration_runs',
                                verbose_name='所属项目')
    task_run = models.ForeignKey(TaskRun, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='exploration_runs', verbose_name='关联编排任务')
    role = models.CharField('探索角色', max_length=30, choices=ROLE_CHOICES, default='qa')
    goal = models.CharField('业务目标', max_length=300, blank=True, default='')
    actions = models.JSONField('探索动作', default=list, blank=True)
    contract = models.ForeignKey('execution.CaseContract', on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name='exploration_runs',
                                 verbose_name='编译生成的草案契约')
    verdict = models.CharField('判定', max_length=20, default='unknown')
    contracts = models.JSONField('参与巡检的契约', default=list, blank=True)
    replays = models.JSONField('回放结论', default=list, blank=True)
    defects = models.JSONField('自动提单编号', default=list, blank=True)
    skipped_flaky = models.JSONField('二次复现未确认的契约', default=list, blank=True)
    environment_issues = models.JSONField('环境异常契约', default=list, blank=True)
    reasons = models.JSONField('巡检结论', default=list, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '探索巡检'
        verbose_name_plural = '探索巡检'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_role_display()} · {self.goal[:60]} · {self.verdict}'
