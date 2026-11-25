import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import requests
from django.conf import settings


MCP_PROTOCOL_VERSION = '2025-06-18'
MCP_CLIENT_INFO = {
    'name': settings.APP_NAME,
    'version': '1.0.0',
}


class MCPClientError(Exception):
    """MCP 调用错误"""


@dataclass
class MCPCallResult:
    success: bool
    data: Dict[str, Any] = field(default_factory=dict)
    text: str = ''
    markdown: str = ''
    error: str = ''
    duration_ms: int = 0


class MCPHttpClient:
    """MCP Streamable HTTP 客户端。"""

    def __init__(self, server_config):
        self.config = server_config
        self.url = (server_config.service_url or '').strip()
        try:
            timeout = int(server_config.timeout_seconds or 30)
        except (TypeError, ValueError):
            timeout = 30
        self.timeout = max(3, timeout)
        self.session_id: Optional[str] = None
        self.protocol_version: Optional[str] = None
        self._next_id = 1
        if not self.url:
            raise MCPClientError('服务 URL 不能为空')

    def __enter__(self):
        self.initialize()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    def _headers(self) -> Dict[str, str]:
        headers = {
            'Accept': 'application/json, text/event-stream',
            'Content-Type': 'application/json',
        }
        token = (self.config.token or '').strip()
        if token:
            headers['Authorization'] = f'Bearer {token}'
        if self.session_id:
            headers['Mcp-Session-Id'] = self.session_id
        if self.protocol_version:
            headers['MCP-Protocol-Version'] = self.protocol_version
        return headers

    def _post(self, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        try:
            response = requests.post(
                self.url,
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8'),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise MCPClientError(f'MCP HTTP 请求失败：{exc}') from exc

        if response.headers.get('Mcp-Session-Id'):
            self.session_id = response.headers['Mcp-Session-Id']

        if response.status_code == 202:
            return None
        if response.status_code >= 400:
            raise MCPClientError(f'MCP HTTP {response.status_code}: {self._format_response_preview(response)}')

        return self._parse_response(response)

    def _parse_response(self, response: requests.Response) -> Optional[Dict[str, Any]]:
        text = response.text.strip()
        if not text:
            return None

        content_type = response.headers.get('Content-Type', '').lower()
        if 'text/event-stream' in content_type or text.startswith('event:') or text.startswith('data:'):
            return self._parse_sse_response(text)

        try:
            return response.json()
        except ValueError as exc:
            raise MCPClientError(f'MCP 响应不是有效 JSON：{self._format_response_preview(response)}') from exc

    def _format_response_preview(self, response: requests.Response) -> str:
        text = (response.text or '').strip()
        content_type = response.headers.get('Content-Type', '').lower()
        if '<!doctype' in text.lower() or '<html' in text.lower() or 'text/html' in content_type:
            plain_text = ' '.join(
                text.replace('\r', ' ').replace('\n', ' ').replace('\t', ' ').split()
            )
            return f'远程服务返回 HTML，可能 URL 不正确、鉴权失败或服务网关返回错误页。{plain_text[:500]}'
        return text[:1000]

    def _parse_sse_response(self, text: str) -> Optional[Dict[str, Any]]:
        for raw_event in text.replace('\r\n', '\n').split('\n\n'):
            event_data = []
            for line in raw_event.splitlines():
                if line.startswith('data:'):
                    event_data.append(line[5:].strip())
            payload = '\n'.join(event_data).strip()
            if not payload:
                continue
            try:
                message = json.loads(payload)
            except ValueError as exc:
                raise MCPClientError(f'MCP SSE data 不是有效 JSON：{payload[:1000]}') from exc
            if isinstance(message, dict) and ('result' in message or 'error' in message or 'id' in message):
                return message
        return None

    def request(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        request_id = self._next_id
        self._next_id += 1
        payload = {
            'jsonrpc': '2.0',
            'id': request_id,
            'method': method,
        }
        if params is not None:
            payload['params'] = params

        message = self._post(payload)
        if not message:
            return {}
        if isinstance(message, list):
            for item in message:
                if isinstance(item, dict) and item.get('id') == request_id:
                    message = item
                    break
            else:
                raise MCPClientError('MCP 批量响应中没有匹配的请求 ID')

        if message.get('id') not in (request_id, None):
            raise MCPClientError(f'MCP 响应 ID 不匹配：{message.get("id")}')
        if 'error' in message:
            error = message.get('error') or {}
            detail = error.get('message') if isinstance(error, dict) else str(error)
            raise MCPClientError(detail or 'MCP 返回错误')
        return message.get('result') or {}

    def notify(self, method: str, params: Optional[Dict[str, Any]] = None):
        payload = {
            'jsonrpc': '2.0',
            'method': method,
        }
        if params is not None:
            payload['params'] = params
        self._post(payload)

    def initialize(self) -> Dict[str, Any]:
        result = self.request('initialize', {
            'protocolVersion': MCP_PROTOCOL_VERSION,
            'capabilities': {},
            'clientInfo': MCP_CLIENT_INFO,
        })
        self.protocol_version = result.get('protocolVersion') or MCP_PROTOCOL_VERSION
        self.notify('notifications/initialized')
        return result

    def list_tools(self) -> List[Dict[str, Any]]:
        tools: List[Dict[str, Any]] = []
        cursor = None
        while True:
            params = {'cursor': cursor} if cursor else {}
            result = self.request('tools/list', params)
            tools.extend(result.get('tools') or [])
            cursor = result.get('nextCursor')
            if not cursor:
                break
        return tools

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        return self.request('tools/call', {
            'name': name,
            'arguments': arguments or {},
        })

    def close(self):
        if self.session_id:
            try:
                requests.delete(
                    self.url,
                    headers=self._headers(),
                    timeout=min(self.timeout, 10),
                )
            except requests.RequestException:
                pass


def normalize_mcp_markdown_text(text: Any) -> str:
    value = str(text or '')
    value = value.replace('\\r\\n', '\n').replace('\\n', '\n').replace('\\r', '\n').replace('\\t', '\t')
    value = re.sub(r'[\u200b-\u200f\u2028\u2029\ufeff]', '', value)
    return value.strip()


def clean_mcp_text(text: Any) -> str:
    """清洗 MCP text 内容，避免页面展示转义换行和 Markdown 装饰符。"""
    value = normalize_mcp_markdown_text(text)
    value = re.sub(r'```[\w-]*', ' ', value)
    value = re.sub(r'[\r\n\t\f\v]+', ' ', value)
    value = re.sub(r'!\[([^\]]*)\]\([^)]+\)', r'\1', value)
    value = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', value)
    value = re.sub(r'(^|\s)([-+]\s+|\d+\.\s+)', ' ', value)
    value = re.sub(r'[`*_#>~|]+', '', value)
    value = value.replace('\\', '')
    value = re.sub(r'\s+', ' ', value)
    return value.strip()


def parse_mcp_text_json(text: Any) -> Optional[Any]:
    value = normalize_mcp_markdown_text(text)
    if not value:
        return None

    candidates = [value]
    fence = re.search(r'```(?:json)?\s*([\s\S]*?)```', value, re.IGNORECASE)
    if fence:
        candidates.insert(0, fence.group(1).strip())

    bracket = re.search(r'(\[[\s\S]*\]|\{[\s\S]*\})', value)
    if bracket:
        candidates.append(bracket.group(1).strip())

    for candidate in candidates:
        try:
            return json.loads(candidate)
        except (TypeError, ValueError):
            continue
    return None


def extract_snippet_values(value: Any) -> List[str]:
    snippets: List[str] = []
    if isinstance(value, dict):
        snippet = value.get('snippet')
        if snippet not in (None, ''):
            snippets.append(normalize_mcp_markdown_text(snippet))
        for nested in value.values():
            snippets.extend(extract_snippet_values(nested))
    elif isinstance(value, list):
        for item in value:
            snippets.extend(extract_snippet_values(item))
    elif isinstance(value, str):
        parsed = parse_mcp_text_json(value)
        if parsed is not None:
            snippets.extend(extract_snippet_values(parsed))
    return [snippet for snippet in snippets if snippet]


def extract_mcp_response_markdown(response: Dict[str, Any]) -> str:
    """优先展示 snippet；没有 snippet 时只提取 text 内容。"""
    snippets = extract_snippet_values(response)
    if snippets:
        return '\n\n'.join(dict.fromkeys(snippets))

    content = response.get('content')
    parts = []
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get('type') == 'text':
                text = normalize_mcp_markdown_text(item.get('text', ''))
                if text:
                    parts.append(text)
            elif isinstance(item, str) and item.strip():
                parts.append(normalize_mcp_markdown_text(item))
        return '\n\n'.join(parts)
    if isinstance(content, dict) and content.get('type') == 'text':
        return normalize_mcp_markdown_text(content.get('text', ''))
    if isinstance(content, str):
        return normalize_mcp_markdown_text(content)
    if isinstance(response.get('text'), str):
        return normalize_mcp_markdown_text(response.get('text', ''))
    return ''


def extract_mcp_response_text(response: Dict[str, Any]) -> str:
    return clean_mcp_text(extract_mcp_response_markdown(response))


def test_mcp_server(server_config) -> MCPCallResult:
    started = time.perf_counter()
    try:
        with MCPHttpClient(server_config) as client:
            tools = client.list_tools()
        return MCPCallResult(
            success=True,
            data={'tools': tools, 'tool_count': len(tools)},
            text=f'连接成功，发现 {len(tools)} 个工具',
            markdown=f'连接成功，发现 {len(tools)} 个工具',
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except Exception as exc:
        return MCPCallResult(
            success=False,
            error=str(exc),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )


def list_mcp_tools(server_config) -> MCPCallResult:
    started = time.perf_counter()
    try:
        with MCPHttpClient(server_config) as client:
            tools = client.list_tools()
        return MCPCallResult(
            success=True,
            data={'tools': tools},
            text=f'发现 {len(tools)} 个工具',
            markdown=f'发现 {len(tools)} 个工具',
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except Exception as exc:
        return MCPCallResult(
            success=False,
            error=str(exc),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )


def call_mcp_tool(server_config, tool_name: str, arguments: Dict[str, Any]) -> MCPCallResult:
    started = time.perf_counter()
    try:
        with MCPHttpClient(server_config) as client:
            response = client.call_tool(tool_name, arguments)
        is_error = bool(response.get('isError'))
        markdown = extract_mcp_response_markdown(response)
        text = clean_mcp_text(markdown)
        return MCPCallResult(
            success=not is_error,
            data=response,
            text=text,
            markdown=markdown,
            error=text if is_error else '',
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except Exception as exc:
        return MCPCallResult(
            success=False,
            error=str(exc),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
