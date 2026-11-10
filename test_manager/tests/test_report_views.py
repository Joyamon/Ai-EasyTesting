import tempfile
from datetime import timedelta
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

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


class ReportViewTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='report-viewer', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='报告项目', created_by=self.user)
        self.other_project = Project.objects.create(name='其他项目', created_by=self.user)
        self.environment = Environment.objects.create(
            name='测试环境', project=self.project, base_url='https://example.com',
        )
        self.api_case = ApiTestCase.objects.create(
            name='登录接口', project=self.project, request_method='POST',
            request_url='https://example.com/login', created_by=self.user,
        )
        self.run = self.make_run()
        self.report = self.make_report(self.run, name='登录回归报告')
        self.make_result(self.run, status='passed')
        self.make_result(self.run, status='failed', status_code=500, response_time=30.0, error='断言失败')

    def make_run(self, name='运行A', project=None):
        return TestRun.objects.create(
            name=name, project=project or self.project, environment=self.environment,
            status='completed', created_by=self.user,
        )

    def make_result(self, run, status='passed', status_code=200, response_time=10.0,
                    error='', test_case=None):
        return TestResult.objects.create(
            test_run=run, test_case=test_case or self.api_case, status=status,
            response_status_code=status_code, response_time=response_time,
            error_message=error,
        )

    def make_report(self, run, name='报告', report_type='test_run', report_format='html',
                    project=None):
        return TestReport.objects.create(
            name=name, project=project or self.project, report_type=report_type,
            report_format=report_format, content='<html></html>',
            test_run=run if report_type == 'test_run' else None,
            created_by=self.user,
        )


