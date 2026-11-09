from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from generator.forms import MCPToolCallForm
from generator.llm_service import (
    call_deepseek,
    generate_test_cases_with_llm,
    resolve_llm_model,
)
from generator.mcp_service import (
    MCPCallResult,
    MCPHttpClient,
    call_mcp_tool,
    list_mcp_tools,
)
from generator.models import MCPServerConfig, Requirement
from test_manager.model.models import Project


class MCPHttpServiceTests(TestCase):
    def setUp(self):
        self.server = MCPServerConfig(
            name='Remote MCP',
            service_url='https://example.com/mcp',
            token='token-123',
            timeout_seconds=10,
        )

    def _response(self, payload, headers=None, status_code=200):
        response = Mock()
        response.status_code = status_code
        response.headers = headers or {}
        response.text = '' if payload is None else __import__('json').dumps(payload)
        response.json.return_value = payload
        return response

    @patch('generator.mcp_service.requests.post')
    @patch('generator.mcp_service.requests.delete')
    def test_list_tools_uses_service_url_and_token(self, mock_delete, mock_post):
        mock_post.side_effect = [
            self._response({'jsonrpc': '2.0', 'id': 1, 'result': {'protocolVersion': '2025-06-18'}}, {'Mcp-Session-Id': 'sid-1'}),
            self._response(None, status_code=202),
            self._response({'jsonrpc': '2.0', 'id': 2, 'result': {'tools': [{'name': 'search'}]}}),
        ]

        result = list_mcp_tools(self.server)

        self.assertTrue(result.success)
        self.assertEqual(result.data['tools'][0]['name'], 'search')
        self.assertEqual(mock_post.call_args_list[0].args[0], 'https://example.com/mcp')
        headers = mock_post.call_args_list[2].kwargs['headers']
        self.assertEqual(headers['Authorization'], 'Bearer token-123')
        self.assertEqual(headers['Mcp-Session-Id'], 'sid-1')
        self.assertEqual(headers['MCP-Protocol-Version'], '2025-06-18')

    @patch('generator.mcp_service.requests.post')
    @patch('generator.mcp_service.requests.delete')
    def test_call_tool_returns_snippet_text(self, mock_delete, mock_post):
        mock_post.side_effect = [
            self._response({'jsonrpc': '2.0', 'id': 1, 'result': {'protocolVersion': '2025-06-18'}}),
            self._response(None, status_code=202),
            self._response({
                'jsonrpc': '2.0',
                'id': 2,
                'result': {
                    'content': [
                        {
                            'type': 'text',
                            'text': '```json\\n[{"title":"结果1","snippet":"第一段摘要"},{"title":"结果2","snippet":"第二段摘要"}]\\n```',
                        },
                        {'type': 'image', 'data': 'ignored'},
                    ],
                },
            }),
        ]

        result = call_mcp_tool(self.server, 'search', {'keyword': 'EasyTesting'})

        self.assertTrue(result.success)
        self.assertEqual(result.text, '第一段摘要 第二段摘要')
        self.assertEqual(result.markdown, '第一段摘要\n\n第二段摘要')

    @patch('generator.mcp_service.requests.post')
    def test_html_response_is_returned_as_readable_error(self, mock_post):
        response = Mock()
        response.status_code = 200
        response.headers = {'Content-Type': 'text/html'}
        response.text = '<!DOCTYPE html><html><body>404 Not Found</body></html>'
        response.json.side_effect = ValueError('not json')
        mock_post.return_value = response

        result = list_mcp_tools(self.server)

        self.assertFalse(result.success)
        self.assertIn('远程服务返回 HTML', result.error)


class MCPToolCallFormTests(TestCase):
    def test_arguments_json_is_parsed_as_dict(self):
        form = MCPToolCallForm(data={
            'tool_name': 'search',
            'arguments_json': '{"keyword": "EasyTesting"}',
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['arguments_json'], {'keyword': 'EasyTesting'})


class MCPToolCallViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass123')
        self.server = MCPServerConfig.objects.create(
            name='Remote MCP',
            service_url='https://example.com/mcp',
            timeout_seconds=10,
            created_by=self.user,
        )

    @patch('generator.views.call_mcp_tool')
    def test_call_tool_response_includes_markdown_text(self, mock_call_tool):
        mock_call_tool.return_value = MCPCallResult(
            success=True,
            data={'content': [{'type': 'text', 'text': '# 查询结果'}]},
            text='查询结果',
            markdown='# 查询结果',
            duration_ms=12,
        )
        self.client.force_login(self.user)

        response = self.client.post(reverse('mcp_server_call_tool', args=[self.server.id]), {
            'tool_name': 'search',
            'arguments_json': '{"keyword": "EasyTesting"}',
        })

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['message'], '查询结果')
        self.assertEqual(payload['markdown'], '# 查询结果')
        self.assertEqual(payload['data']['content'][0]['text'], '# 查询结果')


