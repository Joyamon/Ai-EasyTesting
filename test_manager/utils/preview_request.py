"""试运行：按执行器语义向指定环境发送一次预览请求。"""

import json
import time

import requests

from test_manager.utils.httprunner_executor import prepare_request_kwargs, replace_variables

PREVIEW_TIMEOUT = 15
MAX_BODY_BYTES = 512 * 1024


def build_preview_url(base_url, request_url, variables=None):
    """相对路径拼 base_url；绝对 URL 原样使用。"""
    request_url = replace_variables(request_url or '', variables or {})
    if request_url.startswith(('http://', 'https://')):
        return request_url
    return f"{(base_url or '').rstrip('/')}/{request_url.lstrip('/')}"


def _environment_variables(environment):
    env_vars = getattr(environment, 'variables', None) or {}
    if isinstance(env_vars, str):
        try:
            env_vars = json.loads(env_vars)
        except json.JSONDecodeError:
            env_vars = {}
    return dict(env_vars) if isinstance(env_vars, dict) else {}


def merge_temp_auth_headers(headers, cookie=None, token=None):
    """合并本次试运行的临时鉴权；已显式填写的请求头优先。"""
    merged = dict(headers or {})
    existing = {key.lower() for key in merged}
    cookie = (cookie or '').strip()
    token = (token or '').strip()
    if cookie and 'cookie' not in existing:
        merged['Cookie'] = cookie
    if token and 'authorization' not in existing:
        lowered = token.lower()
        if lowered.startswith('bearer ') or lowered.startswith('basic '):
            merged['Authorization'] = token
        else:
            merged['Authorization'] = f'Bearer {token}'
    return merged


def perform_preview_request(environment, method, request_url, headers=None,
                            body=None, body_format='json'):
    """发送预览请求，返回状态码、响应头、响应体与耗时。"""
    variables = _environment_variables(environment)
    kwargs, _, _ = prepare_request_kwargs(
        method,
        headers or {},
        body,
        body_format or 'json',
        variables,
        timeout=PREVIEW_TIMEOUT,
    )
    url = build_preview_url(environment.base_url, request_url, variables)

    started = time.time()
    response = requests.request(method=method, url=url, **kwargs)
    elapsed_ms = int((time.time() - started) * 1000)

    content = response.content or b''
    truncated = len(content) > MAX_BODY_BYTES
    text = content[:MAX_BODY_BYTES].decode(response.encoding or 'utf-8', errors='replace')
    try:
        body_value = response.json()
    except ValueError:
        body_value = text

    return {
        'status_code': response.status_code,
        'headers': dict(response.headers),
        'body': body_value,
        'elapsed_ms': elapsed_ms,
        'size': len(content),
        'truncated': truncated,
    }
