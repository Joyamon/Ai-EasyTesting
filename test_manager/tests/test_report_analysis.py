from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from test_manager.model.models import (
    Environment,
    Project,
    TestCase as ApiTestCase,
    TestReport,
    TestResult,
    TestRun,
    TestSuite,
    TestSuiteRun,
)
from test_manager.utils.report_analysis import (
    annotate_report_metrics,
    report_list_summary,
    report_results_queryset,
    report_summary,
)


class ReportAnalysisTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='report-user', password='pass12345')
        self.project = Project.objects.create(name='报告项目', created_by=self.user)
        self.environment = Environment.objects.create(
            name='测试环境', project=self.project, base_url='https://example.com',
        )
        self.test_case = ApiTestCase.objects.create(
            name='登录接口', project=self.project, request_method='POST',
            request_url='https://example.com/login', created_by=self.user,
        )

    def make_run(self, name='运行A'):
        return TestRun.objects.create(
            name=name, project=self.project, environment=self.environment,
            status='completed', created_by=self.user,
        )

    def make_result(self, run, status='passed', status_code=200, response_time=10.0, error=''):
        return TestResult.objects.create(
            test_run=run, test_case=self.test_case, status=status,
            response_status_code=status_code, response_time=response_time,
            error_message=error,
        )

    def make_report(self, run=None, name='报告A', report_format='html'):
        return TestReport.objects.create(
            name=name, project=self.project, report_type='test_run',
            report_format=report_format, content='<html></html>',
            test_run=run, created_by=self.user,
        )


class ReportSummaryTests(ReportAnalysisTestBase):
    def test_counts_and_pass_rate_include_skipped_in_total(self):
        run = self.make_run()
        for status in ['passed', 'passed', 'failed', 'error', 'skipped']:
            self.make_result(run, status=status)
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))

        self.assertTrue(summary['analysis_available'])
        self.assertEqual(summary['total'], 5)
        self.assertEqual(summary['passed'], 2)
        self.assertEqual(summary['failed'], 1)
        self.assertEqual(summary['error'], 1)
        self.assertEqual(summary['skipped'], 1)
        self.assertAlmostEqual(summary['pass_rate'], 0.4)
        self.assertEqual(summary['pass_rate_display'], '40.0%')

    def test_empty_results_return_none_pass_rate(self):
        run = self.make_run()
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))

        self.assertEqual(summary['total'], 0)
        self.assertIsNone(summary['pass_rate'])
        self.assertEqual(summary['pass_rate_display'], '—')

    def test_status_codes_keep_top_eight_then_no_response(self):
        run = self.make_run()
        for code in [200, 200, 201, 202, 203, 204, 301, 400, 404, 500]:
            self.make_result(run, status_code=code)
        self.make_result(run, status_code=None)
        self.make_result(run, status_code=None)
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))
        labels = [item['label'] for item in summary['status_codes']]

        self.assertEqual(len(labels), 9)
        self.assertEqual(labels[0], '200')
        self.assertNotIn('500', labels)
        self.assertEqual(labels[-1], '无响应')
        self.assertEqual(summary['status_codes'][-1]['count'], 2)

    def test_slowest_excludes_null_and_orders_desc(self):
        run = self.make_run()
        self.make_result(run, response_time=5.0)
        self.make_result(run, response_time=100.0)
        self.make_result(run, response_time=50.0)
        self.make_result(run, response_time=None)
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))
        times = [result.response_time for result in summary['slowest']]

        self.assertEqual(times, [100.0, 50.0, 5.0])

    def test_failures_include_failed_and_error_only_limited_to_ten(self):
        run = self.make_run()
        for index in range(12):
            self.make_result(run, status='failed', response_time=float(index + 1))
        self.make_result(run, status='error', response_time=99.0)
        self.make_result(run, status='passed', response_time=200.0)
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))

        self.assertEqual(len(summary['failures']), 10)
        self.assertEqual(summary['failures'][0].response_time, 99.0)
        self.assertTrue(all(item.status in ('failed', 'error') for item in summary['failures']))

    def test_suite_report_aggregates_child_runs(self):
        suite = TestSuite.objects.create(name='回归套件', project=self.project, created_by=self.user)
        suite_run = TestSuiteRun.objects.create(
            name='套件运行', project=self.project, test_suite=suite,
            environment=self.environment, status='completed', created_by=self.user,
        )
        run_one = TestRun.objects.create(
            name='子运行1', project=self.project, environment=self.environment,
            test_suite_run=suite_run, status='completed', created_by=self.user,
        )
        run_two = TestRun.objects.create(
            name='子运行2', project=self.project, environment=self.environment,
            test_suite_run=suite_run, status='completed', created_by=self.user,
        )
        self.make_result(run_one, status='passed')
        self.make_result(run_two, status='failed')
        self.make_result(run_two, status='error')
        report = TestReport.objects.create(
            name='套件报告', project=self.project, report_type='test_suite_run',
            report_format='html', content='<html></html>',
            test_suite_run=suite_run, created_by=self.user,
        )

        summary = report_summary(report, report_results_queryset(report))

        self.assertEqual(summary['total'], 3)
        self.assertEqual(summary['passed'], 1)
        self.assertEqual(summary['failed'], 1)
        self.assertEqual(summary['error'], 1)

    def test_orphan_report_degrades(self):
        report = self.make_report(run=None)

        results = report_results_queryset(report)
        summary = report_summary(report, results)

        self.assertFalse(summary['analysis_available'])
        self.assertEqual(results.count(), 0)
        self.assertEqual(summary['total'], 0)
        self.assertEqual(summary['failures'], [])
        self.assertEqual(summary['slowest'], [])


