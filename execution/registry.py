"""插件化执行器注册表：api 确定性执行（离线快照/实时/混合）；UI/单测/压测可插拔接入。"""
from typing import Dict
from urllib.parse import urljoin

import requests
from django.conf import settings
from jsonpath_ng import parse as jsonpath_parse

from .base import BaseExecutor
from .mocks import get_registry


class ApiRequestExecutor(BaseExecutor):
    def execute(self, step, variables, base_url='', timeout=10.0, headers=None, session=None):
        url = step['url']
        if base_url and not url.startswith(('http://', 'https://')):
            url = urljoin(base_url.rstrip('/') + '/', url.lstrip('/'))
        method = str(step.get('method') or 'GET').upper()
        req_headers = dict(headers or {})
        req_headers.update(step.get('headers') or {})
        conf = settings.AIQA['REPLAY']
        mode = str(conf.get('MODE', 'live')).strip().lower()
        if mode not in ('live', 'mock', 'hybrid'):
            return {'name': step.get('name') or 'api_request', 'status': 'unknown',
                    'http': {'method': method, 'url': url, 'mock': mode != 'live'},
                    'error': f'非法回放模式 {mode}，已拒绝联网执行'}
        registry = get_registry()
        params = step.get('params')
        resp = (registry.lookup(method, url, step.get('body'), params)
                if mode in ('mock', 'hybrid') else None)
        mock_hit = resp is not None

        if resp is not None:
            pass
        elif mode == 'mock':
            return {'name': step.get('name') or 'api_request', 'status': 'unknown',
                    'http': {'method': method, 'url': url, 'mock': True,
                             'fingerprint': registry.fingerprint(method, url, step.get('body'), params)},
                    'error': '离线快照未命中，mock 模式禁止联网回放'}
        else:
            try:
                resp = requests.request(method, url, headers=req_headers,
                                        json=step.get('body'), params=params, timeout=timeout)
            except requests.RequestException as exc:
                return {'name': step.get('name') or 'api_request', 'status': 'failed',
                        'http': {'method': method, 'url': url, 'error': str(exc)}, 'error': str(exc)}
            if mode == 'hybrid' and registry.auto_record and 200 <= resp.status_code < 400:
                registry.record(method, url, resp.status_code, resp.text,
                                request_body=step.get('body'), params=params,
                                headers=dict(resp.headers))

        passed, reason = self._check_expect(resp, step.get('expect') or {})
        evidence = {
            'name': step.get('name') or 'api_request',
            'status': 'passed' if passed else 'failed',
            'http': {'method': method, 'url': url, 'status': resp.status_code,
                     'mock': mock_hit, 'body_preview': resp.text[:2048]},
        }
        if not passed:
            evidence['error'] = reason
        if passed:
            for var_name, path in (step.get('extract') or {}).items():
                try:
                    matches = jsonpath_parse(path).find(resp.json())
                    if matches:
                        variables[var_name] = matches[0].value
                except (ValueError, IndexError):
                    pass
        return evidence

    @staticmethod
    def _check_expect(resp, expect: Dict):
        expected_status = expect.get('status_code')
        if expected_status is not None and resp.status_code != int(expected_status):
            return False, f'期望状态码 {expected_status}，实际 {resp.status_code}'
        if expect.get('json_path') or expect.get('contains'):
            try:
                body = resp.json()
            except ValueError:
                return False, '响应不是合法 JSON，无法断言'
            if expect.get('json_path') and not jsonpath_parse(expect['json_path']).find(body):
                return False, f"JSONPath 未命中: {expect['json_path']}"
            if expect.get('contains') and expect['contains'] not in str(body):
                return False, f"响应不包含: {expect['contains']}"
        return True, ''


class AssertExecutor(BaseExecutor):
    def execute(self, step, variables, base_url='', timeout=10.0, headers=None, session=None):
        expected = step.get('expected') or ''
        actual = variables.get(step.get('variable', ''), '') if step.get('variable') else ''
        passed = (not step.get('variable')) or (str(actual) == str(expected))
        return {
            'name': step.get('name') or 'assert',
            'status': 'passed' if passed else 'failed',
            'state': {'expected': expected, 'actual': actual, 'variables': dict(variables)},
            **({'error': f'断言失败: 期望 {expected}，实际 {actual}'} if not passed else {}),
        }


class SetVarExecutor(BaseExecutor):
    def execute(self, step, variables, base_url='', timeout=10.0, headers=None, session=None):
        variables[step.get('name', 'var')] = step.get('value')
        return {'name': step.get('name') or 'set_var', 'status': 'passed',
                'state': {'variables': dict(variables)}}


class UnsupportedExecutor(BaseExecutor):
    """未接入对应执行器的动作明确返回 unknown，绝不静默判通过。"""

    def execute(self, step, variables, base_url='', timeout=10.0, headers=None, session=None):
        action = step.get('action')
        return {'name': step.get('name') or action, 'status': 'unknown',
                'error': f'动作 {action} 需接入对应执行器（Playwright / 单测 / 压测），当前未执行'}


EXECUTORS: Dict[str, BaseExecutor] = {
    'api_request': ApiRequestExecutor(),
    'assert': AssertExecutor(),
    'set_var': SetVarExecutor(),
}

from .ui_executor import PlaywrightExecutor, UI_ACTIONS  # noqa: E402 — BaseExecutor 已迁至 base.py，无循环导入

for _ui_action in UI_ACTIONS:
    EXECUTORS[_ui_action] = PlaywrightExecutor()
UNSUPPORTED_ACTIONS = set()


def register_executor(action: str, executor: BaseExecutor):
    EXECUTORS[action] = executor


def get_executor(action: str) -> BaseExecutor:
    return EXECUTORS.get(action, UnsupportedExecutor())
