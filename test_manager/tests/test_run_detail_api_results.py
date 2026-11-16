from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Project, TestCase as ApiTestCase, TestResult, TestRun
from test_manager.model.ui_models import UITestResult


class TestRunDetailApiResultsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='run-detail-user', password='pass12345')
        self.project = Project.objects.create(name='运行详情项目', created_by=self.user)
        self.ui_case = ApiTestCase.objects.create(
            name='UI登录用例', project=self.project, test_type='ui', created_by=self.user,
        )
        # test_run_detail 受 @login_required 保护，必须先认证才能访问视图
        self.client.force_login(self.user)

    def make_run(self, name='运行'):
        return TestRun.objects.create(
            name=name, project=self.project, status='completed', created_by=self.user,
        )

    def make_api_result(self, run, status='passed', name='API用例'):
        api_case = ApiTestCase.objects.create(
            name=name, project=self.project, request_method='GET',
            request_url='https://example.com/api', created_by=self.user,
        )
        return TestResult.objects.create(test_run=run, test_case=api_case, status=status)

    def make_ui_result(self, run, status='passed'):
        return UITestResult.objects.create(
            test_run=run, test_case=self.ui_case, status=status,
            execution_source='web_single', steps_executed=3, steps_passed=3,
        )

    def get_detail(self, run, params=None):
        return self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), params or {},
        )

    def test_ui_tab_link_is_removed(self):
        run = self.make_run()
        self.make_api_result(run)
        self.make_ui_result(run)

        response = self.get_detail(run)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'UI 结果')

    def test_ui_table_not_rendered_even_when_ui_results_exist(self):
        run = self.make_run()
        ui_result = self.make_ui_result(run, status='failed')

        response = self.get_detail(run)

        self.assertNotContains(response, 'UI 用例执行结果')
        self.assertNotContains(response, 'ui_status=')
        self.assertNotContains(
            response,
            reverse('ui_test_run_detail', kwargs={'run_id': ui_result.pk}),
        )

    def test_tab_ui_param_is_ignored(self):
        run = self.make_run()
        self.make_api_result(run)
        self.make_ui_result(run)

        response = self.get_detail(run, {'tab': 'ui', 'ui_status': 'passed'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'API 结果 (1)')
        self.assertContains(response, 'API用例')

    def test_ui_context_keys_removed(self):
        run = self.make_run()

        response = self.get_detail(run)

        for key in ('ui_stats', 'ui_results', 'ui_status', 'active_tab'):
            self.assertNotIn(key, response.context)

    def test_api_results_render(self):
        run = self.make_run()
        self.make_api_result(run, status='passed')

        response = self.get_detail(run)

        self.assertContains(response, 'API 结果 (1)')
        self.assertContains(response, 'API用例')

    def test_api_results_still_paginate(self):
        run = self.make_run()
        for index in range(11):
            self.make_api_result(run, name=f'API用例-{index}')

        response = self.get_detail(run, {'per_page': '10'})

        self.assertContains(response, 'pagination-wrapper')
        self.assertContains(response, '共 <strong>11</strong> 条记录')
