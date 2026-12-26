"""用例契约：标准 YAML 格式、Schema 校验、导入导出与 CI 零 LLM 确定性回放。"""
import json
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin

import requests
import yaml
from jsonpath_ng import parse as jsonpath_parse

from .evidence import EvidenceCollector, VERDICT_PASS, VERDICT_UNKNOWN

SCHEMA_VERSION = 'ai-easytesting/v1'
ALLOWED_ACTIONS = {
    'api_request', 'ui_click', 'ui_fill', 'ui_assert', 'assert', 'wait', 'set_var',
}
REQUIRED_TOP_FIELDS = ('schemaVersion', 'id', 'title', 'steps')


def validate_contract(data: Dict) -> Tuple[bool, List[str]]:
    """校验契约结构，返回 (是否合法, 错误列表)。"""
    errors: List[str] = []
    if not isinstance(data, dict):
        return False, ['契约必须为映射对象']

    for field in REQUIRED_TOP_FIELDS:
        if field not in data or data[field] in (None, '', []):
            errors.append(f'缺少必填字段: {field}')

    if data.get('schemaVersion') and data['schemaVersion'] != SCHEMA_VERSION:
        errors.append(f'不支持的 schemaVersion: {data["schemaVersion"]}（期望 {SCHEMA_VERSION}）')

    steps = data.get('steps')
    if steps is not None:
        if not isinstance(steps, list) or not steps:
            errors.append('steps 必须为非空数组')
        else:
            for index, step in enumerate(steps, start=1):
                if not isinstance(step, dict):
                    errors.append(f'steps[{index}] 必须为对象')
                    continue
                action = step.get('action')
                if not action:
                    errors.append(f'steps[{index}] 缺少 action')
                elif action not in ALLOWED_ACTIONS:
                    errors.append(f'steps[{index}] 未知 action: {action}')
                if action == 'api_request' and not step.get('url'):
                    errors.append(f'steps[{index}] api_request 缺少 url')

    return len(errors) == 0, errors


def export_contract(data: Dict) -> str:
    """导出为可入 Git 的确定性 YAML 文本。"""
    ok, errors = validate_contract(data)
    if not ok:
        raise ValueError('契约校验未通过: ' + '; '.join(errors))
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False)


def import_contract(text: str) -> Tuple[Optional[Dict], List[str]]:
    """解析 YAML 契约文本并校验。"""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return None, [f'YAML 解析失败: {exc}']
    ok, errors = validate_contract(data)
    return (data if ok else None), errors


def _check_expect(response: requests.Response, expect: Dict) -> Tuple[bool, str]:
    """对 HTTP 响应执行确定性断言。"""
    if not expect:
        return True, ''

    expected_status = expect.get('status_code')
    if expected_status is not None and response.status_code != int(expected_status):
        return False, f'期望状态码 {expected_status}，实际 {response.status_code}'

    body = None
    json_path = expect.get('json_path')
    contains = expect.get('contains')
    if json_path or contains:
        try:
            body = response.json()
        except ValueError:
            return False, '响应不是合法 JSON，无法执行断言'

        if json_path:
            matches = jsonpath_parse(json_path).find(body)
            if not matches:
                return False, f'JSONPath 未命中: {json_path}'
        if contains:
            text = json.dumps(body, ensure_ascii=False)
            if contains not in text:
                return False, f'响应不包含: {contains}'
    return True, ''


def replay_contract(
    contract: Dict,
    base_url: str = '',
    timeout: float = 10.0,
    headers: Optional[Dict] = None,
) -> Dict:
    """CI 确定性回放：零 LLM 调用，仅执行结构化步骤与断言。"""
    ok, errors = validate_contract(contract)
    if not ok:
        return {
            'verdict': VERDICT_UNKNOWN,
            'reasons': errors,
            'steps': [],
            'llm_calls': 0,
            'completeness': 0.0,
        }

    evidence_steps: List[Dict] = []
    variables: Dict = {}

    for step in contract['steps']:
        action = step['action']
        name = step.get('name') or action

        if action == 'set_var':
            variables[step['name']] = step.get('value')
            evidence_steps.append({'name': name, 'status': 'passed', 'state': {'vars': dict(variables)}})
            continue

        if action == 'api_request':
            url = step['url']
            if base_url and not url.startswith(('http://', 'https://')):
                url = urljoin(base_url.rstrip('/') + '/', url.lstrip('/'))
            method = str(step.get('method') or 'GET').upper()
            req_headers = dict(headers or {})
            req_headers.update(step.get('headers') or {})
            try:
                resp = requests.request(
                    method, url, headers=req_headers,
                    json=step.get('body'), params=step.get('params'), timeout=timeout,
                )
                passed, reason = _check_expect(resp, step.get('expect') or {})
                evidence = {
                    'status': 'passed' if passed else 'failed',
                    'http': {
                        'method': method, 'url': url, 'status': resp.status_code,
                        'body_preview': resp.text[:2048],
                    },
                }
                if not passed:
                    evidence['error'] = reason
                evidence_steps.append({'name': name, **evidence})
                if passed:
                    for var_name, path in (step.get('extract') or {}).items():
                        try:
                            matches = jsonpath_parse(path).find(resp.json())
                            if matches:
                                variables[var_name] = matches[0].value
                        except (ValueError, IndexError):
                            pass
            except requests.RequestException as exc:
                evidence_steps.append({
                    'name': name, 'status': 'failed',
                    'http': {'method': method, 'url': url, 'error': str(exc)},
                    'error': str(exc),
                })
            continue

        # UI 与未纳入确定性回放器的动作明确标记 unknown，绝不静默判通过
        evidence_steps.append({
            'name': name,
            'status': 'unknown',
            'error': f'动作 {action} 需要对应执行器（Playwright / 断言器），当前回放器未执行',
        })

    collector = EvidenceCollector(evidence_steps, require_evidence=True)
    verdict, reasons = collector.evaluate()
    return {
        'verdict': verdict,
        'reasons': reasons,
        'steps': evidence_steps,
        'variables': variables,
        'llm_calls': 0,
        'completeness': collector.completeness,
    }


def contract_from_generator_case(case) -> Dict:
    """把 generator.TestCase 转为待审契约草案。"""
    return {
        'schemaVersion': SCHEMA_VERSION,
        'id': f'GEN-{case.id}',
        'title': case.title,
        'priority': case.priority,
        'source': 'ai_generated',
        'status': 'draft',
        'traceability': {'requirement_id': case.requirement_id},
        'preconditions': case.preconditions,
        'steps': [
            {'action': 'assert', 'name': '人工步骤', 'description': str(step),
             'expected': case.expected_result}
            for step in (case.steps or [])
        ] or [{'action': 'assert', 'name': '预期结果', 'expected': case.expected_result}],
    }
