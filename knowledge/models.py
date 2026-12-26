"""知识层模型：文档与向量分块。"""
from django.db import models

from orchestration.models import Project


class KnowledgeDocument(models.Model):
    SOURCE_CHOICES = [
        ('requirement', '需求文档'), ('spec', '接口/设计规范'),
        ('defect', '历史缺陷'), ('standard', '测试规范'), ('manual', '手工录入'),
    ]
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='documents',
                                verbose_name='所属项目')
    title = models.CharField('文档标题', max_length=300)
    source_type = models.CharField('类型', max_length=20, choices=SOURCE_CHOICES, default='manual')
    content = models.TextField('正文')
    metadata = models.JSONField('元数据', default=dict, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '知识文档'
        verbose_name_plural = '知识文档'
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class KnowledgeChunk(models.Model):
    document = models.ForeignKey(KnowledgeDocument, on_delete=models.CASCADE,
                                 related_name='chunks', verbose_name='所属文档')
    seq = models.PositiveIntegerField('序号', default=0)
    text = models.TextField('分块文本')
    embedding = models.JSONField('向量', default=list, blank=True)
    keywords = models.JSONField('关键词', default=list, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '知识分块'
        verbose_name_plural = '知识分块'
        ordering = ['document_id', 'seq']

    def __str__(self):
        return f'{self.document_id}#{self.seq}'
