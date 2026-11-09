import json
from datetime import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.http import HttpResponse
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from test_manager.model.models import (
    Environment,
    Project,
    TestCase as ApiTestCase,
    TestSuite,
    TestSuiteCase,
)
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog


class TestCaseOwnershipTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='case-owner', password='pass123')
        self.other = User.objects.create_user(username='case-other', password='pass123')
        self.admin = User.objects.create_superuser(username='case-admin', password='pass123')
        self.project = Project.objects.create(name='Ownership', created_by=self.owner)
        self.owner_case = ApiTestCase.objects.create(
            name='OwnedCase', project=self.project, request_method='GET',
            request_url='/owned', created_by=self.owner,
        )
        self.other_case = ApiTestCase.objects.create(
            name='OtherCase', project=self.project, request_method='GET',
            request_url='/other', created_by=self.other,
        )

    def test_non_owner_cannot_delete_case(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse('test_case_delete', args=[self.owner_case.pk]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(ApiTestCase.objects.filter(pk=self.owner_case.pk).exists())

    def test_non_owner_cannot_copy_case(self):
        self.client.force_login(self.other)
        before = ApiTestCase.objects.count()

        response = self.client.post(reverse('test_case_copy', args=[self.owner_case.pk]))

        self.assertEqual(response.status_code, 404)
        self.assertEqual(ApiTestCase.objects.count(), before)

    def test_non_owner_cannot_toggle_skip(self):
        self.client.force_login(self.other)
        response = self.client.post(
            reverse('test_case_skip_update', args=[self.owner_case.pk]),
            data=json.dumps({'skip': True}), content_type='application/json',
        )

        self.assertEqual(response.status_code, 404)
        self.owner_case.refresh_from_db()
        self.assertFalse(self.owner_case.skip_test)

    def test_export_is_scoped_to_owner(self):
        self.client.force_login(self.other)
        with patch('test_manager.views.views.export_test_case') as mock_export:
            mock_export.return_value = HttpResponse()
            response = self.client.get(reverse('test_case_export'))

        self.assertEqual(response.status_code, 200)
        exported = list(mock_export.call_args.args[0])
        self.assertEqual({case.pk for case in exported}, {self.other_case.pk})

    def test_superuser_can_delete_any_case(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('test_case_delete', args=[self.owner_case.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(ApiTestCase.objects.filter(pk=self.owner_case.pk).exists())


class ScheduledTaskOwnershipTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='task-owner', password='pass123')
        self.other = User.objects.create_user(username='task-other', password='pass123')
        self.task = ScheduledTask.objects.create(
            name='OwnedTask', suite_type='api', schedule_type='daily',
            scheduled_time=time(3, 0), status='active', is_enabled=True,
            created_by=self.owner,
        )
        self.log = TaskExecutionLog.objects.create(scheduled_task=self.task)

    def test_non_owner_cannot_run_task(self):
        self.client.force_login(self.other)
        response = self.client.post(
            reverse('scheduled_task_run_now', args=[self.task.pk]),
        )

        self.assertEqual(response.status_code, 404)

    def test_non_owner_cannot_view_execution_log(self):
        self.client.force_login(self.other)
        response = self.client.get(
            reverse('task_execution_log_detail', args=[self.log.pk]),
        )

        self.assertEqual(response.status_code, 404)


class SuiteCaseContractTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='suite-contract', password='pass123')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='Contract', created_by=self.user)
        self.suite = TestSuite.objects.create(name='Suite', project=self.project, created_by=self.user)
        self.other_suite = TestSuite.objects.create(
            name='OtherSuite', project=self.project, created_by=self.user,
        )
        self.case_one = ApiTestCase.objects.create(
            name='One', project=self.project, request_method='GET',
            request_url='/one', created_by=self.user,
        )
        self.case_two = ApiTestCase.objects.create(
            name='Two', project=self.project, request_method='GET',
            request_url='/two', created_by=self.user,
        )
        self.existing = TestSuiteCase.objects.create(
            test_suite=self.suite, test_case=self.case_one, order=1,
        )

    def _post_cases(self, cases):
        return self.client.post(
            f'/api/test-suites/{self.suite.pk}/update_test_cases/',
            data=json.dumps({'cases': cases}), content_type='application/json',
        )

    def test_explicit_fields_update_and_create(self):
        response = self._post_cases([
            {'suite_case_id': self.existing.id, 'order': 5},
            {'test_case_id': self.case_two.id, 'order': 6},
        ])

        self.assertEqual(response.status_code, 200)
        self.existing.refresh_from_db()
        self.assertEqual(self.existing.order, 5)
        self.assertTrue(
            TestSuiteCase.objects.filter(test_suite=self.suite, test_case=self.case_two).exists()
        )

    def test_foreign_suite_case_id_is_rejected(self):
        foreign = TestSuiteCase.objects.create(
            test_suite=self.other_suite, test_case=self.case_one, order=1,
        )

        response = self._post_cases([{'suite_case_id': foreign.id, 'order': 2}])

        self.assertEqual(response.status_code, 400)
        self.assertTrue(TestSuiteCase.objects.filter(pk=self.existing.id).exists())
        foreign.refresh_from_db()
        self.assertEqual(foreign.order, 1)


class PageMetricsTests(SimpleTestCase):
    def test_driver_keys_are_mapped(self):
        from test_manager.utils.metrics import apply_ui_page_metrics

        result = SimpleNamespace(
            page_load_time=None, first_contentful_paint=None, largest_contentful_paint=None,
        )

        apply_ui_page_metrics(result, {'pageLoadTime': 10.5, 'fcp': 1.2, 'lcp': 2.3})

        self.assertEqual(result.page_load_time, 10.5)
        self.assertEqual(result.first_contentful_paint, 1.2)
        self.assertEqual(result.largest_contentful_paint, 2.3)

    def test_legacy_keys_still_work(self):
        from test_manager.utils.metrics import apply_ui_page_metrics

        result = SimpleNamespace(
            page_load_time=None, first_contentful_paint=None, largest_contentful_paint=None,
        )

        apply_ui_page_metrics(result, {
            'page_load_time': 9.0,
            'first_contentful_paint': 0.9,
            'largest_contentful_paint': 1.9,
        })

        self.assertEqual(result.page_load_time, 9.0)
        self.assertEqual(result.first_contentful_paint, 0.9)
        self.assertEqual(result.largest_contentful_paint, 1.9)


class RequestLogRedactionTests(SimpleTestCase):
    def _call_executor(self, body_format):
        from test_manager.utils.httprunner_executor import _execute_with_requests

        test_case = SimpleNamespace(
            request_url='/login',
            request_method='POST',
            request_headers={},
            request_body='{"username": "u", "password": "s3cr3t-token"}',
            request_body_format=body_format,
            expected_status_code=200,
            validation_rules=[],
        )
        environment = SimpleNamespace(base_url='http://example.com')
        response = Mock(status_code=200, headers={}, text='')
        response.json.return_value = {}

        with patch(
            'test_manager.utils.httprunner_executor.requests.request',
            return_value=response,
        ):
            with self.assertLogs(
                'test_manager.utils.httprunner_executor', level='DEBUG',
            ) as captured:
                _execute_with_requests(test_case, environment)

        return '\n'.join(captured.output)

    def test_request_body_values_are_not_logged(self):
        for body_format in ('json', 'form-data', ''):
            with self.subTest(body_format=body_format):
                logs = self._call_executor(body_format)
                self.assertNotIn('s3cr3t-token', logs)
