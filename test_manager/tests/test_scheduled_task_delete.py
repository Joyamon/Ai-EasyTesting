from unittest import mock

from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.test import TestCase
from django.urls import reverse
from django_celery_beat.models import IntervalSchedule, PeriodicTask

from test_manager.model.schedule import ScheduledTask


class ScheduledTaskDeleteTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='del-user', password='pass12345')
        self.client.force_login(self.user)
        self.task = ScheduledTask.objects.create(
            name='待删除任务', suite_type='api', schedule_type='daily',
            celery_task_id='scheduled_task_999_1', created_by=self.user,
        )
        self.interval = IntervalSchedule.objects.create(every=1, period=IntervalSchedule.DAYS)

    def _beat_task(self):
        return PeriodicTask.objects.create(
            name=self.task.celery_task_id,
            task='test_manager.tasks.run_scheduled_task',
            interval=self.interval,
            enabled=True,
        )

    def _post(self):
        url = reverse('scheduled_task_delete', kwargs={'pk': self.task.pk})
        return self.client.post(url, follow=True)

    def test_delete_removes_beat_task_and_local_task(self):
        self._beat_task()

        response = self._post()

        self.assertEqual(response.status_code, 200)
        self.assertFalse(ScheduledTask.objects.filter(pk=self.task.pk).exists())
        self.assertFalse(PeriodicTask.objects.filter(name='scheduled_task_999_1').exists())
        self.assertContains(response, '已完全删除')

    def test_missing_beat_task_still_deletes_local_and_says_so(self):
        response = self._post()

        self.assertFalse(ScheduledTask.objects.filter(pk=self.task.pk).exists())
        self.assertContains(response, '调度器中未找到')

    def test_lock_error_is_retried_then_succeeds(self):
        calls = []

        def flaky_delete(task):
            calls.append(task.pk)
            if len(calls) == 1:
                raise OperationalError('database is locked')
            ScheduledTask.objects.filter(pk=task.pk).delete()
            return 1

        with mock.patch('test_manager.views.scheduled_views._delete_beat_and_local',
                        side_effect=flaky_delete), \
                mock.patch('test_manager.views.scheduled_views.time.sleep'):
            response = self._post()

        self.assertEqual(len(calls), 2)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '已完全删除')

    def test_persistent_lock_keeps_local_task(self):
        from test_manager.views import scheduled_views

        fake_model = mock.Mock()
        fake_model.objects.filter.return_value.delete.side_effect = OperationalError('database is locked')

        with mock.patch('django_celery_beat.models.PeriodicTask', fake_model), \
                mock.patch('test_manager.views.scheduled_views.time.sleep'):
            response = self._post()

        self.assertEqual(fake_model.objects.filter.call_count, scheduled_views.DELETE_LOCK_RETRIES)
        self.assertTrue(ScheduledTask.objects.filter(pk=self.task.pk).exists())
        self.assertContains(response, '删除定时任务失败')

    def test_non_lock_error_is_not_retried(self):
        fake_model = mock.Mock()
        fake_model.objects.filter.return_value.delete.side_effect = ValueError('boom')

        with mock.patch('django_celery_beat.models.PeriodicTask', fake_model), \
                mock.patch('test_manager.views.scheduled_views.time.sleep') as sleep_mock:
            response = self._post()

        self.assertEqual(fake_model.objects.filter.call_count, 1)
        sleep_mock.assert_not_called()
        self.assertTrue(ScheduledTask.objects.filter(pk=self.task.pk).exists())
        self.assertContains(response, '删除定时任务失败')
