from django.test import TestCase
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
