from django.db import models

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
        ('High', '高'),
        ('Medium', '中'),
        ('Low', '低'),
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
    priority = models.CharField('优先级', max_length=10, choices=PRIORITY_CHOICES, default='Medium')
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
