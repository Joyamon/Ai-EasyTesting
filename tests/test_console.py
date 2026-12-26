"""Web 控制台接入层回归：CSRF 可信来源与认证写操作。"""
import os
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from orchestration.models import Project


class ConsoleCsrfTests(TestCase):
    def test_stdio_mcp_command_is_registered(self):
        """ai_mcp_server 必须可通过 manage.py 发现（mcp_server 已注册到 INSTALLED_APPS）。"""
        from django.core.management import get_commands

        self.assertIn('ai_mcp_server', get_commands())

    def test_dev_csrf_trusted_origins_cover_vite_ports(self):
        """开发模式默认信任 Vite 代理端口，生产模式必须显式配置。"""
        from aiqa.settings import _csrf_trusted_origins

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('DJANGO_CSRF_TRUSTED_ORIGINS', None)
            dev = _csrf_trusted_origins(True)
            self.assertIn('http://127.0.0.1:5174', dev)
            self.assertIn('http://localhost:5173', dev)
            self.assertEqual(_csrf_trusted_origins(False), [])
            os.environ['DJANGO_CSRF_TRUSTED_ORIGINS'] = 'https://console.example.com'
            self.assertEqual(_csrf_trusted_origins(False), ['https://console.example.com'])
        self.assertIn('http://127.0.0.1:5174', settings.CSRF_TRUSTED_ORIGINS)

    def test_authenticated_write_with_vite_origin_and_csrf_token(self):
        """浏览器登录态下，来自 Vite Origin 的控制台写请求应通过 CSRF 校验。"""
        user = get_user_model().objects.create_user(username='console-qa', password='StrongPass123!')
        project = Project.objects.create(name='控制台 CSRF 项目')
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(user)
        login_page = client.get('/admin/login/')
        csrf = login_page.cookies['csrftoken'].value

        denied = client.post('/api/v1/requirements/', {
            'project': project.id, 'title': '无 CSRF 头',
        }, HTTP_ORIGIN='http://127.0.0.1:5174')
        self.assertIn(denied.status_code, (403,), denied.content[:300])

        allowed = client.post('/api/v1/requirements/', {
            'project': project.id, 'title': '来自 Vite 的写请求',
        }, HTTP_ORIGIN='http://127.0.0.1:5174', HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(allowed.status_code, 201, allowed.content[:500])
