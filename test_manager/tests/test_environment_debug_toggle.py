"""环境列表「允许调试」快捷开关契约。"""

import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Environment, Project


class EnvironmentDebugToggleTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='debug-owner', password='pass12345')
        self.other = User.objects.create_user(username='debug-other', password='pass12345')
        self.project = Project.objects.create(name='调试开关项目', created_by=self.user)
        self.enabled_env = Environment.objects.create(
            name='已允许调试', project=self.project, base_url='https://api.example.com',
            variables='{}', allow_debug_requests=True,
        )
        self.disabled_env = Environment.objects.create(
            name='未允许调试', project=self.project, base_url='https://api.example.com',
            variables='{}', allow_debug_requests=False,
        )
        other_project = Project.objects.create(name='他人项目', created_by=self.other)
        self.other_env = Environment.objects.create(
            name='他人环境', project=other_project, base_url='https://other.example.com',
            variables='{}', allow_debug_requests=False,
        )
        self.client.login(username='debug-owner', password='pass12345')

    def _toggle(self, environment, allow_debug):
        return self.client.post(
            reverse('environment_toggle_debug', kwargs={'pk': environment.pk}),
            data=json.dumps({'allow_debug': allow_debug}),
            content_type='application/json',
        )

    def test_list_renders_switch_reflecting_current_flag(self):
        response = self.client.get(reverse('environment_list'))
        html = response.content.decode()

        self.assertContains(response, f'debug-switch-{self.enabled_env.pk}')
        self.assertContains(response, f'debug-switch-{self.disabled_env.pk}')
        self.assertContains(response, f'data-allow-debug="1"')
        self.assertContains(response, f'data-allow-debug="0"')
        self.assertContains(response, f'data-debug-url="/environments/{self.enabled_env.pk}/debug-toggle/"')
        self.assertIn(f'id="debug-switch-{self.enabled_env.pk}"', html)

    def test_list_hides_switch_for_other_users_environment(self):
        response = self.client.get(reverse('environment_list'))

        self.assertContains(response, '他人环境')
        self.assertNotContains(response, f'debug-switch-{self.other_env.pk}')

    def test_toggle_turns_debug_on(self):
        response = self._toggle(self.disabled_env, True)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.assertTrue(response.json()['allow_debug_requests'])
        self.disabled_env.refresh_from_db()
        self.assertTrue(self.disabled_env.allow_debug_requests)

    def test_toggle_turns_debug_off(self):
        response = self._toggle(self.enabled_env, False)

        self.assertEqual(response.status_code, 200)
        self.enabled_env.refresh_from_db()
        self.assertFalse(self.enabled_env.allow_debug_requests)

    def test_toggle_rejects_other_users_environment(self):
        response = self._toggle(self.other_env, True)

        self.assertEqual(response.status_code, 404)
        self.other_env.refresh_from_db()
        self.assertFalse(self.other_env.allow_debug_requests)

    def test_toggle_requires_post(self):
        response = self.client.get(
            reverse('environment_toggle_debug', kwargs={'pk': self.disabled_env.pk})
        )

        self.assertEqual(response.status_code, 405)

    def test_toggle_rejects_invalid_json(self):
        response = self.client.post(
            reverse('environment_toggle_debug', kwargs={'pk': self.disabled_env.pk}),
            data='not-json',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])
