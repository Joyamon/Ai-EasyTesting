import datetime
import io
import json
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F, Prefetch, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render

from test_manager.forms import GenerateReportForm
from test_manager.model.models import (
    Project,
    TestReport,
    TestResult,
    TestRun,
    TestSuiteRun,
)
from test_manager.utils.report_analysis import (
    annotate_report_metrics,
    report_list_summary,
    report_results_queryset,
    report_summary,
)
from test_manager.utils.report_builder import (
    build_run_report_html,
    build_run_report_json,
    build_suite_report_html,
    build_suite_report_json,
    report_result_stats,
)
from test_manager.utils.report_pdf import start_report_pdf_generation
from test_manager.views.common import paginate_queryset


REPORT_SORT_OPTIONS = [
    ('-created_at', '生成时间（新→旧）'),
    ('created_at', '生成时间（旧→新）'),
    ('name', '名称（A→Z）'),
    ('-pass_rate', '通过率（高→低）'),
    ('pass_rate', '通过率（低→高）'),
]


def _parse_date(value):
    try:
        return datetime.datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


@login_required
def test_report_list(request):
    """测试报告列表页面"""
    project_id = request.GET.get('project', '')
    report_type = request.GET.get('report_type', '')
    report_format = request.GET.get('report_format', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    search_query = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', '-created_at')

    reports = TestReport.objects.select_related(
        'project', 'test_run', 'test_suite_run', 'created_by'
    )

    if project_id.isdigit():
        reports = reports.filter(project_id=project_id)
    if report_type in dict(TestReport.REPORT_TYPE_CHOICES):
        reports = reports.filter(report_type=report_type)
    if report_format in dict(TestReport.REPORT_FORMAT_CHOICES):
        reports = reports.filter(report_format=report_format)

    parsed_from = _parse_date(date_from)
    if parsed_from:
        reports = reports.filter(created_at__date__gte=parsed_from)
    parsed_to = _parse_date(date_to)
    if parsed_to:
        reports = reports.filter(created_at__date__lte=parsed_to)

    if search_query:
        reports = reports.filter(
            Q(name__icontains=search_query) | Q(description__icontains=search_query)
        )

    reports = annotate_report_metrics(reports)
    summary = report_list_summary(reports)

    sort_map = {
        '-created_at': F('created_at').desc(),
        'created_at': F('created_at').asc(),
        'name': F('name').asc(),
        '-pass_rate': F('pass_rate').desc(nulls_last=True),
        'pass_rate': F('pass_rate').asc(nulls_last=True),
    }
    valid_sort = sort if sort in sort_map else '-created_at'
    reports = reports.order_by(sort_map[valid_sort], 'pk')

    page_obj = paginate_queryset(request, reports, per_page=10)
    for report in page_obj.object_list:
        report.pass_rate_percent = (
            round(report.pass_rate * 100, 1) if report.pass_rate is not None else None
        )
        duration = None
        if report.test_run_id and report.test_run:
            duration = report.test_run.duration
        elif report.test_suite_run_id and report.test_suite_run:
            duration = report.test_suite_run.duration
        report.duration_display = f'{duration:.2f} 秒' if duration is not None else '—'

    context = {
        'page_obj': page_obj,
        'projects': Project.objects.all(),
        'summary': summary,
        'selected_project': project_id,
        'report_type': report_type,
        'report_format': report_format,
        'date_from': date_from,
        'date_to': date_to,
        'search_query': search_query,
        'sort': valid_sort,
        'sort_options': REPORT_SORT_OPTIONS,
    }

    return render(request, 'test_manager/test_report_list.html', context)


@login_required
def test_report_detail(request, pk):
    """测试报告详情页面"""
    report = get_object_or_404(
        TestReport.objects.select_related(
            'project', 'test_run', 'test_run__environment',
            'test_suite_run', 'test_suite_run__environment', 'created_by',
        ),
        pk=pk,
    )
    results_qs = report_results_queryset(report)
    summary = report_summary(report, results_qs)

    result_status = request.GET.get('result_status', '')
    result_q = request.GET.get('result_q', '').strip()
    detail_results = results_qs
    if result_status in ('passed', 'failed', 'error', 'skipped'):
        detail_results = detail_results.filter(status=result_status)
    if result_q:
        detail_results = detail_results.filter(test_case__name__icontains=result_q)
    detail_results = detail_results.order_by('id')
    result_page = paginate_queryset(request, detail_results, per_page=20)

    active_tab = request.GET.get('tab', 'overview')
    if active_tab not in ('overview', 'results', 'raw'):
        active_tab = 'overview'

    report_content = None
    pdf_url = None
    if report.report_format == 'html':
        report_content = report.content
    elif report.report_format == 'json':
        try:
            report_content = json.dumps(
                json.loads(report.content), indent=2, ensure_ascii=False, default=str
            )
        except (TypeError, ValueError):
            report_content = report.content
    elif report.report_format == 'pdf':
        pdf_url = report.pdf_file.url if report.pdf_file else None
    else:
        report_content = report.content

    context = {
        'report': report,
        'summary': summary,
        'result_page': result_page,
        'result_status': result_status,
        'result_q': result_q,
        'status_options': [
            ('', '全部状态'),
            ('passed', '通过'),
            ('failed', '失败'),
            ('error', '错误'),
            ('skipped', '跳过'),
        ],
        'active_tab': active_tab,
        'report_content': report_content,
        'pdf_url': pdf_url,
        'pdf_pending': report.report_format == 'pdf' and not report.pdf_file,
        'content_length': len(report.content or ''),
    }

    return render(request, 'test_manager/test_report_detail.html', context)


@login_required
def test_report_delete(request, pk):
    """删除测试报告"""
    report = get_object_or_404(TestReport, pk=pk)

    if request.method == 'POST':
        report.delete()
        messages.success(request, f'测试报告 "{report.name}" 已成功删除')
        return redirect('test_report_list')

    return render(request, 'test_manager/test_report_confirm_delete.html', {'report': report})


def _build_results_workbook(report, results_qs):
    """把报告关联的用例结果导出为 openpyxl 工作簿。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '用例明细'

    headers = ['序号', '用例名称', '请求方法', '请求URL', '状态', '状态码', '响应时间(ms)', '错误摘要']
    if report.report_type == 'test_suite_run':
        headers.insert(4, '所属运行')
    sheet.append(headers)

    header_fill = PatternFill(start_color='2F5496', end_color='2F5496', fill_type='solid')
    for cell in sheet[1]:
        cell.font = Font(color='FFFFFF', bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')

    status_labels = {'passed': '通过', 'failed': '失败', 'error': '错误', 'skipped': '跳过'}
    for index, result in enumerate(results_qs.order_by('id'), start=1):
        row = [
            index,
            result.test_case.name,
            result.test_case.request_method,
            result.test_case.request_url,
            status_labels.get(result.status, result.status),
            result.response_status_code,
            result.response_time,
            result.error_message or '',
        ]
        if report.report_type == 'test_suite_run':
            row.insert(4, result.test_run.name)
        sheet.append(row)

    widths = [8, 28, 10, 40, 10, 10, 14, 40]
    if report.report_type == 'test_suite_run':
        widths.insert(4, 22)
    for column_index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(column_index)].width = width
    sheet.freeze_panes = 'A2'
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = 's'
            cell.alignment = Alignment(vertical='top', wrap_text=True)

    return workbook


def _download_filename(report, extension):
    base = os.path.splitext(report.name)[0]
    base = base.replace('\r', ' ').replace('\n', ' ').strip() or 'report'
    return f'{base}.{extension}'


@login_required
def test_report_download(request, pk, fmt):
    """下载报告原文或导出用例明细。"""
    report = get_object_or_404(
        TestReport.objects.select_related('project', 'test_run', 'test_suite_run'),
        pk=pk,
    )
    fmt = (fmt or '').lower()

    if fmt in ('html', 'json'):
        if report.report_format != fmt or not report.content:
            raise Http404('报告内容不存在')
        content_type = (
            'text/html; charset=utf-8' if fmt == 'html'
            else 'application/json; charset=utf-8'
        )
        return FileResponse(
            io.BytesIO(report.content.encode('utf-8')),
            as_attachment=True,
            filename=_download_filename(report, fmt),
            content_type=content_type,
        )

    if fmt == 'pdf':
        if report.report_format != 'pdf' or not report.pdf_file:
            raise Http404('PDF 文件不存在')
        try:
            pdf_handle = report.pdf_file.open('rb')
        except FileNotFoundError:
            raise Http404('PDF 文件不存在') from None
        return FileResponse(
            pdf_handle,
            as_attachment=True,
            filename=_download_filename(report, 'pdf'),
            content_type='application/pdf',
        )

    if fmt == 'xlsx':
        if not (report.test_run_id or report.test_suite_run_id):
            raise Http404('报告未关联测试运行')
        workbook = _build_results_workbook(report, report_results_queryset(report))
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return FileResponse(
            buffer,
            as_attachment=True,
            filename=_download_filename(report, 'xlsx'),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    raise Http404('未知下载格式')


@login_required
def generate_test_run_report(request, pk):
    """从测试运行生成测试报告"""
    test_run = get_object_or_404(
        TestRun.objects.select_related('project', 'environment', 'test_suite'),
        pk=pk,
    )

    if request.method == 'POST':
        form = GenerateReportForm(request.POST)
        if form.is_valid():
            fmt = form.cleaned_data['report_format']
            title = form.cleaned_data['name']

            results = list(
                test_run.test_results.select_related('test_case').all()
            )
            stats = report_result_stats(results)

            if fmt == 'json':
                report_content_str = json.dumps(
                    build_run_report_json(test_run, results, stats),
                    indent=2, ensure_ascii=False, default=str,
                )
            else:
                report_content_str = build_run_report_html(test_run, results, stats)

            report = TestReport(
                name=title,
                description=form.cleaned_data['description'],
                project=test_run.project,
                report_type='test_run',
                report_format=fmt,
                test_run=test_run,
                created_by=request.user,
                content=report_content_str or '',
            )
            report.save()

            if fmt == 'pdf':
                transaction.on_commit(
                    lambda: start_report_pdf_generation(report.pk, report_content_str, title)
                )
                messages.success(request, f'测试报告 "{report.name}" 已成功生成，PDF 正在后台生成')
            else:
                messages.success(request, f'测试报告 "{report.name}" 已成功生成')
            return redirect('test_report_detail', pk=report.pk)
    else:
        default_name = f"{test_run.name} - 测试报告 - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}"
        form = GenerateReportForm(initial={'name': default_name, 'report_format': 'html'})

    return render(request, 'test_manager/generate_test_report.html', {
        'form': form,
        'test_run': test_run,
    })


@login_required
def generate_test_suite_run_report(request, pk):
    """从测试套件运行生成测试报告"""
    test_suite_run = get_object_or_404(
        TestSuiteRun.objects.select_related('project', 'environment', 'test_suite'),
        pk=pk,
    )
    test_suite = test_suite_run.test_suite
    test_suite_name = test_suite.name if test_suite else '未关联测试套件'

    if request.method == 'POST':
        form = GenerateReportForm(request.POST)
        if form.is_valid():
            runs = list(
                TestRun.objects.filter(test_suite_run=test_suite_run)
                .prefetch_related(Prefetch(
                    'test_results',
                    queryset=TestResult.objects.select_related('test_case'),
                ))
                .order_by('id')
            )

            fmt = form.cleaned_data['report_format']
            if fmt == 'json':
                content = json.dumps(
                    build_suite_report_json(test_suite_run, runs),
                    indent=2, ensure_ascii=False, default=str,
                )
            else:
                content = build_suite_report_html(test_suite_run, runs)

            report = TestReport.objects.create(
                name=form.cleaned_data['name'],
                description=form.cleaned_data['description'],
                project=test_suite_run.project,
                report_type='test_suite_run',
                report_format=fmt,
                test_suite_run=test_suite_run,
                created_by=request.user,
                content=content,
            )
            messages.success(request, f'测试报告 "{report.name}" 已成功生成')
            return redirect('test_report_detail', pk=report.pk)
    else:
        default_name = f"{test_suite_name} - 测试报告 - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}"
        form = GenerateReportForm(initial={'name': default_name, 'report_format': 'html'})

    return render(request, 'test_manager/generate_test_report.html', {
        'form': form,
        'test_suite_run': test_suite_run,
    })
