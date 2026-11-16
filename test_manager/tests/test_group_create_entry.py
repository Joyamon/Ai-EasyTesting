from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Project


class GroupCreateEntryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='group-entry', password='pass12345')
        self.client.force_login(self.user)

    def test_case_group_entry_shown_when_projects_exist(self):
        project = Project.objects.create(name='OMS项目', created_by=self.user)

        response = self.client.get(reverse('test_case_group_list'))

        self.assertContains(response, '新建分组')
        self.assertContains(
            response,
            f"{reverse('test_case_group_create')}?project={project.id}",
        )

    def test_case_group_entry_hidden_without_projects(self):
        response = self.client.get(reverse('test_case_group_list'))

        self.assertNotContains(response, '新建分组')

    def test_suite_group_entry_shown_when_projects_exist(self):
        project = Project.objects.create(name='OMS项目', created_by=self.user)

        response = self.client.get(reverse('test_suite_group_list'))

        self.assertContains(response, '新建分组')
        self.assertContains(
            response,
            f"{reverse('test_suite_group_create')}?project={project.id}",
        )

    def test_suite_group_entry_hidden_without_projects(self):
        response = self.client.get(reverse('test_suite_group_list'))

        self.assertNotContains(response, '新建分组')
