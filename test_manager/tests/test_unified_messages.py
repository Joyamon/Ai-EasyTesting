"""统一消息提示契约：内容区顶部可关闭横幅、Bootstrap 合法标签、无原生弹窗/浮动 toast。"""

import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.messages import constants as message_constants
from django.contrib.messages.storage.base import Message
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse

from test_manager.models import Project

APP_TEMPLATE_ROOT = Path(settings.BASE_DIR) / 'templates'
MESSAGES_JS = Path(settings.BASE_DIR) / 'static' / 'js' / 'messages.js'
PAGE_MESSAGES_JS = Path(settings.BASE_DIR) / 'static' / 'js' / 'page-messages.js'
NATIVE_ALERT_RE = re.compile(r'(?<![.\w])alert\s*\(')


def _app_templates():
    return [
        path for path in APP_TEMPLATE_ROOT.rglob('*.html')
        if path.relative_to(APP_TEMPLATE_ROOT).parts[0] != 'test'
    ]


class UnifiedMessageRenderingTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='message_user', password='pass12345'
        )
        self.client.force_login(self.user)

    def test_error_message_renders_as_bootstrap_danger_alert(self):
        html = render_to_string('partials/messages.html', {
            'messages': [Message(message_constants.ERROR, '项目更新失败')],
        })

        self.assertIn('alert alert-danger alert-dismissible fade show', html)
        self.assertIn('项目更新失败', html)
        self.assertNotIn('alert-error', html)

    def test_success_message_renders_as_dismissible_banner_on_page(self):
        project = Project.objects.create(name='消息测试项目', created_by=self.user)

        response = self.client.post(
            reverse('project_edit', args=[project.pk]),
            {'name': '消息测试项目', 'description': '更新说明'},
            follow=True,
        )

        self.assertContains(response, '项目更新成功')
        self.assertContains(response, 'alert alert-success alert-dismissible fade show')

    def test_login_page_uses_shared_dismissible_banner(self):
        html = render_to_string('auth/login.html', {
            'messages': [Message(message_constants.SUCCESS, '退出成功')],
        })

        self.assertIn('alert alert-success alert-dismissible fade show', html)
        self.assertIn('退出成功', html)

    def test_base_layout_defines_page_message_helpers(self):
        response = self.client.get(reverse('dashboard'))
        html = response.content.decode()
        source = PAGE_MESSAGES_JS.read_text(encoding='utf-8')

        self.assertIn('js/page-messages.js', html)
        self.assertIn('window.showPageMessage = function', source)
        self.assertIn('window.showPageMessageAndReload = function', source)
        self.assertIn('easytesting.pendingMessage', source)

    def test_base_layout_loads_auto_dismiss_script(self):
        response = self.client.get(reverse('dashboard'))
        html = response.content.decode()
        source = PAGE_MESSAGES_JS.read_text(encoding='utf-8')

        self.assertContains(response, 'js/messages.js')
        self.assertIn('js/page-messages.js', html)
        self.assertIn('window.autoDismissMessage(alert);', source)

    def test_auth_layout_loads_auto_dismiss_script(self):
        self.client.logout()
        response = self.client.get(reverse('login'))

        self.assertContains(response, 'js/messages.js')

    def test_auto_dismiss_script_hides_banner_after_three_seconds(self):
        source = MESSAGES_JS.read_text(encoding='utf-8')

        self.assertIn('DISMISS_MS = 3000', source)
        self.assertIn('.messages .alert', source)
        self.assertIn('bootstrap.Alert', source)

    def test_app_templates_have_no_native_alert(self):
        offenders = [
            str(path.relative_to(settings.BASE_DIR))
            for path in _app_templates()
            if NATIVE_ALERT_RE.search(path.read_text(encoding='utf-8'))
        ]

        self.assertEqual(offenders, [])

    def test_app_templates_have_no_floating_toast(self):
        offenders = [
            str(path.relative_to(settings.BASE_DIR))
            for path in _app_templates()
            if 'bootstrap.Toast' in path.read_text(encoding='utf-8')
        ]

        self.assertEqual(offenders, [])
