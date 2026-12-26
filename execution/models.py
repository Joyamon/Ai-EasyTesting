"""用例契约（可版本化、可评审、可入 Git）。"""
from django.conf import settings
from django.db import models

from orchestration.models import Project, Requirement


class CaseContract(models.Model):
    STATUS_CHOICES = [
        ('draft', '待审阅'), ('reviewed', '已审阅'), ('active', '生效'), ('disabled', '停用'),
    ]
    SOURCE_CHOICES = [
        ('ai_generated', 'AI 生成'), ('rule_based', '规则生成'),
        ('manual', '人工编写'), ('recorded', '流量录制'), ('healed', '自愈修复'),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='contracts',
                                verbose_name='所属项目')
    requirement = models.ForeignKey(Requirement, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='contracts', verbose_name='关联需求')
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
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name='aiqa_contracts')
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '用例契约'
        verbose_name_plural = '用例契约'
        unique_together = [('project', 'contract_id')]
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.contract_id} · {self.title}'
