import calendar
from datetime import date, time, timedelta
from importlib import import_module

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from django_celery_beat.models import PeriodicTask

from test_manager.model.models import (
    Environment,
    Project,
    TestCase as ApiTestCase,
    TestResult,
    TestRun,
    TestSuite,
    TestSuiteRun,
)
from test_manager.model.schedule import ScheduledTask
from test_manager.scheduler import TaskScheduler


class ProjectDataFieldTests(TestCase):
    def test_data_is_a_queryable_json_field(self):
        user = get_user_model().objects.create_user(username='json-owner')
        Project.objects.create(
            name='WithData', created_by=user, data={'task_id': 'ext-42', 'source': 'jira'},
        )

        project = Project.objects.get(data__task_id='ext-42')
        self.assertEqual(project.data['source'], 'jira')

    def test_data_defaults_to_empty_dict(self):
        user = get_user_model().objects.create_user(username='json-default')
        project = Project.objects.create(name='NoData', created_by=user)
        self.assertEqual(project.data, {})


class BrowserTypeBackfillTests(TestCase):
    def test_legacy_chrome_rows_are_migrated_to_chromium(self):
        migration = import_module(
            'test_manager.migrations.0032_backfill_browser_type_chromium'
        )
        user = get_user_model().objects.create_user(username='legacy-browser')
        project = Project.objects.create(name='Legacy', created_by=user)
        test_case = ApiTestCase.objects.create(
            name='LegacyCase', project=project, request_method='GET',
            request_url='/legacy', created_by=user, browser_type='chrome',
        )

        migration.backfill_browser_type(django_apps, None)

        test_case.refresh_from_db()
        self.assertEqual(test_case.browser_type, 'chromium')


class TestResultEnvironmentTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='env-owner')
        self.project = Project.objects.create(name='EnvProject', created_by=self.user)
        self.test_case = ApiTestCase.objects.create(
            name='Case', project=self.project, request_method='GET',
            request_url='/ping', created_by=self.user,
        )
        self.test_run = TestRun.objects.create(
            name='Run', project=self.project, created_by=self.user,
        )

    def test_result_can_be_saved_without_environment(self):
        result = TestResult.objects.create(
            test_run=self.test_run, test_case=self.test_case,
            environment=None, status='passed',
        )
        result.refresh_from_db()
        self.assertIsNone(result.environment)

    def test_run_can_be_saved_without_environment(self):
        self.test_run.refresh_from_db()
        self.assertIsNone(self.test_run.environment)


class TestSuiteRunRelationTests(TestCase):
    def test_reverse_relation_lists_linked_runs(self):
        user = get_user_model().objects.create_user(username='suite-owner')
        project = Project.objects.create(name='SuiteProject', created_by=user)
        environment = Environment.objects.create(
            name='Local', project=project, base_url='http://example.test',
        )
        suite = TestSuite.objects.create(name='Smoke', project=project, created_by=user)
        suite_run = TestSuiteRun.objects.create(
            name='Smoke#1', project=project, test_suite=suite,
            environment=environment, created_by=user,
        )
        run = TestRun.objects.create(
            name='Run1', project=project, test_suite=suite,
            test_suite_run=suite_run, created_by=user,
        )

        self.assertEqual(list(suite_run.test_runs.all()), [run])


class SchedulerOnceTaskTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='scheduler')

    def _make_task(self, scheduled_date):
        return ScheduledTask.objects.create(
            name='Once', suite_type='api', schedule_type='once',
            scheduled_date=scheduled_date,
            scheduled_time=time(3, 0),
            status='active', is_enabled=True,
            created_by=self.user,
        )

    def test_once_task_uses_clocked_schedule(self):
        task = self._make_task(timezone.localdate() + timedelta(days=1))

        periodic = TaskScheduler.create_or_update_celery_task(task)

        self.assertIsNotNone(periodic)
        self.assertIsNotNone(periodic.clocked_id)
        self.assertTrue(periodic.one_off)
        self.assertFalse(PeriodicTask.objects.filter(name=periodic.name, crontab__isnull=False).exists())

    def test_past_once_task_creates_nothing(self):
        task = self._make_task(timezone.localdate() - timedelta(days=1))

        self.assertIsNone(TaskScheduler.create_or_update_celery_task(task))
        self.assertFalse(
            PeriodicTask.objects.filter(name__startswith=f'scheduled_task_{task.id}_').exists()
        )


class NextRunTimeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='next-run')

    def _task(self, **kwargs):
        defaults = {
            'name': 'Next', 'suite_type': 'api', 'status': 'active',
            'is_enabled': True, 'created_by': self.user,
        }
        defaults.update(kwargs)
        return ScheduledTask.objects.create(**defaults)

    def test_weekly_uses_one_based_weekday(self):
        for weekday in (1, 7):
            with self.subTest(weekday=weekday):
                task = self._task(schedule_type='weekly', weekday=weekday, scheduled_time=time(9, 30))
                next_run = task.calculate_next_run_time()

                self.assertIsNotNone(next_run)
                self.assertEqual(next_run.weekday(), weekday - 1)
                self.assertEqual(next_run.time(), time(9, 30))
                self.assertGreater(next_run, timezone.localtime())

    def test_monthly_falls_back_to_next_month_for_short_months(self):
        task = self._task(schedule_type='monthly', day_of_month=31, scheduled_time=time(8, 0))
        next_run = task.calculate_next_run_time()

        self.assertIsNotNone(next_run)
        self.assertEqual(next_run.day, 31)
        self.assertGreaterEqual(
            calendar.monthrange(next_run.year, next_run.month)[1], 31,
        )
        self.assertGreater(next_run, timezone.localtime())

    def test_expired_once_returns_none(self):
        task = self._task(
            schedule_type='once', scheduled_date=date(2000, 1, 1), scheduled_time=time(0, 0),
        )
        self.assertIsNone(task.calculate_next_run_time())
