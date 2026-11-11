from datetime import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.test import TestCase
from django.urls import reverse
from django_celery_beat.models import PeriodicTask

from test_manager import scheduler
from test_manager.model.models import Project, TestSuite
from test_manager.model.schedule import ScheduledTask
from test_manager.scheduler import TaskScheduler


class ScheduledTaskSchedulerCreateTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='sched-user', password='pass12345')
        self.project = Project.objects.create(name='调度项目', created_by=self.user)
        self.suite = TestSuite.objects.create(name='接口套件', project=self.project, created_by=self.user)
        self.task = ScheduledTask.objects.create(
            name='每日任务', suite_type='api', test_suite=self.suite,
            schedule_type='daily', scheduled_time=time(9, 0), created_by=self.user,
        )

    def test_creates_beat_task_and_writes_back_id(self):
        periodic = TaskScheduler.create_or_update_celery_task(self.task)

        self.assertIsNotNone(periodic)
        self.task.refresh_from_db()
        self.assertTrue(self.task.celery_task_id)
        self.assertEqual(periodic.name, self.task.celery_task_id)
        self.assertEqual(PeriodicTask.objects.filter(name=self.task.celery_task_id).count(), 1)
        self.assertEqual(str(periodic.crontab.hour), '9')
        self.assertEqual(str(periodic.crontab.minute), '0')

    def test_lock_error_is_retried_then_succeeds(self):
        real_create = TaskScheduler._create_or_update_celery_task
        calls = []

        def flaky(task):
            calls.append(task.pk)
            if len(calls) == 1:
                raise OperationalError('database is locked')
            return real_create(task)

        with mock.patch.object(TaskScheduler, '_create_or_update_celery_task', side_effect=flaky), \
                mock.patch.object(scheduler.time, 'sleep') as sleep_mock:
            periodic = TaskScheduler.create_or_update_celery_task(self.task)

        self.assertEqual(len(calls), 2)
        self.assertEqual(sleep_mock.call_count, 1)
        self.assertIsNotNone(periodic)
        prefix = f'scheduled_task_{self.task.id}_'
        self.assertEqual(PeriodicTask.objects.filter(name__startswith=prefix).count(), 1)

    def test_persistent_lock_raises_instead_of_returning_none(self):
        with mock.patch.object(TaskScheduler, '_create_or_update_celery_task',
                               side_effect=OperationalError('database is locked')), \
                mock.patch.object(scheduler.time, 'sleep') as sleep_mock:
            with self.assertRaises(OperationalError):
                TaskScheduler.create_or_update_celery_task(self.task)

        self.assertEqual(sleep_mock.call_count, scheduler.CREATE_LOCK_RETRIES - 1)
        self.task.refresh_from_db()
        self.assertEqual(self.task.celery_task_id, '')

    def test_non_lock_error_is_not_retried_and_returns_none(self):
        fake_model = mock.Mock()
        fake_model.objects.filter.side_effect = ValueError('boom')

        with mock.patch.object(scheduler, 'PeriodicTask', fake_model), \
                mock.patch.object(scheduler.time, 'sleep') as sleep_mock:
            result = TaskScheduler.create_or_update_celery_task(self.task)

        self.assertIsNone(result)
        self.assertEqual(fake_model.objects.filter.call_count, 1)
        sleep_mock.assert_not_called()


class ScheduledTaskCreateViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='create-user', password='pass12345')
        self.project = Project.objects.create(name='视图项目', created_by=self.user)
        self.suite = TestSuite.objects.create(name='视图套件', project=self.project, created_by=self.user)
        self.client.force_login(self.user)

    def _post(self):
        data = {
            'name': '视图每日任务',
            'description': '',
            'suite_type': 'api',
            'test_suite': self.suite.pk,
            'ui_test_suite': '',
            'schedule_type': 'daily',
            'scheduled_time': '09:30',
            'scheduled_date': '',
            'weekday': '',
            'day_of_month': '',
            'cron_expression': '',
            'notification_emails': '',
            'notify_on_success': '',
            'notify_on_failure': 'on',
            'max_retries': 3,
            'retry_delay': 300,
        }
        return self.client.post(
            reverse('scheduled_task_create'), data, follow=True, HTTP_HOST='127.0.0.1'
        )

    def test_create_view_syncs_beat_task(self):
        response = self._post()

        self.assertEqual(response.status_code, 200)
        task = ScheduledTask.objects.get(name='视图每日任务')
        self.assertTrue(task.celery_task_id)
        self.assertTrue(PeriodicTask.objects.filter(name=task.celery_task_id).exists())
        self.assertContains(response, '已同步到调度器')

    def test_create_view_survives_transient_lock(self):
        real_create = TaskScheduler._create_or_update_celery_task
        calls = []

        def flaky(task):
            calls.append(task.pk)
            if len(calls) == 1:
                raise OperationalError('database is locked')
            return real_create(task)

        with mock.patch.object(TaskScheduler, '_create_or_update_celery_task', side_effect=flaky), \
                mock.patch.object(scheduler.time, 'sleep'):
            response = self._post()

        task = ScheduledTask.objects.get(name='视图每日任务')
        self.assertTrue(task.celery_task_id)
        self.assertTrue(PeriodicTask.objects.filter(name=task.celery_task_id).exists())
        self.assertContains(response, '已同步到调度器')

    def test_create_view_reports_lock_exhaustion_without_silent_success(self):
        with mock.patch.object(TaskScheduler, '_create_or_update_celery_task',
                               side_effect=OperationalError('database is locked')), \
                mock.patch.object(scheduler.time, 'sleep'):
            response = self._post()

        task = ScheduledTask.objects.get(name='视图每日任务')
        self.assertEqual(task.celery_task_id, '')
        self.assertContains(response, '数据库繁忙')
        self.assertNotContains(response, '已同步到调度器')
