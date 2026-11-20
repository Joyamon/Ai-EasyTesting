from django.test import TestCase
from django.urls import reverse


class InfoPagesTests(TestCase):
    def test_privacy_page_renders(self):
        response = self.client.get(reverse('privacy_policy'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '隐私政策')
        self.assertContains(response, 'Cookie')

    def test_terms_page_renders(self):
        response = self.client.get(reverse('terms_of_service'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '使用条款')
        self.assertContains(response, 'MIT')

    def test_help_page_renders(self):
        response = self.client.get(reverse('help_page'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '帮助')
        self.assertContains(response, '快速上手')

    def test_login_footer_links_to_info_pages(self):
        response = self.client.get(reverse('login'))

        self.assertContains(response, f'href="{reverse("privacy_policy")}"')
        self.assertContains(response, f'href="{reverse("terms_of_service")}"')
        self.assertContains(response, f'href="{reverse("help_page")}"')
