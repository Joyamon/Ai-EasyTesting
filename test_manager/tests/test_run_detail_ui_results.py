from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Project, TestCase as ApiTestCase, TestResult, TestRun
from test_manager.model.ui_models import UITestResult


class TestRunDetailUIResultsTests(TestCase):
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

    def make_api_result(self, run, status='passed'):
        api_case = ApiTestCase.objects.create(
            name='API用例', project=self.project, request_method='GET',
            request_url='https://example.com/api', created_by=self.user,
        )
        return TestResult.objects.create(test_run=run, test_case=api_case, status=status)

    def make_ui_result(self, run, status='passed'):
        return UITestResult.objects.create(
            test_run=run, test_case=self.ui_case, status=status,
            execution_source='web_single', steps_executed=3, steps_passed=3,
        )

    def test_ui_stats_and_results_in_context(self):
        run = self.make_run()
        ui_result = self.make_ui_result(run, status='failed')
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['ui_stats']['ui_total'], 1)
        self.assertEqual(response.context['ui_stats']['ui_failed'], 1)
        self.assertIn(ui_result, response.context['ui_results'])

    def test_ui_status_filter(self):
        run = self.make_run()
        self.make_ui_result(run, status='passed')
        failed = self.make_ui_result(run, status='failed')
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'ui_status': 'failed'},
        )
        self.assertEqual(response.context['ui_stats']['ui_total'], 2)
        self.assertEqual(len(response.context['ui_results']), 1)
        self.assertIn(failed, response.context['ui_results'])

    def test_default_tab_is_api_when_api_results_exist(self):
        run = self.make_run()
        self.make_api_result(run)
        self.make_ui_result(run)
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertEqual(response.context['active_tab'], 'api')

    def test_default_tab_is_ui_when_only_ui_results(self):
        run = self.make_run()
        self.make_ui_result(run)
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertEqual(response.context['active_tab'], 'ui')

    def test_default_tab_is_api_when_no_results(self):
        run = self.make_run()
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertEqual(response.context['active_tab'], 'api')

    def test_explicit_tab_param(self):
        run = self.make_run()
        self.make_api_result(run)
        self.make_ui_result(run)
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'ui'},
        )
        self.assertEqual(response.context['active_tab'], 'ui')

    def test_invalid_tab_param_falls_back_to_default(self):
        run = self.make_run()
        self.make_api_result(run)
        self.make_ui_result(run)
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'bogus'},
        )
        self.assertEqual(response.context['active_tab'], 'api')

    def test_ui_tab_renders_result_row(self):
        run = self.make_run()
        ui_result = self.make_ui_result(run, status='failed')
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'ui'},
        )
        self.assertContains(response, 'UI 结果 (1)')
        self.assertContains(response, 'UI登录用例')
        self.assertContains(response, '3/3')
        self.assertContains(
            response,
            reverse('ui_test_run_detail', kwargs={'run_id': ui_result.pk}),
        )

    def test_ui_tab_empty_state(self):
        run = self.make_run()
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'ui'},
        )
        self.assertContains(response, '该运行没有 UI 用例执行结果')

    def test_ui_tab_status_filter_buttons(self):
        run = self.make_run()
        self.make_ui_result(run, status='failed')
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'ui'},
        )
        self.assertContains(response, 'ui_status=failed')

    def test_tab_links_reset_page_and_keep_params(self):
        run = self.make_run()
        self.make_ui_result(run)
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}),
            {'tab': 'ui', 'ui_status': 'passed', 'per_page': '20'},
        )
        self.assertContains(response, '?tab=api&amp;page=1')
        self.assertContains(response, 'ui_status=passed')

    def test_api_tab_renders_existing_results(self):
        run = self.make_run()
        self.make_api_result(run, status='passed')
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertContains(response, 'API 结果 (1)')
        self.assertContains(response, 'API用例')
