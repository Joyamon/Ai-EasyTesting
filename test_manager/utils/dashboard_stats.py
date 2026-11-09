"""仪表盘聚合统计。

把首页需要的 KPI、趋势和摘要查询集中在此，视图只负责取数与渲染。
"""
from datetime import timedelta

from django.db.models import Count, Min, Q
from django.utils import timezone

from test_manager.model.models import TestResult, TestRun
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog
from test_manager.model.ui_models import UITestRun

PASS_RATE_DAYS = 7
SERIES_DAYS = 30
STUCK_THRESHOLD = timedelta(minutes=30)
RECENT_FAILURES_LIMIT = 5
RECENT_LOG_LIMIT = 3
RUN_STATUSES = ('pending', 'running', 'completed', 'failed')


def _status_expressions(statuses):
    return {status: Count('id', filter=Q(status=status)) for status in statuses}


def _status_counts(queryset, statuses):
    return queryset.aggregate(**_status_expressions(statuses))


def _pass_rate(counts):
    total = counts['passed'] + counts['failed'] + counts['error']
    if not total:
        return None
    return round(counts['passed'] * 100.0 / total, 1)


def _pass_rate_display(value):
    return '—' if value is None else f'{value:.1f}%'


def _daily_pass_rate(now, days):
    today = timezone.localdate(now)
    start_date = today - timedelta(days=days - 1)

    rows = (
        TestResult.objects
        .filter(created_at__date__gte=start_date)
        .values('created_at__date')
        .annotate(**_status_expressions(('passed', 'failed', 'error')))
    )
    by_date = {row['created_at__date']: row for row in rows}

    series = []
    for offset in range(days):
        day = start_date + timedelta(days=offset)
        row = by_date.get(day, {})
        series.append({
            'date': day.isoformat(),
            'passed': row.get('passed', 0),
            'failed': row.get('failed', 0),
            'error': row.get('error', 0),
        })
    return series


def get_dashboard_stats(now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)

    window_start = now - timedelta(days=PASS_RATE_DAYS)
    previous_start = window_start - timedelta(days=PASS_RATE_DAYS)

    today_runs = TestRun.objects.filter(created_at__date=today).aggregate(
        total=Count('id'),
        completed=Count('id', filter=Q(status='completed')),
        failed=Count('id', filter=Q(status='failed')),
    )

    current_results = TestResult.objects.filter(created_at__gte=window_start, created_at__lte=now)
    current_counts = _status_counts(current_results, ('passed', 'failed', 'error'))
    current_rate = _pass_rate(current_counts)

    previous_results = TestResult.objects.filter(
        created_at__gte=previous_start, created_at__lt=window_start,
    )
    previous_rate = _pass_rate(_status_counts(previous_results, ('passed', 'failed', 'error')))

    delta = None
    delta_display = ''
    if current_rate is not None and previous_rate is not None:
        delta = round(current_rate - previous_rate, 1)
        delta_display = f'{delta:+.1f}pt'

    stuck_before = now - STUCK_THRESHOLD
    running_runs = TestRun.objects.filter(status='running')
    running = running_runs.aggregate(
        total=Count('id'),
        stuck=Count('id', filter=(
            Q(start_time__lt=stuck_before)
            | Q(start_time__isnull=True, created_at__lt=stuck_before)
        )),
    )

    week_start = today - timedelta(days=PASS_RATE_DAYS - 1)
    week_runs = TestRun.objects.filter(created_at__date__gte=week_start)
    week_status = _status_counts(week_runs, RUN_STATUSES)
    week_status['total'] = week_runs.count()

    recent_failures = [
        {
            'test_case': result.test_case.name,
            'test_run': result.test_run.name,
            'test_run_id': result.test_run_id,
            'status': result.status,
            'error_message': result.error_message,
            'created_at': result.created_at,
        }
        for result in (
            TestResult.objects
            .filter(status__in=('failed', 'error'))
            .select_related('test_case', 'test_run')
            .order_by('-created_at')[:RECENT_FAILURES_LIMIT]
        )
    ]

    schedule_agg = ScheduledTask.objects.aggregate(
        total=Count('id'),
        enabled=Count('id', filter=Q(is_enabled=True)),
        next_run_time=Min('next_run_time', filter=Q(is_enabled=True)),
    )
    recent_logs = [
        {
            'status': log.status,
            'start_time': log.start_time,
            'task_name': log.scheduled_task.name,
        }
        for log in (
            TaskExecutionLog.objects
            .select_related('scheduled_task')
            .order_by('-start_time')[:RECENT_LOG_LIMIT]
        )
    ]

    ui_agg = UITestRun.objects.aggregate(
        total=Count('id'),
        **{
            status: Count('id', filter=Q(status=status))
            for status in RUN_STATUSES
        },
    )
    ui_agg['latest_status'] = (
        UITestRun.objects.order_by('-created_at').values_list('status', flat=True).first()
    )

    return {
        'kpi': {
            'today_runs': {
                'total': today_runs['total'],
                'completed': today_runs['completed'],
                'failed': today_runs['failed'],
            },
            'pass_rate_7d': {
                'value': current_rate,
                'display': _pass_rate_display(current_rate),
                'delta': delta,
                'delta_display': delta_display,
            },
            'failures_7d': {
                'total': current_counts['failed'] + current_counts['error'],
                'failed': current_counts['failed'],
                'error': current_counts['error'],
            },
            'running': {
                'total': running['total'],
                'stuck': running['stuck'],
            },
        },
        'pass_rate_30d': _daily_pass_rate(now, SERIES_DAYS),
        'run_status_7d': week_status,
        'recent_failures': recent_failures,
        'schedule_summary': {
            'total': schedule_agg['total'],
            'enabled': schedule_agg['enabled'],
            'next_run_time': schedule_agg['next_run_time'],
            'recent_logs': recent_logs,
        },
        'ui_summary': ui_agg,
    }
