"""测试用例详情页展示契约：请求头表格化、JSON 块可换行不溢出。"""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Project, TestCase as ApiTestCase


class TestCaseDetailDisplayTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='detail-viewer', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='详情项目', created_by=self.user)
        self.case = ApiTestCase.objects.create(
            name='详情展示用例',
            project=self.project,
            created_by=self.user,
            request_method='GET',
            request_url='/api/orders?page=1',
            request_headers={
                'Accept': 'application/json',
                'X-Trace-Id': 'trace-1234567890',
            },
            request_body={'page': 1, 'keyword': '手机'},
            validation_rules=[{'eq': ['status_code', 200]}],
        )

    def _detail(self):
        response = self.client.get(reverse('test_case_detail', kwargs={'pk': self.case.pk}))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_headers_render_as_key_value_table(self):
        html = self._detail()

        self.assertIn('X-Trace-Id', html)
        self.assertIn('trace-1234567890', html)
        self.assertIn('Accept', html)
        self.assertIn('application/json', html)
        self.assertIn('请求头', html)

    def test_headers_no_longer_render_python_repr_blob(self):
        html = self._detail()

        self.assertNotIn("{&#x27;Accept&#x27;:", html)
        self.assertNotIn("{'Accept':", html)

    def test_body_renders_pretty_json_in_pre_block(self):
        html = self._detail()

        self.assertIn('&quot;keyword&quot;: &quot;手机&quot;', html)
        self.assertIn('&quot;page&quot;: 1', html)

    def test_json_blocks_allow_wrapping(self):
        html = self._detail()

        self.assertIn('white-space: pre-wrap', html)

    def test_long_url_allows_wrapping(self):
        html = self._detail()

        self.assertIn('word-break: break-all', html)
        self.assertIn('/api/orders?page=1', html)
