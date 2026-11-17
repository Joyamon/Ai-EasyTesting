"""AI 补全：根据请求信息（可选响应样例）生成断言与提取参数。"""

import json
import re

from generator.llm_service import call_llm, resolve_llm_model

MAX_RESPONSE_SAMPLE = 4000
_NAME_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


class AIFillUnavailable(Exception):
    """没有可用的大模型配置。"""


class AIFillError(Exception):
    """模型调用或返回内容解析失败。"""


def _pick_rule(item):
    if not isinstance(item, dict):
        return None
    validators = [key for key in ('eq', 'contains') if key in item]
    if len(validators) != 1:
        return None
    validator = validators[0]
    pair = item[validator]
    if not isinstance(pair, (list, tuple)) or len(pair) != 2:
        return None
    path, expected = pair
    if not isinstance(path, str):
        return None
    if path != 'status_code' and not path.startswith('$.'):
        return None
    return {validator: [path, expected]}


def _pick_extract(item):
    if not isinstance(item, dict):
        return None
    name = item.get('name')
    path = item.get('path')
    if not isinstance(name, str) or not _NAME_RE.match(name):
        return None
    if not isinstance(path, str) or not path.startswith('$'):
        return None
    return {'name': name, 'path': path}


def validate_results(data):
    """过滤模型输出，返回 (rules, extracts, dropped)。"""
    if not isinstance(data, dict):
        return [], [], 0

    rules = []
    extracts = []
    dropped = 0

    raw_rules = data.get('validation_rules')
    if isinstance(raw_rules, list):
        for item in raw_rules:
            rule = _pick_rule(item)
            if rule is None:
                dropped += 1
            else:
                rules.append(rule)

    raw_extracts = data.get('extract_params')
    if isinstance(raw_extracts, list):
        for item in raw_extracts:
            extract = _pick_extract(item)
            if extract is None:
                dropped += 1
            else:
                extracts.append(extract)

    return rules, extracts, dropped


def _extract_json_object(text):
    match = re.search(r'```(?:json)?\s*([\s\S]*?)```', text, re.IGNORECASE)
    if match:
        text = match.group(1).strip()
    match = re.search(r'\{[\s\S]*\}', text)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except (json.JSONDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _build_prompt(payload, response_sample):
    parts = [
        '你是 API 测试断言助手。根据下面的请求信息生成断言与参数提取。',
        '',
        '【请求信息】',
        f"方法：{payload.get('request_method', 'GET')}",
        f"URL：{payload.get('request_url', '')}",
        f"请求头：{json.dumps(payload.get('request_headers') or {}, ensure_ascii=False)}",
        f"请求体：{json.dumps(payload.get('request_body'), ensure_ascii=False)}",
    ]
    if response_sample:
        parts.extend(['', '【响应样例】', response_sample[:MAX_RESPONSE_SAMPLE]])
    parts.extend([
        '',
        '【输出要求】只输出一个 JSON 对象，不要输出解释文字：',
        '{"validation_rules": [{"eq": ["$.data.id", 1]}, {"contains": ["$.data.msg", "ok"]}],',
        ' "extract_params": [{"name": "token", "path": "$.data.token"}],',
        ' "description": "一句话描述该接口"}',
        '规则限制：路径只能是 status_code 或以 $. 开头的 JSONPath；提取变量名以字母或下划线开头；',
        '不要编造请求或响应中不存在的字段；没有可断言内容时返回空数组。',
    ])
    return '\n'.join(parts)


def generate_assertions(payload, response_sample=''):
    """调用大模型生成断言/提取，返回 {validation_rules, extract_params, description, dropped}。"""
    if resolve_llm_model('') is None:
        raise AIFillUnavailable('未配置可用的大模型，请先在 AI 模型配置中设置')

    prompt = _build_prompt(payload, (response_sample or '').strip())
    text = call_llm(prompt)
    if not text or not text.strip():
        raise AIFillError('模型调用失败，请检查模型配置或稍后重试')

    data = _extract_json_object(text)
    if data is None:
        raise AIFillError('模型返回内容不是合法 JSON')

    rules, extracts, dropped = validate_results(data)
    description = data.get('description')
    if not isinstance(description, str):
        description = ''

    return {
        'validation_rules': rules,
        'extract_params': extracts,
        'description': description.strip(),
        'dropped': dropped,
    }