class ReportListTests(ReportViewTestBase):
    def test_login_required(self):
        self.client.logout()

        response = self.client.get(reverse('test_report_list'))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)

    def test_filters_by_project_type_format_date_and_keyword(self):
        other_run = self.make_run(name='其他运行', project=self.other_project)
        TestReport.objects.create(
            name='其他报告', description='不应出现', project=self.other_project,
            report_type='test_run', report_format='json', content='{}',
            test_run=other_run, created_by=self.user,
        )
        old_report = self.make_report(self.run, name='旧报告', report_format='pdf')
        TestReport.objects.filter(pk=old_report.pk).update(
            created_at=timezone.now() - timedelta(days=30)
        )

        response = self.client.get(reverse('test_report_list'), {'project': self.project.pk})
        self.assertContains(response, '登录回归报告')
        self.assertNotContains(response, '其他报告')

        response = self.client.get(reverse('test_report_list'), {'report_format': 'json'})
        self.assertContains(response, '其他报告')
        self.assertNotContains(response, '登录回归报告')

        response = self.client.get(reverse('test_report_list'), {'report_type': 'test_suite_run'})
        self.assertEqual(response.context['summary']['total_reports'], 0)

        recent = (timezone.now() - timedelta(days=7)).date().isoformat()
        response = self.client.get(reverse('test_report_list'), {'date_from': recent})
        self.assertContains(response, '登录回归报告')
        self.assertNotContains(response, '旧报告')

        response = self.client.get(reverse('test_report_list'), {'q': '回归'})
        self.assertContains(response, '登录回归报告')
        self.assertNotContains(response, '其他报告')

        response = self.client.get(reverse('test_report_list'), {
            'project': self.project.pk,
            'report_type': 'test_run',
            'report_format': 'html',
            'q': '回归',
        })
        self.assertContains(response, '登录回归报告')
        self.assertNotContains(response, '其他报告')
        self.assertNotContains(response, '旧报告')

    def test_list_summary_metrics_follow_filters(self):
        passed_run = self.make_run(name='全通过运行')
        self.make_result(passed_run, status='passed')
        self.make_report(passed_run, name='全通过报告')

        response = self.client.get(reverse('test_report_list'))
        summary = response.context['summary']
        self.assertEqual(summary['total_reports'], 2)
        self.assertAlmostEqual(summary['average_pass_rate'], 0.75)
        self.assertEqual(summary['average_pass_rate_display'], '75.0%')
        self.assertEqual(summary['recent_failed_reports'], 1)
        self.assertEqual(summary['covered_projects'], 1)

        response = self.client.get(reverse('test_report_list'), {'project': self.other_project.pk})
        self.assertEqual(response.context['summary']['total_reports'], 0)
        self.assertEqual(response.context['summary']['average_pass_rate_display'], '—')

    def test_pass_rate_sort_puts_empty_last(self):
        passed_run = self.make_run(name='全通过运行')
        self.make_result(passed_run, status='passed')
        passed_report = self.make_report(passed_run, name='全通过报告')
        orphan = TestReport.objects.create(
            name='孤儿报告', project=self.project, report_type='test_run',
            report_format='html', content='<html></html>', created_by=self.user,
        )

        response = self.client.get(reverse('test_report_list'), {'sort': 'pass_rate'})
        ids = [report.pk for report in response.context['page_obj'].object_list]
        self.assertEqual(ids, [self.report.pk, passed_report.pk, orphan.pk])

        response = self.client.get(reverse('test_report_list'), {'sort': '-pass_rate'})
        ids = [report.pk for report in response.context['page_obj'].object_list]
        self.assertEqual(ids, [passed_report.pk, self.report.pk, orphan.pk])

    def test_pagination_preserves_filters(self):
        for index in range(11):
            self.make_report(self.run, name=f'批量报告{index}')

        response = self.client.get(reverse('test_report_list'), {
            'project': self.project.pk, 'sort': 'pass_rate', 'page': 2,
        })

        self.assertEqual(response.context['page_obj'].number, 2)
        body = response.content.decode()
        self.assertIn('sort=pass_rate', body)
        self.assertIn(f'project={self.project.pk}', body)

    def test_list_renders_summary_and_status_badges(self):
        response = self.client.get(reverse('test_report_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '平均通过率')
        self.assertContains(response, '有失败')
        self.assertContains(response, '50.0%')

    def test_skipped_only_report_shows_skipped_badge(self):
        skipped_run = self.make_run(name='仅跳过运行')
        self.make_result(skipped_run, status='skipped', status_code=None)
        self.make_report(skipped_run, name='仅跳过报告')

        response = self.client.get(reverse('test_report_list'), {'q': '仅跳过'})

        self.assertContains(response, '仅跳过')
        self.assertNotContains(response, '全部通过')


class ReportDetailTests(ReportViewTestBase):
    def test_login_required(self):
        self.client.logout()

        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)

    def test_detail_renders_kpis_and_tabs(self):
        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]))

        self.assertEqual(response.status_code, 200)
        summary = response.context['summary']
        self.assertEqual(summary['total'], 2)
        self.assertEqual(summary['passed'], 1)
        self.assertEqual(summary['failed'], 1)
        self.assertAlmostEqual(summary['pass_rate'], 0.5)
        self.assertEqual(summary['pass_rate_display'], '50.0%')
        self.assertTrue(summary['analysis_available'])
        self.assertContains(response, '概览')
        self.assertContains(response, '用例明细')
        self.assertContains(response, '原始内容')
        self.assertContains(response, '50.0%')
        self.assertContains(response, '失败用例')
        self.assertContains(response, '最慢用例')
        self.assertContains(response, '断言失败')

    def test_result_tab_filters_by_status_and_keyword(self):
        payment_case = ApiTestCase.objects.create(
            name='支付接口', project=self.project, request_method='GET',
            request_url='https://example.com/pay', created_by=self.user,
        )
        self.make_result(self.run, status='passed', test_case=payment_case)

        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]), {
            'tab': 'results', 'result_status': 'failed',
        })
        self.assertEqual(response.context['result_page'].paginator.count, 1)
        self.assertContains(response, '登录接口')
        self.assertNotContains(response, '支付接口')

        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]), {
            'tab': 'results', 'result_q': '支付',
        })
        self.assertEqual(response.context['result_page'].paginator.count, 1)
        self.assertContains(response, '支付接口')
        self.assertNotContains(response, '登录接口')

    def test_result_tab_paginates_twenty_per_page(self):
        for _ in range(25):
            self.make_result(self.run, status='passed')

        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]), {
            'tab': 'results', 'page': 2,
        })

        self.assertEqual(response.context['result_page'].paginator.count, 27)
        self.assertEqual(len(response.context['result_page'].object_list), 7)

    def test_detail_orphan_report_degrades(self):
        orphan = TestReport.objects.create(
            name='孤儿报告', project=self.project, report_type='test_run',
            report_format='html', content='<html>原始内容</html>', created_by=self.user,
        )

        response = self.client.get(reverse('test_report_detail', args=[orphan.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['summary']['analysis_available'])
        self.assertContains(response, '关联的测试运行已不存在')
        self.assertContains(response, '原始内容')

    def test_suite_report_aggregates_child_runs(self):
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
        self.make_result(child, status='error', status_code=500)
        report = TestReport.objects.create(
            name='套件报告', project=self.project, report_type='test_suite_run',
            report_format='html', content='<html></html>',
            test_suite_run=suite_run, created_by=self.user,
        )

        response = self.client.get(reverse('test_report_detail', args=[report.pk]), {
            'tab': 'results',
        })

        summary = response.context['summary']
        self.assertEqual(summary['total'], 2)
        self.assertEqual(summary['error'], 1)
        self.assertContains(response, '子运行')


class ReportDownloadTests(ReportViewTestBase):
    def test_login_required(self):
        self.client.logout()

        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'html'])
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)

    def test_download_html(self):
        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'html'])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/html; charset=utf-8')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(b''.join(response.streaming_content), b'<html></html>')

    def test_download_json(self):
        report = self.make_report(self.run, name='JSON 报告', report_format='json')
        report.content = '{"total": 2}'
        report.save(update_fields=['content'])

        response = self.client.get(
            reverse('test_report_download', args=[report.pk, 'json'])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json; charset=utf-8')
        self.assertEqual(b''.join(response.streaming_content), b'{"total": 2}')

    def test_download_xlsx(self):
        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'xlsx'])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        workbook = load_workbook(BytesIO(b''.join(response.streaming_content)))
        sheet = workbook.active
        self.assertEqual(sheet.cell(row=1, column=2).value, '用例名称')
        self.assertEqual(sheet.max_row, 3)
        self.assertEqual(sheet.cell(row=2, column=2).value, '登录接口')

    def test_download_pdf_requires_file(self):
        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'pdf'])
        )

        self.assertEqual(response.status_code, 404)

    def test_download_existing_pdf(self):
        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                self.report.report_format = 'pdf'
                self.report.pdf_file.save(
                    'report.pdf',
                    SimpleUploadedFile('report.pdf', b'%PDF-1.4 test', content_type='application/pdf'),
                    save=True,
                )

                response = self.client.get(
                    reverse('test_report_download', args=[self.report.pk, 'pdf'])
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response['Content-Type'], 'application/pdf')
                self.assertEqual(b''.join(response.streaming_content), b'%PDF-1.4 test')

    def test_unknown_format_returns_404(self):
        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'csv'])
        )

        self.assertEqual(response.status_code, 404)

    def test_download_mismatched_raw_format_returns_404(self):
        report = self.make_report(self.run, name='JSON 报告', report_format='json')

        response = self.client.get(
            reverse('test_report_download', args=[report.pk, 'html'])
        )

        self.assertEqual(response.status_code, 404)

    def test_download_xlsx_without_linked_run_returns_404(self):
        orphan = TestReport.objects.create(
            name='孤儿报告', project=self.project, report_type='test_run',
            report_format='html', content='<html></html>', created_by=self.user,
        )

        response = self.client.get(
            reverse('test_report_download', args=[orphan.pk, 'xlsx'])
        )

        self.assertEqual(response.status_code, 404)

    def test_download_pdf_format_mismatch_returns_404(self):
        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                self.report.pdf_file.save(
                    'report.pdf',
                    SimpleUploadedFile('report.pdf', b'%PDF-1.4 test', content_type='application/pdf'),
                    save=True,
                )

                response = self.client.get(
                    reverse('test_report_download', args=[self.report.pk, 'pdf'])
                )

                self.assertEqual(response.status_code, 404)

    def test_download_pdf_missing_backing_file_returns_404(self):
        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                self.report.report_format = 'pdf'
                self.report.pdf_file.save(
                    'report.pdf',
                    SimpleUploadedFile('report.pdf', b'%PDF-1.4 test', content_type='application/pdf'),
                    save=True,
                )
                self.report.pdf_file.storage.delete(self.report.pdf_file.name)

                response = self.client.get(
                    reverse('test_report_download', args=[self.report.pk, 'pdf'])
                )

                self.assertEqual(response.status_code, 404)

    def test_download_xlsx_neutralizes_formula_cells(self):
        self.api_case.name = '=1+1'
        self.api_case.request_url = '=HYPERLINK("http://evil.test","x")'
        self.api_case.save(update_fields=['name', 'request_url'])

        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'xlsx'])
        )

        workbook = load_workbook(BytesIO(b''.join(response.streaming_content)))
        sheet = workbook.active
        name_cell = sheet.cell(row=2, column=2)
        url_cell = sheet.cell(row=2, column=4)
        self.assertEqual(name_cell.value, '=1+1')
        self.assertEqual(name_cell.data_type, 's')
        self.assertEqual(url_cell.data_type, 's')

    def test_download_filename_strips_extension_and_control_chars(self):
        self.report.name = '登录\r\n报告.html'
        self.report.save(update_fields=['name'])

        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'html'])
        )

        self.assertEqual(response.status_code, 200)
        disposition = response['Content-Disposition']
        self.assertIn('attachment', disposition)
        self.assertNotIn('\r', disposition)
        self.assertNotIn('\n', disposition)


class GenerateReportFormTests(TestCase):
    def test_form_has_no_public_field(self):
        from test_manager.forms import GenerateReportForm

        form = GenerateReportForm()

        self.assertNotIn('is_public', form.fields)
