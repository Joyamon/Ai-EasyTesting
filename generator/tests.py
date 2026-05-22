from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from generator.forms import MCPToolCallForm
from generator.mcp_service import MCPCallResult, call_mcp_tool, list_mcp_tools
from generator.models import MCPServerConfig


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
