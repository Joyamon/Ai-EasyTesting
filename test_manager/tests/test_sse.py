import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from test_manager.api import views as api_views
from test_manager.model.schedule import ScheduledTask
from test_manager.scheduler import TaskScheduler


class SseRegistryTests(TestCase):
    def setUp(self):
        api_views._sse_subscribers.clear()
        api_views._task_monitor_subscribers.clear()

    def tearDown(self):
        api_views._sse_subscribers.clear()
        api_views._task_monitor_subscribers.clear()

    def test_notification_push_does_not_reach_task_monitor_stream(self):
        notification_q = api_views._sse_register(1)
        task_q = api_views._task_monitor_register()

        api_views.sse_push_notification(1, 'notification', {'unread_count': 3})

        self.assertFalse(notification_q.empty())
        self.assertTrue(task_q.empty())

    def test_task_update_does_not_reach_notification_stream(self):
        notification_q = api_views._sse_register(1)
        task_q = api_views._task_monitor_register()

        api_views.push_scheduled_task_update('task_update', {'id': 1})

        self.assertFalse(task_q.empty())
        self.assertTrue(notification_q.empty())

    def test_task_monitor_generator_unregisters_on_close(self):
        q = api_views._task_monitor_register()
        generator = api_views._task_monitor_event_generator(None, q)
        with patch(
            'test_manager.scheduler.TaskScheduler.get_celery_beat_status',
            return_value={'status': 'ok', 'active_workers': []},
        ):
            next(generator)

        self.assertEqual(len(api_views._task_monitor_subscribers), 1)
        generator.close()
        self.assertEqual(api_views._task_monitor_subscribers, [])


class TaskMonitorSnapshotTests(TestCase):
    def setUp(self):
        api_views._task_monitor_subscribers.clear()
        self.user = get_user_model().objects.create_user(username='monitor-user', password='pass12345')
        ScheduledTask.objects.create(
            name='快照任务', suite_type='api', schedule_type='daily', created_by=self.user,
        )

    def tearDown(self):
        api_views._task_monitor_subscribers.clear()

    def _beat_status(self):
        return {'status': 'ok', 'active_workers': ['celery@host'], 'scheduled_tasks_count': 0}

    def test_snapshot_has_beat_status_object_and_tasks(self):
        with patch.object(TaskScheduler, 'get_celery_beat_status', return_value=self._beat_status()):
            snapshot = TaskScheduler.get_task_monitor_snapshot()

        self.assertEqual(snapshot['db_tasks_count'], 1)
        self.assertEqual(snapshot['beat_status']['status'], 'ok')
        self.assertEqual(snapshot['beat_status']['active_workers'], ['celery@host'])
        self.assertEqual(len(snapshot['tasks']), 1)
        self.assertEqual(snapshot['tasks'][0]['name'], '快照任务')

    def test_snapshot_task_fields_match_frontend_contract(self):
        with patch.object(TaskScheduler, 'get_celery_beat_status', return_value=self._beat_status()):
            snapshot = TaskScheduler.get_task_monitor_snapshot()

        expected = {
            'id', 'name', 'schedule_type', 'schedule_type_display',
            'next_run_time', 'last_run_time', 'success_rate', 'celery_synced',
        }
        self.assertEqual(set(snapshot['tasks'][0]) >= expected, True)

    def test_init_event_uses_full_snapshot(self):
        q = api_views._task_monitor_register()
        generator = api_views._task_monitor_event_generator(None, q)
        with patch.object(TaskScheduler, 'get_celery_beat_status', return_value=self._beat_status()):
            first = next(generator)

        line = first.splitlines()
        self.assertEqual(line[0], 'event: init')
        payload = json.loads(line[1][len('data: '):])
        self.assertEqual(payload['beat_status']['status'], 'ok')
        self.assertEqual(payload['db_tasks_count'], 1)
        self.assertEqual([task['name'] for task in payload['tasks']], ['快照任务'])

        generator.close()