class ReportListMetricsTests(ReportAnalysisTestBase):
    def test_annotation_and_summary_match_per_report_values(self):
        run_one = self.make_run('运行1')
        self.make_result(run_one, status='passed')
        self.make_result(run_one, status='failed')
        run_two = self.make_run('运行2')
        self.make_result(run_two, status='passed')
        self.make_result(run_two, status='passed')
        report_one = self.make_report(run_one, name='报告1')
        report_two = self.make_report(run_two, name='报告2')

        reports = annotate_report_metrics(TestReport.objects.all())
        by_id = {report.pk: report for report in reports}
        summary = report_list_summary(reports)

        self.assertEqual(by_id[report_one.pk].total_results, 2)
        self.assertEqual(by_id[report_one.pk].passed_results, 1)
        self.assertEqual(by_id[report_one.pk].failed_results, 1)
        self.assertAlmostEqual(by_id[report_one.pk].pass_rate, 0.5)
        self.assertAlmostEqual(by_id[report_two.pk].pass_rate, 1.0)
        self.assertEqual(summary['total_reports'], 2)
        self.assertAlmostEqual(summary['average_pass_rate'], 0.75)
        self.assertEqual(summary['average_pass_rate_display'], '75.0%')
        self.assertEqual(summary['covered_projects'], 1)
        self.assertEqual(summary['recent_failed_reports'], 1)

    def test_annotation_handles_suite_reports(self):
        suite = TestSuite.objects.create(name='回归套件', project=self.project, created_by=self.user)
        suite_run = TestSuiteRun.objects.create(
            name='套件运行', project=self.project, test_suite=suite,
            environment=self.environment, status='completed', created_by=self.user,
        )
        child = TestRun.objects.create(
            name='子运行', project=self.project, environment=self.environment,
            test_suite_run=suite_run, status='completed', created_by=self.user,
        )
        self.make_result(child, status='passed')
        self.make_result(child, status='error')
        report = TestReport.objects.create(
            name='套件报告', project=self.project, report_type='test_suite_run',
            report_format='html', content='<html></html>',
            test_suite_run=suite_run, created_by=self.user,
        )

        annotated = annotate_report_metrics(TestReport.objects.filter(pk=report.pk)).get()

        self.assertEqual(annotated.total_results, 2)
        self.assertEqual(annotated.passed_results, 1)
        self.assertEqual(annotated.failed_results, 1)
        self.assertAlmostEqual(annotated.pass_rate, 0.5)

    def test_summary_average_ignores_reports_without_results(self):
        run = self.make_run()
        self.make_result(run, status='passed')
        self.make_report(run, name='有结果')
        self.make_report(None, name='无结果')

        summary = report_list_summary(annotate_report_metrics(TestReport.objects.all()))

        self.assertEqual(summary['total_reports'], 2)
        self.assertAlmostEqual(summary['average_pass_rate'], 1.0)
