from unittest.mock import patch

from django.test import TestCase

from test_manager.api import views as api_views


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
