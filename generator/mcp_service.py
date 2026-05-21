import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import requests


MCP_PROTOCOL_VERSION = '2025-06-18'
MCP_CLIENT_INFO = {
    'name': 'EasyTesting',
    'version': '1.0.0',
}


class MCPClientError(Exception):
    """MCP 调用错误"""


@dataclass
class MCPCallResult:
    success: bool
    data: Dict[str, Any] = field(default_factory=dict)
    text: str = ''
    error: str = ''
    duration_ms: int = 0


class MCPHttpClient:
    """MCP Streamable HTTP 客户端。"""

    def __init__(self, server_config):
        self.config = server_config
        self.url = (server_config.service_url or '').strip()
        self.timeout = max(3, int(server_config.timeout_seconds or 30))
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


def extract_mcp_response_text(response: Dict[str, Any]) -> str:
    content = response.get('content')
    if isinstance(content, list):
        parts = []
        for item in content:
            if not isinstance(item, dict):
                parts.append(str(item))
                continue
            if item.get('type') == 'text':
                parts.append(str(item.get('text', '')))
            else:
                parts.append(json.dumps(item, ensure_ascii=False, indent=2))
        return '\n'.join(part for part in parts if part)
    if content:
        return json.dumps(content, ensure_ascii=False, indent=2)
    return json.dumps(response, ensure_ascii=False, indent=2)


def test_mcp_server(server_config) -> MCPCallResult:
    started = time.perf_counter()
    try:
        with MCPHttpClient(server_config) as client:
            tools = client.list_tools()
        return MCPCallResult(
            success=True,
            data={'tools': tools, 'tool_count': len(tools)},
            text=f'连接成功，发现 {len(tools)} 个工具',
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
        return MCPCallResult(
            success=not is_error,
            data=response,
            text=extract_mcp_response_text(response),
            error=extract_mcp_response_text(response) if is_error else '',
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except Exception as exc:
        return MCPCallResult(
            success=False,
            error=str(exc),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
