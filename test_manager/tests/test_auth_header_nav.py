from django.test import TestCase, override_settings
from django.urls import reverse


class AuthHeaderNavTests(TestCase):
    def test_login_page_has_no_ui_test_shortcut(self):
        response = self.client.get(reverse('login'))

        self.assertNotContains(response, f'href="{reverse("ui-test")}"')
        self.assertNotContains(response, 'ui测试')

    def test_login_page_header_hides_auth_buttons(self):
        response = self.client.get(reverse('login'))
        html = response.content.decode()

        self.assertNotIn(f'href="{reverse("login")}" class="btn btn-outline-light', html)
        self.assertNotIn(f'href="{reverse("register")}" class="btn btn-outline-light', html)
        self.assertIn(f'href="{reverse("register")}"', html)

    def test_auth_pages_include_bubble_canvas_and_script(self):
        for url_name in ('login', 'register'):
            response = self.client.get(reverse(url_name))

            self.assertContains(response, 'id="auth-bubbles-canvas"')
            self.assertContains(response, 'js/auth-bubbles.js')

    @override_settings(APP_NAME='AcmeQA')
    def test_login_page_uses_configured_app_name(self):
        response = self.client.get(reverse('login'))

        self.assertContains(response, 'AcmeQA')
        self.assertNotContains(response, 'EasyTesting')

    def test_login_page_defaults_to_project_name(self):
        response = self.client.get(reverse('login'))

        self.assertContains(response, 'EasyTesting')
