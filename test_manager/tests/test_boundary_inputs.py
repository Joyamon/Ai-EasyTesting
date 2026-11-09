from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from test_manager.model.models import (
    Environment,
    Project,
    TestCase as ApiTestCase,
    TestSuite,
    TestSuiteCase,
)


class SuiteEnvironmentParsingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='suite-owner', password='pass123')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='SuiteProject', created_by=self.user)
        self.environment = Environment.objects.create(
            name='Test', project=self.project, base_url='http://example.com',
        )
        self.test_case = ApiTestCase.objects.create(
            name='Case', project=self.project, request_method='GET',
            request_url='/ping', created_by=self.user,
        )
        self.test_suite = TestSuite.objects.create(
            name='Suite', project=self.project, created_by=self.user,
        )
        TestSuiteCase.objects.create(
            test_suite=self.test_suite, test_case=self.test_case,
            environment=self.environment, order=1,
        )

    @patch('test_manager.views.views.execute_test_suite_async')
    def test_invalid_case_environment_key_is_ignored(self, mock_execute):
        response = self.client.post(
            f'/test-suites/{self.test_suite.id}/run/',
            {
                'environment': self.environment.id,
                'case_environment_abc': '1',
            },
        )

        self.assertEqual(response.status_code, 302)
        mock_execute.assert_called_once()

    @patch('test_manager.views.views.execute_test_suite_async')
    def test_invalid_case_environment_value_is_ignored(self, mock_execute):
        response = self.client.post(
            f'/test-suites/{self.test_suite.id}/run/',
            {
                'environment': self.environment.id,
                f'case_environment_{self.test_case.id}': 'not-a-number',
            },
        )

        self.assertEqual(response.status_code, 302)
        mock_execute.assert_called_once()
        self.assertEqual(mock_execute.call_args.kwargs['case_environments'], {})

    @patch('test_manager.api.views.execute_test_suite', return_value=[])
    def test_api_invalid_case_environment_is_ignored(self, mock_execute):
        response = self.client.post(
            f'/api/test-suites/{self.test_suite.id}/run/',
            {
                'environment_id': self.environment.id,
                'case_environment_abc': 1,
                f'case_environment_{self.test_case.id}': 'not-a-number',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(mock_execute.call_args.args[2], {})