class LLMModelServiceTests(TestCase):
    @patch('generator.llm_service.settings.DEEPSEEK_API_KEY', 'sk-test')
    @patch('generator.llm_service.settings.DEEPSEEK_BASE_URL', 'https://api.deepseek.com')
    @patch('generator.llm_service.requests.post')
    def test_call_deepseek_uses_openai_compatible_chat_completion(self, mock_post):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            'choices': [{'message': {'content': '[{"title":"case"}]'}}],
        }
        mock_post.return_value = response

        result = call_deepseek('生成测试用例', model='deepseek-v4-flash')

        self.assertEqual(result, '[{"title":"case"}]')
        self.assertEqual(mock_post.call_args.args[0], 'https://api.deepseek.com/chat/completions')
        kwargs = mock_post.call_args.kwargs
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer sk-test')
        self.assertEqual(kwargs['json']['model'], 'deepseek-v4-flash')
        self.assertEqual(kwargs['json']['messages'][0]['content'], '生成测试用例')

    @patch('generator.llm_service.settings.LLM_DEFAULT_MODEL', 'deepseek-v4-flash')
    def test_resolve_llm_model_uses_configured_default(self):
        model = resolve_llm_model('')

        self.assertEqual(model['provider'], 'deepseek')
        self.assertEqual(model['value'], 'deepseek-v4-flash')


class GenerateCaseModelSelectionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='case-user', password='pass123')
        self.project = Project.objects.create(
            name='LLM Project',
            description='',
            created_by=self.user,
        )
        self.requirement = Requirement.objects.create(
            project=self.project,
            title='登录需求',
            raw_text='用户输入正确账号密码后可以登录系统',
        )

    def test_requirement_detail_shows_model_selector(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('requirement_detail', args=[self.requirement.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="model"')
        self.assertContains(response, 'deepseek-v4-flash')
        self.assertContains(response, 'deepseek-v4-pro')

    @patch('generator.views.generate_test_cases_with_llm')
    def test_generate_cases_passes_selected_model_to_llm(self, mock_generate):
        mock_generate.return_value = [{
            'title': 'DeepSeek 生成用例',
            'preconditions': '',
            'steps': ['打开登录页'],
            'expected_result': '登录成功',
            'priority': 'Medium',
            'category': '功能测试',
        }]
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('generate_cases', args=[self.requirement.id]),
            {'mode': 'llm_only', 'clear': '0', 'model': 'deepseek-v4-flash'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(mock_generate.call_args.kwargs['model'], 'deepseek-v4-flash')
        self.assertTrue(self.requirement.testcase_set.filter(title='DeepSeek 生成用例').exists())


class GenerateCasesMethodTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='method-user', password='pass123')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='Method', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='方法校验', raw_text='用户可以登录',
        )

    def test_get_is_rejected(self):
        response = self.client.get(reverse('generate_cases', args=[self.requirement.id]))
        self.assertEqual(response.status_code, 405)

    @patch('generator.views.generate_test_cases_with_llm', return_value=[])
    def test_post_is_accepted(self, mock_generate):
        response = self.client.post(
            reverse('generate_cases', args=[self.requirement.id]),
            {'mode': 'rule_only', 'clear': '0'},
        )
        self.assertEqual(response.status_code, 302)


class AttachmentSizeLimitTests(TestCase):
    MAX_SIZE = 8

    def setUp(self):
        self.user = User.objects.create_user(username='upload-user', password='pass123')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='Upload', created_by=self.user)

    def test_oversized_requirement_attachment_is_rejected(self):
        upload = SimpleUploadedFile('big.txt', b'x' * 9, content_type='text/plain')
        with patch('generator.views.MAX_ATTACHMENT_SIZE', self.MAX_SIZE, create=True):
            response = self.client.post(
                reverse('requirement_create', args=[self.project.id]),
                {'title': '超大附件', 'attachment': upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Requirement.objects.filter(title='超大附件').exists())

    def test_oversized_parse_attachment_returns_400(self):
        upload = SimpleUploadedFile('big.txt', b'x' * 9, content_type='text/plain')
        with patch('generator.views.MAX_ATTACHMENT_SIZE', self.MAX_SIZE, create=True):
            response = self.client.post(reverse('parse_attachment'), {'attachment': upload})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])


class LlmNormalizationBoundaryTests(TestCase):
    @patch('generator.llm_service.call_llm')
    def test_non_dict_entries_are_skipped(self, mock_call):
        mock_call.return_value = '["bad", {"title": "正常用例"}]'

        cases = generate_test_cases_with_llm('用户登录', [], model='deepseek-v4-flash')

        self.assertEqual([case['title'] for case in cases], ['正常用例'])


class MCPTimeoutBoundaryTests(TestCase):
    def test_non_numeric_timeout_falls_back_to_default(self):
        server = MCPServerConfig(
            name='Bad Timeout',
            service_url='https://example.com/mcp',
            timeout_seconds='abc',
        )

        client = MCPHttpClient(server)

        self.assertEqual(client.timeout, 30)
