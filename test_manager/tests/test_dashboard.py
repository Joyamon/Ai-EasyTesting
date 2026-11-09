from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from test_manager.model.models import Project, TestResult, TestRun
from test_manager.model.models import TestCase as ApiTestCase
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog
from test_manager.model.ui_models import UITestResult, UITestRun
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

    def make_ui_run(self, status='completed', created_at=None, start_time=None, name='UI运行'):
        run = UITestRun.objects.create(
            name=name, project=self.project, status=status, created_by=self.user,
        )
        updates = {}
        if created_at is not None:
            updates['created_at'] = created_at
        if start_time is not None:
            updates['start_time'] = start_time
        if updates:
            UITestRun.objects.filter(pk=run.pk).update(**updates)
            run.refresh_from_db()
        return run

    def make_ui_result(self, run, status='passed', created_at=None, error=''):
        result = UITestResult.objects.create(
            ui_test_run=run, test_case=self.test_case, status=status, error_message=error,
        )
        if created_at is not None:
            UITestResult.objects.filter(pk=result.pk).update(created_at=created_at)
            result.refresh_from_db()
        return result


class DashboardApiStatsTests(DashboardTestBase):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()

    def test_pass_rate_uses_result_statuses(self):
        run = self.make_run()
        for status in ['passed', 'passed', 'passed', 'failed', 'error']:
            self.make_result(run, status, created_at=self.now - timedelta(hours=1))

        stats = get_dashboard_stats(now=self.now)

        self.assertEqual(stats['api']['kpi']['pass_rate_7d']['value'], 60.0)
        self.assertEqual(stats['api']['kpi']['pass_rate_7d']['display'], '60.0%')

    def test_pass_rate_is_dash_without_results(self):
        stats = get_dashboard_stats(now=self.now)

        self.assertIsNone(stats['api']['kpi']['pass_rate_7d']['value'])
        self.assertEqual(stats['api']['kpi']['pass_rate_7d']['display'], '—')
        self.assertIsNone(stats['api']['kpi']['pass_rate_7d']['delta'])
        self.assertEqual(stats['api']['kpi']['pass_rate_7d']['delta_display'], '')

    def test_pass_rate_delta_compares_previous_window(self):
        run = self.make_run()
        for status in ['passed'] * 5 + ['failed'] * 5:
            self.make_result(run, status, created_at=self.now - timedelta(days=10))
        for status in ['passed', 'passed', 'passed', 'failed', 'error']:
            self.make_result(run, status, created_at=self.now - timedelta(days=2))

        stats = get_dashboard_stats(now=self.now)

        self.assertAlmostEqual(stats['api']['kpi']['pass_rate_7d']['delta'], 10.0)
        self.assertIn('+10.0', stats['api']['kpi']['pass_rate_7d']['delta_display'])

    def test_today_runs_only_counts_local_today(self):
        self.make_run(status='completed', created_at=self.now - timedelta(hours=1))
        self.make_run(status='failed', created_at=self.now - timedelta(days=1))

        today = get_dashboard_stats(now=self.now)['api']['kpi']['today_runs']

        self.assertEqual(today['total'], 1)
        self.assertEqual(today['completed'], 1)
        self.assertEqual(today['failed'], 0)

    def test_stuck_runs_use_thirty_minute_threshold(self):
        self.make_run(status='running', start_time=self.now - timedelta(minutes=31))
        self.make_run(status='running', start_time=self.now - timedelta(minutes=5))

        running = get_dashboard_stats(now=self.now)['api']['kpi']['running']

        self.assertEqual(running['total'], 2)
        self.assertEqual(running['stuck'], 1)

    def test_run_status_distribution_covers_last_week(self):
        self.make_run(status='completed', created_at=self.now - timedelta(days=1))
        self.make_run(status='failed', created_at=self.now - timedelta(days=2))
        self.make_run(status='running', created_at=self.now - timedelta(days=3))
        self.make_run(status='pending', created_at=self.now - timedelta(days=10))

        distribution = get_dashboard_stats(now=self.now)['api']['run_status_7d']

        self.assertEqual(distribution['completed'], 1)
        self.assertEqual(distribution['failed'], 1)
        self.assertEqual(distribution['running'], 1)
        self.assertEqual(distribution['pending'], 0)
        self.assertEqual(distribution['total'], 3)

    def test_pass_rate_series_has_thirty_days_ending_today(self):
        run = self.make_run()
        self.make_result(run, 'passed', created_at=self.now - timedelta(hours=1))

        series = get_dashboard_stats(now=self.now)['api']['pass_rate_30d']

        self.assertEqual(len(series), 30)
        self.assertEqual(series[-1]['date'], timezone.localdate(self.now).isoformat())
        self.assertEqual(series[-1]['passed'], 1)
        self.assertEqual(series[0]['date'], (timezone.localdate(self.now) - timedelta(days=29)).isoformat())


