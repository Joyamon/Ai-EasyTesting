"""测试报告的只读分析：结果集、单报告汇总、列表指标与汇总。"""
from datetime import timedelta

from django.db.models import (
    Case,
    Count,
    ExpressionWrapper,
    F,
    FloatField,
    IntegerField,
    OuterRef,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from test_manager.model.models import TestResult


FAILED_STATUSES = ('failed', 'error')
STATUS_ORDER = ('passed', 'failed', 'error', 'skipped')
STATUS_LABELS = {
    'passed': '通过',
    'failed': '失败',
    'error': '错误',
    'skipped': '跳过',
}


def report_results_queryset(report):
    """返回报告关联的 TestResult 查询集；无关联运行时返回空集。"""
    queryset = TestResult.objects.select_related('test_case', 'test_run')
    if report.test_run_id:
        return queryset.filter(test_run_id=report.test_run_id)
    if report.test_suite_run_id:
        return queryset.filter(test_run__test_suite_run_id=report.test_suite_run_id)
    return queryset.none()


def _report_duration(report):
    if report.test_run_id:
        run = report.test_run
        return run.duration if run else None
    if report.test_suite_run_id:
        suite_run = report.test_suite_run
        return suite_run.duration if suite_run else None
    return None


def report_summary(report, results_qs):
    """计算单报告 KPI、图表数据、失败与最慢用例。"""
    counts = {
        row['status']: row['count']
        for row in results_qs.values('status').annotate(count=Count('id'))
    }
    status_counts = {status: counts.get(status, 0) for status in STATUS_ORDER}
    total = sum(counts.values())
    passed = status_counts['passed']
    pass_rate = passed / total if total else None

    code_rows = list(
        results_qs.exclude(response_status_code__isnull=True)
        .values('response_status_code')
        .annotate(count=Count('id'))
        .order_by('-count', 'response_status_code')[:8]
    )
    status_codes = [
        {'label': str(row['response_status_code']), 'count': row['count']}
        for row in code_rows
    ]
    no_response = results_qs.filter(response_status_code__isnull=True).count()
    if no_response:
        status_codes.append({'label': '无响应', 'count': no_response})

    failures = list(
        results_qs.filter(status__in=FAILED_STATUSES)
        .order_by(F('response_time').desc(nulls_last=True), 'id')[:10]
    )
    slowest = list(
        results_qs.exclude(response_time__isnull=True)
        .order_by('-response_time')[:10]
    )

    duration = _report_duration(report)

    return {
        'analysis_available': bool(report.test_run_id or report.test_suite_run_id),
        'total': total,
        'passed': passed,
        'failed': status_counts['failed'],
        'error': status_counts['error'],
        'skipped': status_counts['skipped'],
        'status_counts': status_counts,
        'pass_rate': pass_rate,
        'pass_rate_display': f'{pass_rate * 100:.1f}%' if pass_rate is not None else '—',
        'duration': duration,
        'duration_display': f'{duration:.2f} 秒' if duration is not None else '—',
        'status_codes': status_codes,
        'status_labels': STATUS_LABELS,
        'status_chart': {
            'labels': [STATUS_LABELS[status] for status in STATUS_ORDER],
            'values': [status_counts[status] for status in STATUS_ORDER],
        },
        'code_chart': {
            'labels': [item['label'] for item in status_codes],
            'values': [item['count'] for item in status_codes],
        },
        'failures': failures,
        'slowest': slowest,
    }


def annotate_report_metrics(queryset):
    """为报告查询集注解 total_results、passed_results、failed_results、pass_rate。"""
    run_total = (
        TestResult.objects.filter(test_run=OuterRef('test_run'))
        .order_by().values('test_run').annotate(c=Count('id')).values('c')
    )
    run_passed = (
        TestResult.objects.filter(test_run=OuterRef('test_run'), status='passed')
        .order_by().values('test_run').annotate(c=Count('id')).values('c')
    )
    run_failed = (
        TestResult.objects.filter(test_run=OuterRef('test_run'), status__in=FAILED_STATUSES)
        .order_by().values('test_run').annotate(c=Count('id')).values('c')
    )
    suite_total = (
        TestResult.objects.filter(test_run__test_suite_run=OuterRef('test_suite_run'))
        .order_by().values('test_run__test_suite_run').annotate(c=Count('id')).values('c')
    )
    suite_passed = (
        TestResult.objects.filter(
            test_run__test_suite_run=OuterRef('test_suite_run'), status='passed',
        )
        .order_by().values('test_run__test_suite_run').annotate(c=Count('id')).values('c')
    )
    suite_failed = (
        TestResult.objects.filter(
            test_run__test_suite_run=OuterRef('test_suite_run'), status__in=FAILED_STATUSES,
        )
        .order_by().values('test_run__test_suite_run').annotate(c=Count('id')).values('c')
    )

    def pick(run_subquery, suite_subquery):
        return Coalesce(
            Case(
                When(report_type='test_run', then=Subquery(run_subquery, output_field=IntegerField())),
                When(report_type='test_suite_run', then=Subquery(suite_subquery, output_field=IntegerField())),
                default=Value(0),
                output_field=IntegerField(),
            ),
            Value(0),
            output_field=IntegerField(),
        )

    annotated = queryset.annotate(
        total_results=pick(run_total, suite_total),
        passed_results=pick(run_passed, suite_passed),
        failed_results=pick(run_failed, suite_failed),
    )
    return annotated.annotate(
        pass_rate=Case(
            When(total_results=0, then=Value(None, output_field=FloatField())),
            default=ExpressionWrapper(
                F('passed_results') * 1.0 / F('total_results'),
                output_field=FloatField(),
            ),
            output_field=FloatField(),
        )
    )


def report_list_summary(queryset):
    """计算列表页 4 项汇总指标。"""
    rates = list(
        queryset.exclude(total_results=0).values_list('pass_rate', flat=True)
    )
    average = sum(rates) / len(rates) if rates else None
    covered_projects = (
        queryset.order_by()
        .values_list('project_id', flat=True)
        .distinct()
        .count()
    )
    recent_failed = queryset.filter(
        created_at__gte=timezone.now() - timedelta(days=7),
        failed_results__gt=0,
    ).count()
    return {
        'total_reports': queryset.count(),
        'average_pass_rate': average,
        'average_pass_rate_display': f'{average * 100:.1f}%' if average is not None else '—',
        'recent_failed_reports': recent_failed,
        'covered_projects': covered_projects,
    }
