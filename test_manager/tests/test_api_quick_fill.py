"""API 用例快速填写契约：cURL 导入、试运行反推、AI 补全、环境调试开关。"""

import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from test_manager.model.models import Environment, Project


class CurlParserTests(SimpleTestCase):
    def test_simple_get(self):
        result = _parse("curl 'https://api.example.com/users?page=1'")

        self.assertEqual(result['method'], 'GET')
        self.assertEqual(result['url'], 'https://api.example.com/users?page=1')
        self.assertEqual(result['headers'], {})
        self.assertIsNone(result['body'])
        self.assertEqual(result['warnings'], [])

    def test_post_json_with_headers(self):
        result = _parse(
            "curl -X POST 'https://api.example.com/users' "
            "-H 'Content-Type: application/json' "
            "-H 'Authorization: Bearer abc' "
            "--data-raw '{\"name\": \"Tom\"}'"
        )

        self.assertEqual(result['method'], 'POST')
        self.assertEqual(result['body'], {'name': 'Tom'})
        self.assertEqual(result['body_format'], 'json')
        self.assertEqual(result['headers']['Authorization'], 'Bearer abc')
        self.assertEqual(result['headers']['Content-Type'], 'application/json')

    def test_method_inferred_from_data(self):
        result = _parse("curl https://api.example.com/login -d 'user=a&pass=b'")

        self.assertEqual(result['method'], 'POST')
        self.assertEqual(result['body'], 'user=a&pass=b')
        self.assertEqual(result['body_format'], 'json')

    def test_form_data_with_file_warns(self):
        result = _parse(
            "curl -X POST https://api.example.com/upload "
            "-F 'name=Tom' -F 'file=@/tmp/a.txt'"
        )

        self.assertEqual(result['body'], {'name': 'Tom'})
        self.assertEqual(result['body_format'], 'form-data')
        self.assertTrue(result['warnings'])

    def test_line_continuation_and_quotes(self):
        result = _parse(
            "curl -X PUT 'https://api.example.com/items/1' \\\n"
            "  -H \"X-Trace: a:b\" \\\n"
            "  --data '{\"title\": \"hello\"}'"
        )

        self.assertEqual(result['method'], 'PUT')
        self.assertEqual(result['headers']['X-Trace'], 'a:b')
        self.assertEqual(result['body'], {'title': 'hello'})

    def test_unsupported_flags_warn(self):
        result = _parse(
            "curl -k --compressed -b 'sid=1' https://api.example.com/ping"
        )

        self.assertEqual(result['url'], 'https://api.example.com/ping')
        self.assertGreaterEqual(len(result['warnings']), 3)

    def test_user_agent_and_referer_become_headers(self):
        result = _parse(
            "curl -A 'agent/1.0' -e 'https://ref.example.com' https://api.example.com/ping"
        )

        self.assertEqual(result['headers']['User-Agent'], 'agent/1.0')
        self.assertEqual(result['headers']['Referer'], 'https://ref.example.com')

    def test_empty_raises(self):
        with self.assertRaises(_curl_errors()):
            _parse('   ')

    def test_missing_url_raises(self):
        with self.assertRaises(_curl_errors()):
            _parse("curl -X POST -d 'a=1'")


def _parse(command):
    from test_manager.utils.curl_parser import parse_curl
    return parse_curl(command)


def _curl_errors():
    from test_manager.utils.curl_parser import CurlParseError
    return CurlParseError


def _ok_response():
    response = MagicMock()
    response.status_code = 200
    response.headers = {}
    response.content = b'{"ok": true}'
    response.encoding = 'utf-8'
    response.json.return_value = {'ok': True}
    return response


class AIFillValidationTests(SimpleTestCase):
    def test_valid_and_invalid_entries_are_split(self):
        from test_manager.utils.ai_fill import validate_results

        rules, extracts, dropped = validate_results({
            'validation_rules': [
                {'eq': ['status_code', 200]},
                {'contains': ['$.data.msg', 'ok']},
                {'eq': ['data.id', 1]},
                {'bogus': ['$.x', 1]},
            ],
            'extract_params': [
                {'name': 'token', 'path': '$.data.token'},
                {'name': '', 'path': '$.data.token'},
                {'name': 'bad', 'path': 'data.token'},
            ],
            'description': '登录接口',
        })

        self.assertEqual(rules, [
            {'eq': ['status_code', 200]},
            {'contains': ['$.data.msg', 'ok']},
        ])
        self.assertEqual(extracts, [{'name': 'token', 'path': '$.data.token'}])
        self.assertEqual(dropped, 4)


class QuickFillEndpointTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='quick_fill_user', password='pass12345')
        self.other = User.objects.create_user(username='quick_fill_other', password='pass12345')
        self.project = Project.objects.create(name='快速填写项目', created_by=self.user)
        self.allowed_env = Environment.objects.create(
            name='可调试目标环境X', project=self.project,
            base_url='https://api.example.com', allow_debug_requests=True,
        )
        self.denied_env = Environment.objects.create(
            name='不可调试目标环境X', project=self.project,
            base_url='https://api.example.com', allow_debug_requests=False,
        )
        other_project = Project.objects.create(name='他人项目', created_by=self.other)
        self.other_env = Environment.objects.create(
            name='他人环境', project=other_project,
            base_url='https://api.example.com', allow_debug_requests=True,
        )
        self.client.force_login(self.user)

    def test_environment_defaults_to_debug_disabled(self):
        env = Environment.objects.create(
            name='默认环境', project=self.project, base_url='https://api.example.com',
        )

        self.assertFalse(env.allow_debug_requests)

    def test_parse_curl_endpoint_returns_fields(self):
        response = self.client.post(
            reverse('test_case_parse_curl'),
            data=json.dumps({'command': "curl -X POST https://a.com/x -d '{\"a\": 1}'"}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['method'], 'POST')
        self.assertEqual(payload['body'], {'a': 1})

    def test_parse_curl_endpoint_reports_error(self):
        response = self.client.post(
            reverse('test_case_parse_curl'),
            data=json.dumps({'command': ''}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])

    def test_preview_rejects_disabled_environment(self):
        response = self._preview(self.denied_env)

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()['success'])

    def test_preview_rejects_other_users_environment(self):
        response = self._preview(self.other_env)

        self.assertEqual(response.status_code, 403)

    def test_preview_returns_response_summary(self):
        fake = MagicMock()
        fake.status_code = 200
        fake.headers = {'Content-Type': 'application/json'}
        fake.content = b'{"ok": true}'
        fake.encoding = 'utf-8'
        fake.json.return_value = {'ok': True}

        with patch('test_manager.utils.preview_request.requests.request', return_value=fake) as request_mock:
            response = self._preview(self.allowed_env)

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['status_code'], 200)
        self.assertEqual(payload['body'], {'ok': True})
        self.assertFalse(payload['truncated'])
        sent = request_mock.call_args
        self.assertEqual(sent.kwargs['timeout'], 15)

    def test_ai_fill_without_llm_config(self):
        with patch('test_manager.utils.ai_fill.resolve_llm_model', return_value=None):
            response = self.client.post(
                reverse('test_case_ai_fill'),
                data=json.dumps({'request_method': 'GET', 'request_url': '/ping'}),
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])

    def test_ai_fill_returns_filtered_rules(self):
        llm_text = json.dumps({
            'validation_rules': [{'eq': ['status_code', 200]}, {'bad': ['x', 1]}],
            'extract_params': [{'name': 'token', 'path': '$.data.token'}],
            'description': '登录接口',
        })
        with patch('test_manager.utils.ai_fill.resolve_llm_model', return_value={'value': '1:m'}), \
                patch('test_manager.utils.ai_fill.call_llm', return_value=llm_text):
            response = self.client.post(
                reverse('test_case_ai_fill'),
                data=json.dumps({
                    'request_method': 'POST',
                    'request_url': '/login',
                    'request_body': {'user': 'a'},
                }),
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['validation_rules'], [{'eq': ['status_code', 200]}])
        self.assertEqual(payload['extract_params'], [{'name': 'token', 'path': '$.data.token'}])
        self.assertEqual(payload['dropped'], 1)

    def test_case_form_exposes_quick_fill_and_debug_environments(self):
        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})
        html = response.content.decode()

        self.assertContains(response, 'curlImportPanel')
        self.assertContains(response, 'tryRunModal')
        self.assertContains(response, 'aiFillModal')
        self.assertContains(response, 'previewAuthCookie')
        self.assertContains(response, 'previewAuthToken')
        self.assertIn('可调试目标环境X', html)
        self.assertNotIn('不可调试目标环境X', html)

    def test_case_form_exposes_preview_bulk_check_controls(self):
        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})

        self.assertContains(response, 'previewSelectAll')
        self.assertContains(response, 'previewInvertSelect')

    def test_preview_request_uses_temp_cookie(self):
        with patch('test_manager.utils.preview_request.requests.request', return_value=_ok_response()) as request_mock:
            response = self._preview(self.allowed_env, {'auth_cookie': 'sid=abc; theme=dark'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(request_mock.call_args.kwargs['headers']['Cookie'], 'sid=abc; theme=dark')

    def test_preview_request_uses_temp_bearer_token(self):
        with patch('test_manager.utils.preview_request.requests.request', return_value=_ok_response()) as request_mock:
            response = self._preview(self.allowed_env, {'auth_token': 'tk-1'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(request_mock.call_args.kwargs['headers']['Authorization'], 'Bearer tk-1')

    def test_preview_request_does_not_double_bearer_prefix(self):
        with patch('test_manager.utils.preview_request.requests.request', return_value=_ok_response()) as request_mock:
            self._preview(self.allowed_env, {'auth_token': 'Bearer tk-2'})

        self.assertEqual(request_mock.call_args.kwargs['headers']['Authorization'], 'Bearer tk-2')

    def test_preview_request_keeps_explicit_auth_header(self):
        with patch('test_manager.utils.preview_request.requests.request', return_value=_ok_response()) as request_mock:
            self._preview(self.allowed_env, {
                'request_headers': {'Cookie': 'sid=explicit'},
                'auth_cookie': 'sid=temp',
            })

        self.assertEqual(request_mock.call_args.kwargs['headers']['Cookie'], 'sid=explicit')

    def test_environment_form_has_debug_checkbox(self):
        response = self.client.get(reverse('environment_create'))
        self.assertContains(response, 'allow_debug_requests')

    def test_environment_form_saves_debug_flag(self):
        response = self.client.post(reverse('environment_create'), {
            'name': '可调试环境',
            'project': self.project.pk,
            'base_url': 'https://api.example.com',
            'variables_json': '{}',
            'allow_debug_requests': 'on',
        })

        self.assertEqual(response.status_code, 302)
        env = Environment.objects.get(name='可调试环境')
        self.assertTrue(env.allow_debug_requests)

    def _preview(self, environment, extra=None):
        payload = {
            'environment': environment.pk,
            'request_method': 'GET',
            'request_url': '/ping',
        }
        payload.update(extra or {})
        return self.client.post(
            reverse('test_case_preview_request'),
            data=json.dumps(payload),
            content_type='application/json',
        )
