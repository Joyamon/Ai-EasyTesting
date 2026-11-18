"""测试运行结果导出（JSON/CSV/HTML）契约。"""

import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Project
from test_manager.model.models import TestCase as ApiTestCase
from test_manager.model.models import TestResult, TestRun


class TestRunExportResultsTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='export-owner', password='pass12345')
        self.project = Project.objects.create(name='导出项目', created_by=self.user)
        self.run = TestRun.objects.create(
            name='导出运行', project=self.project, created_by=self.user,
            status='completed',
        )
        self.case = ApiTestCase.objects.create(
            name='登录接口用例', project=self.project, created_by=self.user,
            request_method='POST', request_url='https://api.example.com/login',
            request_headers={'Content-Type': 'application/json'},
            request_body={'username': 'admin'},
        )
        self.passed = TestResult.objects.create(
            test_run=self.run, test_case=self.case, status='passed',
            response_time=123.5, response_status_code=200,
            response_headers={'Server': 'nginx'},
            response_body={'token': 'abc123'},
            extracted_params={'token': 'abc123'},
        )
        self.failed = TestResult.objects.create(
            test_run=self.run, test_case=self.case, status='failed',
            response_time=200.0, response_status_code=500,
            response_body={'error': 'boom'},
            error_message='断言失败: status <script>alert(1)</script>',
        )
        self.error_result = TestResult.objects.create(
            test_run=self.run, test_case=self.case, status='error',
            error_message='连接超时',
        )
        self.client.login(username='export-owner', password='pass12345')

    def _export(self, **params):
        return self.client.get(
            reverse('test_run_export_results', kwargs={'pk': self.run.pk}),
            data=params,
        )

    def test_json_export_returns_all_results_with_run_info(self):
        response = self._export(format='json')

        self.assertEqual(response.status_code, 200)
        self.assertIn('application/json', response['Content-Type'])
        payload = json.loads(response.content.decode())
        self.assertEqual(payload['run']['id'], self.run.pk)
        self.assertEqual(payload['run']['name'], '导出运行')
        self.assertEqual(payload['run']['project'], '导出项目')
        self.assertEqual(payload['run']['status'], 'completed')
        self.assertEqual(len(payload['results']), 3)
        names = [row['用例名称'] for row in payload['results']]
        self.assertEqual(names, ['登录接口用例'] * 3)
        passed_row = payload['results'][0]
        self.assertEqual(passed_row['状态'], 'passed')
        self.assertEqual(passed_row['状态码'], 200)
        self.assertIn('响应体', passed_row)

    def test_json_export_omit_details_when_details_zero(self):
        response = self._export(format='json', details='0')

        payload = json.loads(response.content.decode())
        self.assertNotIn('响应体', payload['results'][0])
        self.assertNotIn('请求头', payload['results'][0])

    def test_status_filter_failed(self):
        response = self._export(format='json', status='failed')

        payload = json.loads(response.content.decode())
        self.assertEqual(len(payload['results']), 1)
        self.assertEqual(payload['results'][0]['状态'], 'failed')

    def test_status_filter_error(self):
        response = self._export(format='json', status='error')

        payload = json.loads(response.content.decode())
        self.assertEqual(len(payload['results']), 1)
        self.assertEqual(payload['results'][0]['状态'], 'error')

    def test_csv_export_has_bom_and_header(self):
        response = self._export(format='csv', details='0')

        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))
        text = response.content.decode('utf-8-sig')
        lines = text.strip().splitlines()
        self.assertIn('用例名称', lines[0])
        self.assertEqual(len(lines), 4)  # 表头 + 3 条结果
        self.assertIn('passed', lines[1])

    def test_html_export_escapes_error_message(self):
        response = self._export(format='html', status='failed')

        self.assertEqual(response.status_code, 200)
        self.assertIn('text/html', response['Content-Type'])
        html = response.content.decode()
        self.assertIn('<table', html)
        self.assertIn('登录接口用例', html)
        self.assertIn('断言失败: status &lt;script&gt;', html)
        self.assertNotIn('<script>alert', html)

    def test_unknown_format_returns_400(self):
        response = self._export(format='xml')

        self.assertEqual(response.status_code, 400)

    def test_export_requires_login(self):
        self.client.logout()

        response = self.client.get(
            reverse('test_run_export_results', kwargs={'pk': self.run.pk})
        )

        self.assertEqual(response.status_code, 302)

    def test_content_disposition_attachment(self):
        response = self._export(format='json')

        disposition = response['Content-Disposition']
        self.assertIn('attachment', disposition)
        self.assertIn(f'testrun_{self.run.pk}_', disposition)
        self.assertTrue(disposition.endswith('.json"'))
