from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Project, TestCaseGroup


class CaseFormGroupPlaceholderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='case-form-user', password='pass12345')
        self.project = Project.objects.create(name='分组占位项目', created_by=self.user)
        self.client.force_login(self.user)

    def get_form(self):
        return self.client.get(reverse('test_case_create'), {'project': self.project.pk})

    def test_placeholder_is_no_group_when_no_groups(self):
        response = self.get_form()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<option value="">暂无分组</option>')

    def test_placeholder_is_please_select_when_groups_exist(self):
        TestCaseGroup.objects.create(name='登录分组', project=self.project, created_by=self.user)
        response = self.get_form()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<option value="">请选择</option>')
        self.assertNotContains(response, '暂无分组')