class DashboardUiStatsTests(DashboardTestBase):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()

    def test_ui_pass_rate_uses_ui_result_statuses(self):
        run = self.make_ui_run()
        for status in ['passed', 'passed', 'passed', 'failed', 'error']:
            self.make_ui_result(run, status, created_at=self.now - timedelta(hours=1))

        stats = get_dashboard_stats(now=self.now)

        self.assertEqual(stats['ui']['kpi']['pass_rate_7d']['value'], 60.0)
        self.assertEqual(stats['ui']['kpi']['pass_rate_7d']['display'], '60.0%')

    def test_ui_pass_rate_is_dash_without_results(self):
        stats = get_dashboard_stats(now=self.now)

        self.assertIsNone(stats['ui']['kpi']['pass_rate_7d']['value'])
        self.assertEqual(stats['ui']['kpi']['pass_rate_7d']['display'], '—')

    def test_ui_today_runs_only_counts_local_today(self):
        self.make_ui_run(status='completed', created_at=self.now - timedelta(hours=1))
        self.make_ui_run(status='failed', created_at=self.now - timedelta(days=1))

        today = get_dashboard_stats(now=self.now)['ui']['kpi']['today_runs']

        self.assertEqual(today['total'], 1)
        self.assertEqual(today['completed'], 1)
        self.assertEqual(today['failed'], 0)

    def test_ui_stuck_runs_use_thirty_minute_threshold(self):
        self.make_ui_run(status='running', start_time=self.now - timedelta(minutes=31))
        self.make_ui_run(status='running', start_time=self.now - timedelta(minutes=5))

        running = get_dashboard_stats(now=self.now)['ui']['kpi']['running']

        self.assertEqual(running['total'], 2)
        self.assertEqual(running['stuck'], 1)

    def test_ui_run_status_distribution_covers_last_week(self):
        self.make_ui_run(status='completed', created_at=self.now - timedelta(days=1))
        self.make_ui_run(status='failed', created_at=self.now - timedelta(days=2))
        self.make_ui_run(status='running', created_at=self.now - timedelta(days=3))
        self.make_ui_run(status='pending', created_at=self.now - timedelta(days=10))

        distribution = get_dashboard_stats(now=self.now)['ui']['run_status_7d']

        self.assertEqual(distribution['completed'], 1)
        self.assertEqual(distribution['failed'], 1)
        self.assertEqual(distribution['running'], 1)
        self.assertEqual(distribution['pending'], 0)
        self.assertEqual(distribution['total'], 3)

    def test_ui_pass_rate_series_has_thirty_days_ending_today(self):
        run = self.make_ui_run()
        self.make_ui_result(run, 'passed', created_at=self.now - timedelta(hours=1))

        series = get_dashboard_stats(now=self.now)['ui']['pass_rate_30d']

        self.assertEqual(len(series), 30)
        self.assertEqual(series[-1]['date'], timezone.localdate(self.now).isoformat())
        self.assertEqual(series[-1]['passed'], 1)


