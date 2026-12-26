"""Agent 执行记录。"""
from django.conf import settings
from django.db import models
from django.utils import timezone


class AgentRun(models.Model):
    AGENT_CHOICES = [
        ('generator', 'Generator 用例生成'), ('planner', 'Planner 计划编排'),
        ('runner', 'Runner 执行调度'), ('analyzer', 'Analyzer 失败诊断'),
        ('healer', 'Healer 自愈修复'), ('optimizer', 'Optimizer 质量优化'),
    ]
    VERDICT_CHOICES = [('pass', '通过'), ('fail', '失败'), ('unknown', '无法判定')]

    agent_type = models.CharField('Agent 类型', max_length=20, choices=AGENT_CHOICES)
    project = models.ForeignKey('orchestration.Project', on_delete=models.CASCADE,
                                null=True, blank=True, related_name='agent_runs', verbose_name='所属项目')
    trigger_source = models.CharField('触发来源', max_length=40, default='api')
    input_summary = models.TextField('输入摘要', blank=True, default='')
    output_json = models.JSONField('结构化输出', default=dict, blank=True)
    status = models.CharField('状态', max_length=20, default='running')
    verdict = models.CharField('判定', max_length=20, choices=VERDICT_CHOICES, default='unknown')
    model_value = models.CharField('模型标识', max_length=150, blank=True, default='')
    error_message = models.TextField('错误信息', blank=True, default='')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name='aiqa_agent_runs')
    started_at = models.DateTimeField('开始时间', default=timezone.now)
    finished_at = models.DateTimeField('结束时间', null=True, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = 'Agent 执行记录'
        verbose_name_plural = 'Agent 执行记录'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_agent_type_display()} · {self.get_verdict_display()}'
