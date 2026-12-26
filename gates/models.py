"""质量门禁配置与评估记录。"""
from django.db import models

from evidence.verdict import VERDICT_CHOICES, VERDICT_UNKNOWN
from orchestration.models import Project


class QualityGate(models.Model):
    GATE_CHOICES = [('pr', 'PR 门禁'), ('release', '发布门禁')]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='quality_gates',
                                verbose_name='所属项目')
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
    gate = models.ForeignKey(QualityGate, on_delete=models.CASCADE, related_name='evaluations',
                             verbose_name='质量门禁')
    task_run = models.ForeignKey('orchestration.TaskRun', on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name='gate_evaluations',
                                 verbose_name='关联编排任务')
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
        return f'{self.gate.name} · {self.get_verdict_display()}'
