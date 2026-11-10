from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Project, TestCase as ApiTestCase


class TestCaseListRunCountTests(TestCase):
    """API 用例列表「执行次数」列必须显示 run_count 真实统计，而非 times 运行参数。"""

    def setUp(self):
        self.user = User.objects.create_user(username='list-viewer', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='列表项目', created_by=self.user)

    def make_case(self, **kwargs):
        defaults = dict(
            name='统计用例', project=self.project, request_method='POST',
            request_url='https://example.com/api', created_by=self.user,
        )
        defaults.update(kwargs)
        return ApiTestCase.objects.create(**defaults)

    def test_execution_count_column_shows_run_count_not_times_param(self):
        self.make_case(times=7, run_count=3)

        response = self.client.get(reverse('test_case_list'))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('bg-warning text-danger">3<', content)
        self.assertNotIn('bg-warning text-danger">7<', content)

    def test_execution_count_column_defaults_to_zero(self):
        self.make_case(times=5, run_count=0)

        response = self.client.get(reverse('test_case_list'))

        self.assertEqual(response.status_code, 200)
        self.assertIn('bg-warning text-danger">0<', response.content.decode())


class TestCaseDetailRunCountTests(TestCase):
    """API 用例详情页「执行次数」同样必须显示 run_count 真实统计。"""

    def setUp(self):
        self.user = User.objects.create_user(username='detail-viewer', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='详情项目', created_by=self.user)
        self.api_case = ApiTestCase.objects.create(
            name='详情用例', project=self.project, request_method='POST',
            request_url='https://example.com/api', created_by=self.user,
            times=7, run_count=3,
        )

    def test_detail_execution_count_shows_run_count_not_times_param(self):
        response = self.client.get(reverse('test_case_detail', kwargs={'pk': self.api_case.pk}))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('badge bg-info ">3<', content)
        self.assertNotIn('badge bg-info ">7<', content)
