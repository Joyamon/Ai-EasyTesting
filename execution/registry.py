"""插件化执行器注册表：api 确定性执行；UI/单测/压测执行器可插拔接入。"""
from typing import Dict
from urllib.parse import urljoin

import requests
from jsonpath_ng import parse as jsonpath_parse


class BaseExecutor:
    def execute(self, step: Dict, variables: Dict, base_url: str = '',
                timeout: float = 10.0, headers: Dict = None) -> Dict:
        raise NotImplementedError


class ApiRequestExecutor(BaseExecutor):
    def execute(self, step, variables, base_url='', timeout=10.0, headers=None):
        url = step['url']
        if base_url and not url.startswith(('http://', 'https://')):
            url = urljoin(base_url.rstrip('/') + '/', url.lstrip('/'))
        method = str(step.get('method') or 'GET').upper()
        req_headers = dict(headers or {})
        req_headers.update(step.get('headers') or {})
        try:
            resp = requests.request(method, url, headers=req_headers,
                                    json=step.get('body'), params=step.get('params'), timeout=timeout)
        except requests.RequestException as exc:
            return {'name': step.get('name') or 'api_request', 'status': 'failed',
                    'http': {'method': method, 'url': url, 'error': str(exc)}, 'error': str(exc)}

        passed, reason = self._check_expect(resp, step.get('expect') or {})
        evidence = {
            'name': step.get('name') or 'api_request',
            'status': 'passed' if passed else 'failed',
            'http': {'method': method, 'url': url, 'status': resp.status_code,
                     'body_preview': resp.text[:2048]},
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
    def execute(self, step, variables, base_url='', timeout=10.0, headers=None):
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
    def execute(self, step, variables, base_url='', timeout=10.0, headers=None):
        variables[step.get('name', 'var')] = step.get('value')
        return {'name': step.get('name') or 'set_var', 'status': 'passed',
                'state': {'variables': dict(variables)}}


class UnsupportedExecutor(BaseExecutor):
    """未接入对应执行器的动作明确返回 unknown，绝不静默判通过。"""

    def execute(self, step, variables, base_url='', timeout=10.0, headers=None):
        action = step.get('action')
        return {'name': step.get('name') or action, 'status': 'unknown',
                'error': f'动作 {action} 需接入对应执行器（Playwright / 单测 / 压测），当前未执行'}


EXECUTORS: Dict[str, BaseExecutor] = {
    'api_request': ApiRequestExecutor(),
    'assert': AssertExecutor(),
    'set_var': SetVarExecutor(),
}
UNSUPPORTED_ACTIONS = {'ui_click', 'ui_fill', 'ui_assert', 'wait'}


def register_executor(action: str, executor: BaseExecutor):
    EXECUTORS[action] = executor


def get_executor(action: str) -> BaseExecutor:
    return EXECUTORS.get(action, UnsupportedExecutor())
