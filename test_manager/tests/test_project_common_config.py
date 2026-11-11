import json
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Environment, TestCase as ApiTestCase
from test_manager.utils.httprunner_executor import (
    _execute_with_requests,
    merge_request_headers,
    merge_validation_rules,
)
from test_manager.model.models import Project


class ProjectCommonConfigFieldTests(TestCase):
    """Project.common_headers / common_validation_rules 字段契约。"""

    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='pass12345')

    def test_common_fields_default_empty(self):
        project = Project.objects.create(name='P1', created_by=self.user)
        self.assertEqual(project.common_headers, {})
        self.assertEqual(project.common_validation_rules, [])

    def test_common_fields_roundtrip(self):
        project = Project.objects.create(
            name='P1', created_by=self.user,
            common_headers={'X-Env': 'test'},
            common_validation_rules=[{"eq": ["$.code", 0]}],
        )
        project.refresh_from_db()
        self.assertEqual(project.common_headers, {'X-Env': 'test'})
        self.assertEqual(project.common_validation_rules, [{"eq": ["$.code", 0]}])


class HeaderMergeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='merger', password='pass12345')
        self.project = Project.objects.create(name='M1', created_by=self.user)

    def make_case(self, **kwargs):
        defaults = dict(
            name='m', project=self.project, request_method='GET',
            request_url='/x', created_by=self.user,
        )
        defaults.update(kwargs)
        return ApiTestCase.objects.create(**defaults)

    def test_case_headers_only_when_no_common(self):
        case = self.make_case(request_headers={'A': '1'})
        self.assertEqual(merge_request_headers(case), {'A': '1'})

    def test_common_and_case_merged_case_wins_on_conflict(self):
        self.project.common_headers = {'A': 'common', 'B': 'common'}
        self.project.save()
        case = self.make_case(request_headers={'A': 'case'})
        self.assertEqual(merge_request_headers(case), {'A': 'case', 'B': 'common'})

    def test_common_only_when_case_empty(self):
        self.project.common_headers = {'B': 'common'}
        self.project.save()
        case = self.make_case(request_headers={})
        self.assertEqual(merge_request_headers(case), {'B': 'common'})

    def test_legacy_invalid_common_headers_ignored(self):
        self.project.common_headers = 'not-a-dict'
        self.project.save()
        case = self.make_case(request_headers={'A': '1'})
        self.assertEqual(merge_request_headers(case), {'A': '1'})


class ValidationMergeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='validator', password='pass12345')
        self.project = Project.objects.create(name='V1', created_by=self.user)
        self.environment = Environment.objects.create(
            name='E', project=self.project, base_url='http://example.test',
        )

    def make_case(self, **kwargs):
        defaults = dict(
            name='v', project=self.project, request_method='GET',
            request_url='/x', created_by=self.user, expected_status_code=200,
        )
        defaults.update(kwargs)
        return ApiTestCase.objects.create(**defaults)

    def _mock_response(self, body):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        resp.json.return_value = body
        resp.text = json.dumps(body)
        return resp

    def test_rules_order_common_first_then_case(self):
        self.project.common_validation_rules = [{"eq": ["$.code", 0]}]
        self.project.save()
        case = self.make_case(validation_rules=[{"eq": ["$.data.id", 1]}])
        self.assertEqual(
            merge_validation_rules(case),
            [
                {"eq": ["$.code", 0]},
                {"eq": ["$.data.id", 1]},
            ],
        )

    @patch('test_manager.utils.httprunner_executor.requests')
    def test_common_rule_failure_marks_failed_with_source_prefix(self, mock_requests):
        self.project.common_validation_rules = [{"eq": ["$.code", 0]}]
        self.project.save()
        case = self.make_case(validation_rules=[])
        mock_requests.request.return_value = self._mock_response({'code': 1})

        result = _execute_with_requests(case, self.environment)

        self.assertEqual(result['status'], 'failed')
        self.assertIn('[公共断言]', result['error_message'])
        sources = {v.get('source') for v in result['validators']}
        self.assertIn('公共断言', sources)

    @patch('test_manager.utils.httprunner_executor.requests')
    def test_case_rule_failure_uses_case_source(self, mock_requests):
        case = self.make_case(validation_rules=[{"eq": ["$.code", 0]}])
        mock_requests.request.return_value = self._mock_response({'code': 1})

        result = _execute_with_requests(case, self.environment)

        self.assertEqual(result['status'], 'failed')
        self.assertIn('[用例断言]', result['error_message'])

    @patch('test_manager.utils.httprunner_executor.requests')
    def test_common_header_variable_replaced_after_merge(self, mock_requests):
        self.project.common_headers = {'Authorization': 'Bearer ${token}'}
        self.project.save()
        case = self.make_case(request_headers={})
        mock_requests.request.return_value = self._mock_response({'code': 0})

        _execute_with_requests(case, self.environment, variables={'token': 'abc'})

        sent_headers = mock_requests.request.call_args.kwargs['headers']
        self.assertEqual(sent_headers['Authorization'], 'Bearer abc')

    @patch('test_manager.utils.httprunner_executor.requests')
    def test_empty_config_execution_unchanged(self, mock_requests):
        case = self.make_case(request_headers={'A': '1'})
        mock_requests.request.return_value = self._mock_response({'code': 0})

        result = _execute_with_requests(case, self.environment)

        self.assertEqual(result['status'], 'passed')
        sent_headers = mock_requests.request.call_args.kwargs['headers']
        self.assertEqual(sent_headers, {'A': '1'})


class CommonConfigViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='cfg-admin', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='C1', created_by=self.user)

    def test_get_renders_current_config(self):
        self.project.common_headers = {'X-Env': 'test'}
        self.project.save()
        response = self.client.get(reverse('project_common_config', kwargs={'pk': self.project.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'X-Env')

    def test_post_valid_json_saves(self):
        response = self.client.post(reverse('project_common_config', kwargs={'pk': self.project.pk}), {
            'common_headers_json': '{"X-A": "1"}',
            'common_validation_rules_json': '[{"eq": ["$.code", 0]}]',
        })
        self.assertEqual(response.status_code, 302)
        self.project.refresh_from_db()
        self.assertEqual(self.project.common_headers, {'X-A': '1'})
        self.assertEqual(self.project.common_validation_rules, [{"eq": ["$.code", 0]}])

    def test_post_invalid_json_rejected(self):
        response = self.client.post(reverse('project_common_config', kwargs={'pk': self.project.pk}), {
            'common_headers_json': 'not json',
        })
        self.assertEqual(response.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(self.project.common_headers, {})

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(reverse('project_common_config', kwargs={'pk': self.project.pk}))
        self.assertEqual(response.status_code, 302)

    def test_post_wrong_container_type_rejected(self):
        response = self.client.post(reverse('project_common_config', kwargs={'pk': self.project.pk}), {
            'common_headers_json': '["a"]',
            'common_validation_rules_json': '{"eq": 1}',
        })
        self.assertEqual(response.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(self.project.common_headers, {})
        self.assertEqual(self.project.common_validation_rules, [])

    def test_post_whitespace_only_treated_as_empty(self):
        response = self.client.post(reverse('project_common_config', kwargs={'pk': self.project.pk}), {
            'common_headers_json': '   ',
        })
        self.assertEqual(response.status_code, 302)
        self.project.refresh_from_db()
        self.assertEqual(self.project.common_headers, {})

    def test_partial_invalid_json_saves_nothing(self):
        response = self.client.post(reverse('project_common_config', kwargs={'pk': self.project.pk}), {
            'common_headers_json': '{"X-A": "1"}',
            'common_validation_rules_json': 'not json',
        })
        self.assertEqual(response.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(self.project.common_headers, {})


class CommonConfigEditorTests(TestCase):
    """公共配置页：表格/文本双模式编辑器渲染。"""

    def setUp(self):
        self.user = User.objects.create_user(username='cfg-editor', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='E1', created_by=self.user)

    def test_page_renders_dual_mode_editors(self):
        self.project.common_headers = {'X-Env': 'test'}
        self.project.common_validation_rules = [{"eq": ["$.code", 0]}]
        self.project.save()
        response = self.client.get(reverse('project_common_config', kwargs={'pk': self.project.pk}))
        content = response.content.decode()
        self.assertIn('表格模式', content)
        self.assertIn('文本模式', content)
        for element_id in (
            'common-headers-container', 'common-validation-container',
            'add-common-header-btn', 'add-common-validation-btn',
            'common-headers-text', 'common-validation-text',
        ):
            self.assertIn(element_id, content)

    def test_hidden_form_fields_still_submit_json(self):
        self.project.common_headers = {'X-Env': 'test'}
        self.project.save()
        response = self.client.get(reverse('project_common_config', kwargs={'pk': self.project.pk}))
        content = response.content.decode()
        self.assertIn('name="common_headers_json"', content)
        self.assertIn('name="common_validation_rules_json"', content)
        self.assertIn('d-none', content)


class CaseFormBadgeTests(TestCase):
    """用例表单：折叠分区渲染 + 公共配置联动徽标计数。"""

    def setUp(self):
        self.user = User.objects.create_user(username='form-viewer', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='F1', created_by=self.user)

    def test_create_form_shows_badge_with_common_count(self):
        self.project.common_headers = {'A': '1', 'B': '2'}
        self.project.common_validation_rules = [{"eq": ["$.code", 0]}]
        self.project.save()

        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '执行时自动附加 2 个项目公共请求头')
        self.assertContains(response, '执行时自动校验 1 条项目公共断言')

    def test_create_form_without_common_config_has_no_badge(self):
        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})
        self.assertNotContains(response, '项目公共请求头')
        self.assertNotContains(response, '项目公共断言')

    def test_edit_form_shows_badge(self):
        self.project.common_headers = {'A': '1'}
        self.project.save()
        case = ApiTestCase.objects.create(
            name='f', project=self.project, request_method='GET',
            request_url='/x', created_by=self.user,
        )
        response = self.client.get(reverse('test_case_edit', kwargs={'pk': case.pk}))
        self.assertContains(response, '执行时自动附加 1 个项目公共请求头')

    def test_form_has_five_collapsible_sections(self):
        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})
        content = response.content.decode()
        for section_id in ('section-basic', 'section-request', 'section-headers', 'section-extract', 'section-validation'):
            self.assertIn(section_id, content)
        self.assertIn('collapse show', content)

    def test_create_form_malformed_project_param_renders_200(self):
        response = self.client.get(reverse('test_case_create'), {'project': 'abc'})
        self.assertEqual(response.status_code, 200)

    def test_create_form_cancel_link_targets_project(self):
        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})
        self.assertContains(response, reverse('project_detail', kwargs={'pk': self.project.pk}))

    def test_edit_form_cancel_link_targets_project(self):
        case = ApiTestCase.objects.create(
            name='f', project=self.project, request_method='GET',
            request_url='/x', created_by=self.user,
        )
        response = self.client.get(reverse('test_case_edit', kwargs={'pk': case.pk}))
        self.assertContains(response, reverse('project_detail', kwargs={'pk': self.project.pk}))

    def test_failed_post_renders_badge(self):
        self.project.common_headers = {'A': '1'}
        self.project.save()
        response = self.client.post(
            reverse('test_case_create') + f'?project={self.project.pk}',
            {'name': ''},  # invalid: name empty + required fields omitted
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '执行时自动附加 1 个项目公共请求头')
