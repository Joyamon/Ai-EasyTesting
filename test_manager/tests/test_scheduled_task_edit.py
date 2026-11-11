from datetime import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.test import TestCase
from django.urls import reverse
from django_celery_beat.models import IntervalSchedule, PeriodicTask

from test_manager.model.models import Project, TestSuite
from test_manager.model.schedule import ScheduledTask
from test_manager.scheduler import TaskScheduler


class ScheduledTaskEditSyncTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='edit-user', password='pass12345')
        self.project = Project.objects.create(name='编辑项目', created_by=self.user)
        self.suite = TestSuite.objects.create(name='编辑套件', project=self.project, created_by=self.user)
        self.task = ScheduledTask.objects.create(
            name='每日任务', suite_type='api', test_suite=self.suite,
            schedule_type='daily', scheduled_time=time(8, 0), created_by=self.user,
        )
        self.interval = IntervalSchedule.objects.create(every=1, period=IntervalSchedule.DAYS)
        self.old_name = f'scheduled_task_{self.task.id}_old'
        self.task.celery_task_id = self.old_name
        self.task.save(update_fields=['celery_task_id'])
        PeriodicTask.objects.create(
            name=self.old_name,
            task='test_manager.tasks.execute_scheduled_test_suite',
            interval=self.interval,
            enabled=True,
        )
        self.client.force_login(self.user)

    def _post(self):
        data = {
            'name': '每日任务-改',
            'description': '',
            'suite_type': 'api',
            'test_suite': self.suite.pk,
            'ui_test_suite': '',
            'schedule_type': 'daily',
            'scheduled_time': '10:15',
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
            reverse('scheduled_task_edit', kwargs={'pk': self.task.pk}),
            data, follow=True, HTTP_HOST='127.0.0.1',
        )

    def _assert_old_replaced_by_single_new_task(self):
        self.task.refresh_from_db()
        self.assertFalse(PeriodicTask.objects.filter(name=self.old_name).exists())
        self.assertTrue(self.task.celery_task_id)
        self.assertNotEqual(self.task.celery_task_id, self.old_name)
        prefix = f'scheduled_task_{self.task.id}_'
        self.assertEqual(PeriodicTask.objects.filter(name__startswith=prefix).count(), 1)
        return PeriodicTask.objects.get(name=self.task.celery_task_id)

    def test_edit_replaces_beat_task_without_missing_old_warning(self):
        with mock.patch('test_manager.scheduler.logger') as sched_logger:
            response = self._post()

        periodic = self._assert_old_replaced_by_single_new_task()
        self.assertEqual(str(periodic.crontab.hour), '10')
        self.assertContains(response, '已同步到调度器')
        sched_logger.warning.assert_not_called()

    def test_edit_survives_transient_lock(self):
        real_create = TaskScheduler._create_or_update_celery_task
        calls = []

        def flaky(task):
            calls.append(task.pk)
            if len(calls) == 1:
                raise OperationalError('database is locked')
            return real_create(task)

        with mock.patch.object(TaskScheduler, '_create_or_update_celery_task', side_effect=flaky), \
                mock.patch('test_manager.scheduler.time.sleep'):
            response = self._post()

        self.assertEqual(len(calls), 2)
        self._assert_old_replaced_by_single_new_task()
        self.assertContains(response, '已同步到调度器')
