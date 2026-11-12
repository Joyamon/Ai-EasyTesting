from django.contrib.auth import get_user_model
from django.test import TestCase


class LoginPageRedirectTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='auth-user', password='pass12345'
        )

    def _get(self, path):
        return self.client.get(path, HTTP_HOST='127.0.0.1')

    def test_anonymous_get_root_shows_login_page(self):
        response = self._get('/')
        self.assertEqual(response.status_code, 200)

    def test_anonymous_get_login_shows_login_page(self):
        response = self._get('/login/')
        self.assertEqual(response.status_code, 200)

    def test_authenticated_get_root_redirects_to_dashboard(self):
        self.client.force_login(self.user)
        response = self._get('/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/dashboard/')

    def test_authenticated_get_login_redirects_to_dashboard(self):
        self.client.force_login(self.user)
        response = self._get('/login/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/dashboard/')

    def test_anonymous_post_login_still_works(self):
        response = self.client.post(
            '/login/',
            {'username': 'auth-user', 'password': 'pass12345'},
            HTTP_HOST='127.0.0.1',
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/dashboard/')
