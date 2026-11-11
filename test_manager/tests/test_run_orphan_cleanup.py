from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, TransactionTestCase

from test_manager.model.models import Project, TestResult, TestRun
from test_manager.model.models import TestCase as ApiTestCase
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog


class _RunFixtureMixin:
    def _create_fixtures(self):
        self.user = get_user_model().objects.create_user(username='orphan-owner')
        self.project = Project.objects.create(name='OrphanProject', created_by=self.user)
        self.test_case = ApiTestCase.objects.create(
            name='OrphanCase',
            project=self.project,
            request_method='GET',
            request_url='http://example.com/orphan',
            created_by=self.user,
        )
        self.scheduled_task = ScheduledTask.objects.create(
            name='OrphanTask',
            created_by=self.user,
        )


class TestRunCascadeTests(_RunFixtureMixin, TestCase):
    def setUp(self):
        self._create_fixtures()

    def test_delete_run_cascades_results_and_nulls_log_refs(self):
        run = TestRun.objects.create(name='r', project=self.project, created_by=self.user)
        result = TestResult.objects.create(test_run=run, test_case=self.test_case, status='passed')
        log = TaskExecutionLog.objects.create(scheduled_task=self.scheduled_task, test_run=run)

        run.delete()

        self.assertFalse(TestResult.objects.filter(pk=result.pk).exists())
        log.refresh_from_db()
        self.assertIsNone(log.test_run)


class CleanOrphanCommandTests(_RunFixtureMixin, TransactionTestCase):
    def setUp(self):
        self._create_fixtures()

    def _make_dangling(self, model, pk, run_id=999999):
        from django.db import connection

        table = model._meta.db_table
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA foreign_keys = OFF')
            cursor.execute(f'UPDATE {table} SET test_run_id = %s WHERE id = %s', [run_id, pk])
            cursor.execute('PRAGMA foreign_keys = ON')

    def _make_run_result_log(self):
        run = TestRun.objects.create(name='dangling-run', project=self.project, created_by=self.user)
        result = TestResult.objects.create(test_run=run, test_case=self.test_case, status='passed')
        log = TaskExecutionLog.objects.create(scheduled_task=self.scheduled_task, test_run=run)
        self._make_dangling(TestResult, result.pk)
        self._make_dangling(TaskExecutionLog, log.pk)
        return run, result, log

    def test_dry_run_reports_without_writing(self):
        run, result, log = self._make_run_result_log()

        out = StringIO()
        call_command('clean_orphan_test_data', stdout=out)

        message = out.getvalue()
        self.assertIn('TestResult 1 条', message)
        self.assertIn('TaskExecutionLog 1 条', message)
        self.assertTrue(TestResult.objects.filter(pk=result.pk).exists())
        log.refresh_from_db()
        self.assertEqual(log.test_run_id, 999999)

        # Restore the references so suite teardown never meets dangling rows.
        self._make_dangling(TaskExecutionLog, log.pk, run_id=run.pk)
        self._make_dangling(TestResult, result.pk, run_id=run.pk)

    def test_apply_removes_dangling_result_and_nulls_dangling_log(self):
        run, result, log = self._make_run_result_log()

        out = StringIO()
        call_command('clean_orphan_test_data', '--apply', stdout=out)

        self.assertIn('删除 TestResult 1 条', out.getvalue())
        self.assertIn('置空 TaskExecutionLog.test_run 1 条', out.getvalue())
        self.assertFalse(TestResult.objects.filter(pk=result.pk).exists())
        log.refresh_from_db()
        self.assertIsNone(log.test_run)

    def test_null_log_reference_untouched(self):
        log = TaskExecutionLog.objects.create(scheduled_task=self.scheduled_task, test_run=None)

        out = StringIO()
        call_command('clean_orphan_test_data', '--apply', stdout=out)

        self.assertIn('置空 TaskExecutionLog.test_run 0 条', out.getvalue())
        self.assertTrue(TaskExecutionLog.objects.filter(pk=log.pk).exists())
        log.refresh_from_db()
        self.assertIsNone(log.test_run)
