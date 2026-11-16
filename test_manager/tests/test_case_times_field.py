from django.contrib.auth.models import User
from django.test import TestCase as DjangoTestCase
from django.urls import reverse

from test_manager.forms import TestCaseForm
from test_manager.model.models import Project, TestCase


class CaseTimesFieldTests(DjangoTestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='times-user', password='pass12345')
        self.project = Project.objects.create(name='执行次数项目', created_by=self.user)
        self.client.force_login(self.user)

    def form_data(self, times):
        return {
            'name': '执行次数用例',
            'project': self.project.pk,
            'request_method': 'GET',
            'request_url': 'https://example.com/api',
            'expected_status_code': 200,
            'request_body_format': 'json',
            'times': times,
        }

    def test_model_default_times_is_zero(self):
        case = TestCase.objects.create(
            name='默认次数用例', project=self.project, request_method='GET',
            request_url='https://example.com/api', created_by=self.user,
        )
        self.assertEqual(case.times, 0)
        case.refresh_from_db()
        self.assertEqual(case.times, 0)

    def test_create_form_defaults_times_to_zero(self):
        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="times"')
        self.assertContains(response, 'value="0"')
        self.assertContains(response, 'min="0"')

    def test_negative_times_is_rejected(self):
        form = TestCaseForm(data=self.form_data(times=-1))
        self.assertFalse(form.is_valid())
        self.assertIn('times', form.errors)

    def test_zero_times_is_accepted(self):
        form = TestCaseForm(data=self.form_data(times=0))
        self.assertTrue(form.is_valid(), form.errors)

    def test_existing_case_times_still_rendered(self):
        case = TestCase.objects.create(
            name='五次用例', project=self.project, request_method='GET',
            request_url='https://example.com/api', times=5, created_by=self.user,
        )
        response = self.client.get(reverse('test_case_edit', kwargs={'pk': case.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="5"')
