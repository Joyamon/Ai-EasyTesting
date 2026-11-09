import json
import os
import tempfile
from unittest.mock import patch

import pandas as pd
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from test_manager.model.db_models import DatabaseConnection
from test_manager.model.models import Project, TestCase as ApiTestCase
from test_manager.utils.check_url import is_safe_remote_url


class AnonymousAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='pass12345')
        self.project = Project.objects.create(name='P', created_by=self.user)
        self.test_case = ApiTestCase.objects.create(
            name='C', project=self.project, request_method='GET',
            request_url='http://example.com', created_by=self.user,
        )

    def test_tester_list_requires_login(self):
        response = self.client.get(reverse('test_users_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_anonymous_cannot_change_status(self):
        response = self.client.post(
            reverse('tester_change_status', args=[self.user.pk]),
            data={'is_active': True}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_staff)

    def test_anonymous_cannot_upload(self):
        upload = SimpleUploadedFile('x.txt', b'hello', content_type='text/plain')
        response = self.client.post(reverse('file_upload'), {'file': upload})
        self.assertEqual(response.status_code, 302)

    def test_anonymous_cannot_export_mock_data(self):
        response = self.client.get(reverse('mock-data-list'))
        self.assertEqual(response.status_code, 302)

    def test_anonymous_cannot_check_domain(self):
        response = self.client.get(reverse('domain_check'), {'url': 'http://example.com'})
        self.assertEqual(response.status_code, 302)


class DestructiveMethodTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='P', created_by=self.user)
        self.test_case = ApiTestCase.objects.create(
            name='C', project=self.project, request_method='GET',
            request_url='http://example.com', created_by=self.user,
        )

    def test_get_delete_test_case_is_rejected(self):
        response = self.client.get(reverse('test_case_delete', args=[self.test_case.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(ApiTestCase.objects.filter(pk=self.test_case.pk).exists())

    def test_post_delete_test_case_works(self):
        response = self.client.post(reverse('test_case_delete', args=[self.test_case.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ApiTestCase.objects.filter(pk=self.test_case.pk).exists())

    def test_get_delete_test_suite_is_rejected(self):
        from test_manager.model.models import TestSuite
        suite = TestSuite.objects.create(name='S', project=self.project, created_by=self.user)
        response = self.client.get(reverse('test_suite_delete', args=[suite.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(TestSuite.objects.filter(pk=suite.pk).exists())


class TesterStatusPrivilegeTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username='admin', password='pass12345')
        self.user = User.objects.create_user(username='normal', password='pass12345')
        self.target = User.objects.create_user(username='target', password='pass12345')

    def test_non_superuser_cannot_change_status(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('tester_change_status', args=[self.target.pk]),
            data={'is_active': False}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)

    def test_status_change_does_not_grant_staff(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('tester_change_status', args=[self.target.pk]),
            data={'is_active': True}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)
        self.assertFalse(self.target.is_staff)


class FileUploadTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='pass12345')
        self.client.force_login(self.user)
        self.tmp_media = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp_media, ignore_errors=True)

    def test_upload_saves_under_media_and_returns_media_url(self):
        upload = SimpleUploadedFile('report.txt', b'hello', content_type='text/plain')
        with self.settings(MEDIA_ROOT=self.tmp_media):
            response = self.client.post(reverse('file_upload'), {'file': upload})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        self.assertTrue(payload['file_url'].startswith('/media/uploads/'))
        saved_path = os.path.join(self.tmp_media, 'uploads', payload['file_id'])
        self.assertTrue(os.path.exists(saved_path))

    def test_blocked_extension_is_rejected(self):
        upload = SimpleUploadedFile('evil.html', b'<script>x</script>', content_type='text/html')
        with self.settings(MEDIA_ROOT=self.tmp_media):
            response = self.client.post(reverse('file_upload'), {'file': upload})
        self.assertEqual(response.status_code, 400)


class DebugEndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='normal', password='pass12345')
        self.staff = User.objects.create_user(username='staff', password='pass12345', is_staff=True)

    def test_anonymous_cannot_access_task_monitor_api(self):
        response = self.client.get(reverse('task_monitor_api'))
        self.assertEqual(response.status_code, 302)

    def test_non_staff_cannot_access_task_monitor_api(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('task_monitor_api'))
        self.assertEqual(response.status_code, 403)


class UrlSafetyTests(TestCase):
    def test_private_and_loopback_addresses_are_blocked(self):
        self.assertFalse(is_safe_remote_url('http://127.0.0.1/'))
        self.assertFalse(is_safe_remote_url('http://localhost/'))
        self.assertFalse(is_safe_remote_url('http://169.254.169.254/latest/meta-data/'))

    def test_non_http_schemes_are_blocked(self):
        self.assertFalse(is_safe_remote_url('file:///etc/passwd'))
        self.assertFalse(is_safe_remote_url('ftp://example.com/file'))


class BatchSqlAuthorizationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='db-owner', password='pass12345')
        self.other = User.objects.create_user(username='db-other', password='pass12345')
        self.admin = User.objects.create_superuser(username='db-admin', password='pass12345')
        self.connection = DatabaseConnection.objects.create(
            name='Owned', host='127.0.0.1', username='u', password='p',
            database='demo', created_by=self.owner,
        )

    def _post(self, user, payload):
        self.client.force_login(user)
        return self.client.post(
            reverse('db-execute-batch'), data=json.dumps(payload),
            content_type='application/json',
        )

    def test_non_owner_cannot_use_connection(self):
        with patch('test_manager.views.tools_views.connect_mysql') as execute:
            response = self._post(self.other, {
                'connection_id': self.connection.pk, 'sqls': 'select 1',
            })
        self.assertEqual(response.status_code, 404)
        execute.assert_not_called()

    def test_non_superuser_cannot_self_enable_write(self):
        with patch('test_manager.views.tools_views.connect_mysql') as execute:
            response = self._post(self.owner, {
                'connection_id': self.connection.pk, 'sqls': 'delete from demo',
                'allow_write': True,
            })
        self.assertEqual(response.status_code, 400)
        execute.assert_not_called()

    def test_select_with_updated_at_is_not_blocked(self):
        with patch('test_manager.views.tools_views.connect_mysql_page',
                   return_value=(pd.DataFrame(), 0)) as execute:
            response = self._post(self.owner, {
                'connection_id': self.connection.pk, 'sqls': 'select updated_at from demo',
            })
        self.assertEqual(response.status_code, 200)
        execute.assert_called_once()

    def test_superuser_can_enable_write(self):
        with patch('test_manager.views.tools_views.connect_mysql',
                   return_value=pd.DataFrame()):
            response = self._post(self.admin, {
                'connection_id': self.connection.pk, 'sqls': 'delete from demo',
                'allow_write': True,
            })
        self.assertEqual(response.status_code, 200)

    def test_invalid_connection_id_is_rejected(self):
        response = self._post(self.owner, {'connection_id': 'abc', 'sqls': 'select 1'})
        self.assertEqual(response.status_code, 400)
