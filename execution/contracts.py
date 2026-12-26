"""用例契约：标准 YAML 格式、Schema 校验与导入导出。"""
from typing import Dict, List, Optional, Tuple

import yaml

SCHEMA_VERSION = 'ai-easytesting/v1'
ALLOWED_ACTIONS = {'api_request', 'ui_click', 'ui_fill', 'ui_assert', 'assert', 'wait', 'set_var'}
REQUIRED_FIELDS = ('schemaVersion', 'id', 'title', 'steps')


def validate_contract(data: Dict) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    if not isinstance(data, dict):
        return False, ['契约必须为映射对象']
    for field in REQUIRED_FIELDS:
        if field not in data or data[field] in (None, '', []):
            errors.append(f'缺少必填字段: {field}')
    if data.get('schemaVersion') and data['schemaVersion'] != SCHEMA_VERSION:
        errors.append(f'不支持的 schemaVersion: {data["schemaVersion"]}（期望 {SCHEMA_VERSION}）')

    steps = data.get('steps')
    if steps is not None:
        if not isinstance(steps, list) or not steps:
            errors.append('steps 必须为非空数组')
        else:
            for index, step in enumerate(steps, 1):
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
    ok, errors = validate_contract(data)
    if not ok:
        raise ValueError('契约校验未通过: ' + '; '.join(errors))
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False)


def import_contract(text: str) -> Tuple[Optional[Dict], List[str]]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return None, [f'YAML 解析失败: {exc}']
    ok, errors = validate_contract(data)
    return (data if ok else None), errors
