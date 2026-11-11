import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from test_manager.model.schedule import ScheduledTask
from test_manager.scheduler import TaskScheduler
from test_manager.utils.broker import BrokerUnavailable, call_all_with_deadline, call_with_deadline
from test_manager.views import debug_views


class CallWithDeadlineTests(SimpleTestCase):
    def test_returns_value_when_fast(self):
        self.assertEqual(call_with_deadline(lambda: 'ok', 1), 'ok')

    def test_propagates_fast_exception(self):
        def boom():
            raise ValueError('boom')

        with self.assertRaises(ValueError):
            call_with_deadline(boom, 1)

    def test_hanging_call_raises_within_deadline(self):
        begin = time.monotonic()

        with self.assertRaises(BrokerUnavailable):
            call_with_deadline(lambda: time.sleep(3), 0.1)

        self.assertLess(time.monotonic() - begin, 1.5)


class CallAllWithDeadlineTests(SimpleTestCase):
    def test_runs_calls_concurrently(self):
        def slow(value):
            def call():
                time.sleep(0.3)
                return value
            return call

        begin = time.monotonic()
        results = call_all_with_deadline([slow('a'), slow('b')], 2)

        self.assertEqual(results, ['a', 'b'])
        self.assertLess(time.monotonic() - begin, 0.55)

    def test_keeps_result_order_for_fast_calls(self):
        self.assertEqual(call_all_with_deadline([lambda: 1, lambda: 2], 1), [1, 2])

    def test_propagates_call_error(self):
        def boom():
            raise ValueError('boom')

        with self.assertRaises(ValueError):
            call_all_with_deadline([lambda: 1, boom], 1)

    def test_hanging_call_raises_within_deadline(self):
        begin = time.monotonic()

        with self.assertRaises(BrokerUnavailable):
            call_all_with_deadline([lambda: 1, lambda: time.sleep(3)], 0.1)

        self.assertLess(time.monotonic() - begin, 1.5)


class QueueSnapshotConcurrencyTests(TestCase):
    def test_snapshot_commands_run_concurrently(self):
        class SlowInspector:
            def __getattr__(self, name):
                def call():
                    time.sleep(0.2)
                    return {}
                return call

        with mock.patch('test_manager.utils.broker.bounded_inspect',
                        side_effect=lambda *args, **kwargs: SlowInspector()):
            begin = time.monotonic()
            snapshot = debug_views._collect_queue_snapshot()
            elapsed = time.monotonic() - begin

        self.assertLess(elapsed, 0.8)  # 六条命令串行需要 1.2s
        self.assertEqual(snapshot['total_workers'], 0)
        self.assertEqual([q['name'] for q in snapshot['queues']], ['celery'])


class QueueSnapshotParsingTests(TestCase):
    def test_worker_queues_are_listed_instead_of_worker_names(self):
        class Inspector:
            def active(self):
                return {'celery@host': []}

            def reserved(self):
                return {}

            def scheduled(self):
                return {}

            def active_queues(self):
                return {'celery@host': [{'name': 'celery'}, {'name': 'custom'}]}

            def registered(self):
                return {}

            def stats(self):
                return {}

        with mock.patch('test_manager.utils.broker.bounded_inspect',
                        side_effect=lambda *args, **kwargs: Inspector()):
            snapshot = debug_views._collect_queue_snapshot()

        self.assertEqual([q['name'] for q in snapshot['queues']], ['celery', 'custom'])
        self.assertNotIn('celery@host', [q['name'] for q in snapshot['queues']])


class QueueMonitorApiDegradationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='queue-user', password='pass12345')
        self.client.force_login(self.user)

    def _get(self):
        return self.client.get(reverse('queue_monitor_api'), HTTP_HOST='127.0.0.1')

    def test_hanging_snapshot_degrades_quickly(self):
        with mock.patch.object(debug_views, '_collect_queue_snapshot',
                               side_effect=lambda: time.sleep(3)), \
                mock.patch.object(debug_views, 'QUEUE_INSPECT_DEADLINE', 0.1):
            begin = time.monotonic()
            response = self._get()
            elapsed = time.monotonic() - begin

        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(data['success'])
        self.assertEqual(data['total_workers'], 0)
        self.assertEqual([queues['name'] for queues in data['queues']], ['celery'])
        self.assertIn('broker_error', data)
        self.assertLess(elapsed, 1.5)

    def test_idle_broker_response_has_no_error(self):
        snapshot = {
            'workers': [], 'queues': [], 'registered_tasks': [],
            'total_workers': 0, 'total_tasks': 0, 'total_queues': 0, 'stats': {},
        }
        with mock.patch.object(debug_views, '_collect_queue_snapshot', return_value=snapshot):
            data = self._get().json()

        self.assertTrue(data['success'])
        self.assertNotIn('broker_error', data)


class QueueInspectApiDegradationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='inspect-user', password='pass12345')
        self.client.force_login(self.user)

    def test_hanging_inspect_degrades_quickly(self):
        with mock.patch.object(debug_views, '_inspect_tasks',
                               side_effect=lambda *args: time.sleep(2)), \
                mock.patch.object(debug_views, 'QUEUE_INSPECT_DEADLINE', 0.1):
            begin = time.monotonic()
            response = self.client.post(
                reverse('queue_inspect_api'), {'type': 'active'}, HTTP_HOST='127.0.0.1'
            )
            elapsed = time.monotonic() - begin

        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(data['success'])
        self.assertEqual(data['data'], {})
        self.assertIn('broker_error', data)
        self.assertLess(elapsed, 1.5)


class BeatStatusDeadlineTests(TestCase):
    def test_hanging_query_returns_error_status(self):
        with mock.patch.object(TaskScheduler, '_query_beat_status',
                               side_effect=lambda: time.sleep(2)), \
                mock.patch('test_manager.scheduler.BEAT_STATUS_DEADLINE', 0.1):
            begin = time.monotonic()
            status = TaskScheduler.get_celery_beat_status()
            elapsed = time.monotonic() - begin

        self.assertEqual(status['status'], 'error')
        self.assertIn('Celery Beat状态检查失败', status['message'])
        self.assertLess(elapsed, 1.5)


class TaskMonitorApiDegradationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='staff-user', password='pass12345', is_staff=True
        )
        self.client.force_login(self.user)
        ScheduledTask.objects.create(
            name='监控任务', suite_type='api', schedule_type='daily', created_by=self.user,
        )

    def test_db_tasks_returned_when_broker_hangs(self):
        with mock.patch.object(TaskScheduler, '_query_beat_status',
                               side_effect=lambda: time.sleep(2)), \
                mock.patch('test_manager.scheduler.BEAT_STATUS_DEADLINE', 0.1):
            response = self.client.get(reverse('task_monitor_api'), HTTP_HOST='127.0.0.1')

        data = response.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['db_tasks_count'], 1)
        self.assertEqual(data['tasks'][0]['name'], '监控任务')
        self.assertEqual(data['beat_status']['status'], 'error')
