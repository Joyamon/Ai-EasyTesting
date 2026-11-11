from django.core.management.base import BaseCommand
from django.db import transaction

from test_manager.model.models import TestResult, TestRun
from test_manager.model.schedule import TaskExecutionLog


class Command(BaseCommand):
    help = '清理引用已删除 TestRun 的孤儿数据（默认 dry-run，仅统计）'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='实际执行清理（默认仅统计）')

    def handle(self, *args, **options):
        run_ids = TestRun.objects.values_list('id', flat=True)
        orphan_results = TestResult.objects.exclude(test_run_id__in=run_ids)
        orphan_logs = TaskExecutionLog.objects.filter(
            test_run_id__isnull=False
        ).exclude(test_run_id__in=run_ids)

        result_count = orphan_results.count()
        log_count = orphan_logs.count()

        if not options['apply']:
            self.stdout.write(
                f'待清理: TestResult {result_count} 条, TaskExecutionLog {log_count} 条（dry-run，加 --apply 执行）'
            )
            return

        with transaction.atomic():
            deleted_results = orphan_results.delete()[0]
            updated_logs = orphan_logs.update(test_run=None)

        self.stdout.write(
            self.style.SUCCESS(
                f'清理完成: 删除 TestResult {deleted_results} 条, 置空 TaskExecutionLog.test_run {updated_logs} 条'
            )
        )
