"""证据包与三态判定结果。"""
from django.db import models

from evidence.verdict import VERDICT_CHOICES, VERDICT_UNKNOWN
from orchestration.models import Project


class EvidenceBundle(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='evidence_bundles',
                                verbose_name='所属项目')
    contract = models.ForeignKey('execution.CaseContract', on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name='evidence_bundles',
                                 verbose_name='关联契约')
    task_run = models.ForeignKey('orchestration.TaskRun', on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name='evidence_bundles',
                                 verbose_name='关联编排任务')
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
        return f'{self.get_verdict_display()} · {self.completeness:.0%}'
