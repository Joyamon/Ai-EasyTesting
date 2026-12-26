"""业务编排层模型：项目、需求、测试计划、异步任务运行记录。"""
from django.conf import settings
from django.db import models
from django.utils import timezone


class Project(models.Model):
    name = models.CharField('项目名称', max_length=150)
    description = models.TextField('项目描述', blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='aiqa_projects',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '项目'
        verbose_name_plural = '项目'
        ordering = ['-updated_at']

    def __str__(self):
        return self.name


class Requirement(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='requirements',
                                verbose_name='所属项目')
    title = models.CharField('需求标题', max_length=300)
    content = models.TextField('需求内容', blank=True, default='')
    source = models.CharField('来源', max_length=40, default='manual')
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '需求'
        verbose_name_plural = '需求'
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.project.name} / {self.title}'


class TestPlan(models.Model):
    STATUS_CHOICES = [('draft', '草稿'), ('active', '生效'), ('archived', '归档')]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='plans',
                                verbose_name='所属项目')
    requirement = models.ForeignKey(Requirement, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='plans', verbose_name='关联需求')
    name = models.CharField('计划名称', max_length=200)
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default='draft')
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '测试计划'
        verbose_name_plural = '测试计划'
        ordering = ['-created_at']

    def __str__(self):
        return self.name


class TaskRun(models.Model):
    """Celery 异步编排任务记录，贯穿生成/回放/门禁/诊断各阶段。"""
    TASK_CHOICES = [
        ('generate', '用例生成'),
        ('replay', '契约回放'),
        ('gate', '门禁评估'),
        ('analyze', '失败诊断'),
        ('explore', '探索巡检'),
        ('verify', '变更验证'),
        ('evaluate', 'AI 应用评测'),
    ]
    STATUS_CHOICES = [
        ('pending', '排队中'), ('running', '执行中'),
        ('success', '成功'), ('failed', '失败'), ('unknown', '无法判定'),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='task_runs',
                                verbose_name='所属项目')
    plan = models.ForeignKey(TestPlan, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='task_runs', verbose_name='关联计划')
    task_type = models.CharField('任务类型', max_length=20, choices=TASK_CHOICES)
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default='pending')
    verdict = models.CharField('判定', max_length=20, blank=True, default='')
    input_json = models.JSONField('输入参数', default=dict, blank=True)
    output_json = models.JSONField('执行输出', default=dict, blank=True)
    celery_task_id = models.CharField('Celery 任务 ID', max_length=120, blank=True, default='')
    error_message = models.TextField('错误信息', blank=True, default='')
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='aiqa_task_runs',
    )
    started_at = models.DateTimeField('开始时间', null=True, blank=True)
    finished_at = models.DateTimeField('结束时间', null=True, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '编排任务'
        verbose_name_plural = '编排任务'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_task_type_display()} - {self.get_status_display()}'

    def mark_running(self, celery_task_id=''):
        self.status = 'running'
        self.started_at = timezone.now()
        if celery_task_id:
            self.celery_task_id = celery_task_id
        self.save(update_fields=['status', 'started_at', 'celery_task_id'])

    def mark_finished(self, verdict='', output=None, error=''):
        self.verdict = verdict
        self.output_json = output or {}
        self.error_message = error
        self.status = 'unknown' if verdict == 'unknown' else ('success' if not error else 'failed')
        self.finished_at = timezone.now()
        self.save(update_fields=['verdict', 'output_json', 'error_message', 'status', 'finished_at'])
