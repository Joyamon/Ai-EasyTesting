from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from test_manager.model.models import Project, TestResult, TestRun
from test_manager.model.models import TestCase as ApiTestCase
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog
from test_manager.model.ui_models import UITestRun
from test_manager.utils.dashboard_stats import get_dashboard_stats


class DashboardTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='dash-user', password='pass12345')
        self.project = Project.objects.create(name='仪表盘项目', created_by=self.user)
        self.test_case = ApiTestCase.objects.create(
            name='登录接口', project=self.project, request_method='GET',
            request_url='https://example.com/login', created_by=self.user,
        )

    def make_run(self, status='completed', created_at=None, start_time=None, name='运行'):
        run = TestRun.objects.create(
            name=name, project=self.project, status=status, created_by=self.user,
        )
        updates = {}
        if created_at is not None:
            updates['created_at'] = created_at
        if start_time is not None:
            updates['start_time'] = start_time
        if updates:
            TestRun.objects.filter(pk=run.pk).update(**updates)
            run.refresh_from_db()
        return run

    def make_result(self, run, status='passed', created_at=None, error=''):
        result = TestResult.objects.create(
            test_run=run, test_case=self.test_case, status=status, error_message=error,
        )
        if created_at is not None:
            TestResult.objects.filter(pk=result.pk).update(created_at=created_at)
            result.refresh_from_db()
        return result


class DashboardStatsTests(DashboardTestBase):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()

    def test_pass_rate_uses_result_statuses(self):
        run = self.make_run()
        for status in ['passed', 'passed', 'passed', 'failed', 'error']:
            self.make_result(run, status, created_at=self.now - timedelta(hours=1))

        stats = get_dashboard_stats(now=self.now)

        self.assertEqual(stats['kpi']['pass_rate_7d']['value'], 60.0)
        self.assertEqual(stats['kpi']['pass_rate_7d']['display'], '60.0%')

    def test_pass_rate_is_dash_without_results(self):
        stats = get_dashboard_stats(now=self.now)

        self.assertIsNone(stats['kpi']['pass_rate_7d']['value'])
        self.assertEqual(stats['kpi']['pass_rate_7d']['display'], '—')
        self.assertIsNone(stats['kpi']['pass_rate_7d']['delta'])
        self.assertEqual(stats['kpi']['pass_rate_7d']['delta_display'], '')

    def test_pass_rate_delta_compares_previous_window(self):
        run = self.make_run()
        for status in ['passed'] * 5 + ['failed'] * 5:
            self.make_result(run, status, created_at=self.now - timedelta(days=10))
        for status in ['passed', 'passed', 'passed', 'failed', 'error']:
            self.make_result(run, status, created_at=self.now - timedelta(days=2))

        stats = get_dashboard_stats(now=self.now)

        self.assertAlmostEqual(stats['kpi']['pass_rate_7d']['delta'], 10.0)
        self.assertIn('+10.0', stats['kpi']['pass_rate_7d']['delta_display'])

    def test_today_runs_only_counts_local_today(self):
        self.make_run(status='completed', created_at=self.now - timedelta(hours=1))
        self.make_run(status='failed', created_at=self.now - timedelta(days=1))

        today = get_dashboard_stats(now=self.now)['kpi']['today_runs']

        self.assertEqual(today['total'], 1)
        self.assertEqual(today['completed'], 1)
        self.assertEqual(today['failed'], 0)

    def test_stuck_runs_use_thirty_minute_threshold(self):
        self.make_run(status='running', start_time=self.now - timedelta(minutes=31))
        self.make_run(status='running', start_time=self.now - timedelta(minutes=5))

        running = get_dashboard_stats(now=self.now)['kpi']['running']

        self.assertEqual(running['total'], 2)
        self.assertEqual(running['stuck'], 1)

    def test_recent_failures_are_limited_and_ordered(self):
        run = self.make_run(name='运行A')
        for index in range(6):
            self.make_result(
                run, 'failed', error=f'错误{index}',
                created_at=self.now - timedelta(minutes=index),
            )
        self.make_result(run, 'passed', created_at=self.now - timedelta(minutes=10))

        failures = get_dashboard_stats(now=self.now)['recent_failures']

        self.assertEqual(len(failures), 5)
        self.assertTrue(all(item['status'] in {'failed', 'error'} for item in failures))
        self.assertEqual(failures[0]['error_message'], '错误0')

    def test_run_status_distribution_covers_last_week(self):
        self.make_run(status='completed', created_at=self.now - timedelta(days=1))
        self.make_run(status='failed', created_at=self.now - timedelta(days=2))
        self.make_run(status='running', created_at=self.now - timedelta(days=3))
        self.make_run(status='pending', created_at=self.now - timedelta(days=10))

        distribution = get_dashboard_stats(now=self.now)['run_status_7d']

        self.assertEqual(distribution['completed'], 1)
        self.assertEqual(distribution['failed'], 1)
        self.assertEqual(distribution['running'], 1)
        self.assertEqual(distribution['pending'], 0)
        self.assertEqual(distribution['total'], 3)

    def test_pass_rate_series_has_thirty_days_ending_today(self):
        run = self.make_run()
        self.make_result(run, 'passed', created_at=self.now - timedelta(hours=1))

        series = get_dashboard_stats(now=self.now)['pass_rate_30d']

        self.assertEqual(len(series), 30)
        self.assertEqual(series[-1]['date'], timezone.localdate(self.now).isoformat())
        self.assertEqual(series[-1]['passed'], 1)
        self.assertEqual(series[0]['date'], (timezone.localdate(self.now) - timedelta(days=29)).isoformat())

    def test_schedule_and_ui_summary(self):
        enabled_task = ScheduledTask.objects.create(
            name='任务A', is_enabled=True, created_by=self.user,
        )
        ScheduledTask.objects.create(name='任务B', is_enabled=False, created_by=self.user)
        TaskExecutionLog.objects.create(scheduled_task=enabled_task, status='failed')
        UITestRun.objects.create(
            name='UI运行', project=self.project, status='completed', created_by=self.user,
        )

        stats = get_dashboard_stats(now=self.now)

        self.assertEqual(stats['schedule_summary']['total'], 2)
        self.assertEqual(stats['schedule_summary']['enabled'], 1)
        self.assertEqual(stats['schedule_summary']['recent_logs'][0]['status'], 'failed')
        self.assertEqual(stats['ui_summary']['total'], 1)
        self.assertEqual(stats['ui_summary']['latest_status'], 'completed')


class DashboardPageTests(DashboardTestBase):
    def setUp(self):
        super().setUp()
        self.client.login(username='dash-user', password='pass12345')

    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_renders_kpi_charts_and_rail(self):
        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.status_code, 200)
        for text in ['今日运行', '近 7 天通过率', '近 7 天失败', '运行中']:
            self.assertContains(response, text)
        for element_id in ['growthTrendsChart', 'passRateChart', 'runStatusChart']:
            self.assertContains(response, element_id)
        for card in ['运行状态分布', '定时任务', 'UI 自动化', '快捷操作', '最近失败用例']:
            self.assertContains(response, card)

    def test_growth_trend_data_is_still_available(self):
        response = self.client.get(reverse('dashboard'))

        for element_id in ['daily-data-json', 'monthly-data-json', 'yearly-data-json']:
            self.assertContains(response, element_id)
        self.assertContains(response, 'data-period="week"')

    def test_legacy_blocks_are_removed(self):
        response = self.client.get(reverse('dashboard'))

        self.assertNotContains(response, '诊断数据')
        self.assertNotContains(response, '活动时间线')
        self.assertNotContains(response, 'refreshTimeline')