class DashboardRecentFailureTests(DashboardTestBase):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()

    def test_failures_merge_both_sources_newest_first_and_cap(self):
        api_run = self.make_run(name='接口运行')
        ui_run = self.make_ui_run(name='UI运行')
        for offset, label in [(0, 'A0'), (2, 'A2'), (4, 'A4')]:
            self.make_result(
                api_run, 'failed', error=label,
                created_at=self.now - timedelta(minutes=offset),
            )
        for offset, label in [(1, 'U1'), (3, 'U3'), (5, 'U5')]:
            self.make_ui_result(
                ui_run, 'failed', error=label,
                created_at=self.now - timedelta(minutes=offset),
            )

        failures = get_dashboard_stats(now=self.now)['recent_failures']

        self.assertEqual(len(failures), 5)
        self.assertEqual([item['error_message'] for item in failures], ['A0', 'U1', 'A2', 'U3', 'A4'])
        self.assertEqual([item['source'] for item in failures], ['api', 'ui', 'api', 'ui', 'api'])

    def test_failure_items_carry_source_and_run_identity(self):
        api_run = self.make_run(name='接口运行')
        ui_run = self.make_ui_run(name='UI运行')
        self.make_result(api_run, 'error', error='接口错误', created_at=self.now - timedelta(minutes=2))
        self.make_ui_result(ui_run, 'failed', error='UI错误', created_at=self.now - timedelta(minutes=1))

        failures = get_dashboard_stats(now=self.now)['recent_failures']

        self.assertEqual(failures[0]['source'], 'ui')
        self.assertEqual(failures[0]['test_case'], '登录接口')
        self.assertEqual(failures[0]['run_name'], 'UI运行')
        self.assertEqual(failures[0]['run_id'], ui_run.id)
        self.assertEqual(failures[1]['source'], 'api')
        self.assertEqual(failures[1]['run_name'], '接口运行')
        self.assertEqual(failures[1]['run_id'], api_run.id)


class DashboardScheduleTests(DashboardTestBase):
    def test_schedule_summary(self):
        enabled_task = ScheduledTask.objects.create(
            name='任务A', is_enabled=True, created_by=self.user,
        )
        ScheduledTask.objects.create(name='任务B', is_enabled=False, created_by=self.user)
        TaskExecutionLog.objects.create(scheduled_task=enabled_task, status='failed')

        stats = get_dashboard_stats(now=timezone.now())

        self.assertEqual(stats['schedule_summary']['total'], 2)
        self.assertEqual(stats['schedule_summary']['enabled'], 1)
        self.assertEqual(stats['schedule_summary']['recent_logs'][0]['status'], 'failed')


class DashboardPageTests(DashboardTestBase):
    def setUp(self):
        super().setUp()
        self.client.login(username='dash-user', password='pass12345')

    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_renders_grouped_kpi_for_both_sources(self):
        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertGreaterEqual(html.count('今日运行'), 2)
        self.assertContains(response, 'data-source="api"')
        self.assertContains(response, 'data-source="ui"')

    def test_renders_charts_with_source_toggle(self):
        response = self.client.get(reverse('dashboard'))

        for element_id in ['growthTrendsChart', 'passRateChart', 'runStatusChart']:
            self.assertContains(response, element_id)
        self.assertContains(response, 'data-chart-source="api"')
        self.assertContains(response, 'data-chart-source="ui"')

    def test_renders_rail_cards(self):
        response = self.client.get(reverse('dashboard'))

        for card in ['运行状态分布', '定时任务', '快捷操作', '最近失败用例']:
            self.assertContains(response, card)
        # UI 自动化只作为 KPI 分组标题出现，右栏汇总卡已移除
        self.assertEqual(response.content.decode().count('UI 自动化'), 1)

    def test_growth_trend_data_includes_ui_runs(self):
        response = self.client.get(reverse('dashboard'))

        for element_id in ['daily-data-json', 'monthly-data-json', 'yearly-data-json']:
            self.assertContains(response, element_id)
        self.assertContains(response, 'data-period="week"')
        self.assertContains(response, 'ui_test_runs')

    def test_chart_payloads_are_split_per_source(self):
        response = self.client.get(reverse('dashboard'))

        for element_id in ['api-pass-rate-data', 'ui-pass-rate-data',
                           'api-run-status-data', 'ui-run-status-data']:
            self.assertContains(response, element_id)

    def test_failure_table_shows_source_column(self):
        response = self.client.get(reverse('dashboard'))

        self.assertContains(response, '来源')

    def test_legacy_blocks_are_removed(self):
        response = self.client.get(reverse('dashboard'))

        self.assertNotContains(response, '诊断数据')
        self.assertNotContains(response, '活动时间线')
        self.assertNotContains(response, 'refreshTimeline')
