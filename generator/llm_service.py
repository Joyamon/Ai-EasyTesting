"""
LLM 服务模块
集成通义千问 (Qwen) API，使用 dashscope SDK。
负责调用 LLM 补充规则引擎未覆盖的测试用例。
"""
import json
import re
import logging
from typing import List, Dict, Optional
import requests
from django.conf import settings
from .attachment_parser import truncate_content

logger = logging.getLogger(__name__)

BUILTIN_LLM_MODEL_OPTIONS = [
    {
        'value': 'qwen-plus',
        'label': 'Qwen Plus',
        'provider': 'qwen',
        'model': 'qwen-plus',
    },
    {
        'value': 'qwen-turbo',
        'label': 'Qwen Turbo',
        'provider': 'qwen',
        'model': 'qwen-turbo',
    },
    {
        'value': 'deepseek-v4-flash',
        'label': 'DeepSeek V4 Flash',
        'provider': 'deepseek',
        'model': 'deepseek-v4-flash',
    },
    {
        'value': 'deepseek-v4-pro',
        'label': 'DeepSeek V4 Pro',
        'provider': 'deepseek',
        'model': 'deepseek-v4-pro',
    },
]
_BUILTIN_LLM_MODEL_OPTION_MAP = {item['value']: item for item in BUILTIN_LLM_MODEL_OPTIONS}


def _label_from_model_id(model_id: str) -> str:
    return model_id.replace('-', ' ').replace('_', ' ').title()


def _provider_for_model(model_id: str) -> str:
    if model_id.startswith('deepseek'):
        return 'deepseek'
    return 'qwen'


def _configured_model_options() -> List[Dict]:
    options = [item.copy() for item in BUILTIN_LLM_MODEL_OPTIONS]
    configured_models = [
        getattr(settings, 'QWEN_MODEL', ''),
        getattr(settings, 'DEEPSEEK_MODEL', ''),
        getattr(settings, 'LLM_DEFAULT_MODEL', ''),
    ]
    existing = {item['value'] for item in options}
    for model_id in configured_models:
        model_id = (model_id or '').strip()
        if not model_id or model_id in existing:
            continue
        provider = _provider_for_model(model_id)
        options.append({
            'value': model_id,
            'label': _label_from_model_id(model_id),
            'provider': provider,
            'model': model_id,
        })
        existing.add(model_id)
    return options


def get_llm_model_options() -> List[Dict]:
    """Return configured model choices for the generation UI."""
    return _configured_model_options()


def resolve_llm_model(value: str = '') -> Dict:
    """Resolve a submitted model value to a known provider/model pair."""
    options = get_llm_model_options()
    model_option_map = {item['value']: item for item in options}
    requested = (value or '').strip()
    if requested in model_option_map:
        return model_option_map[requested]

    default_model = (
        getattr(settings, 'LLM_DEFAULT_MODEL', '')
        or getattr(settings, 'QWEN_MODEL', '')
        or 'qwen-plus'
    )
    if default_model in model_option_map:
        return model_option_map[default_model]
    return model_option_map.get('qwen-plus') or options[0]


def _extract_json_from_text(text: str) -> Optional[List[Dict]]:
    """
    从 LLM 返回的文本中提取 JSON 列表。
    处理 LLM 可能返回的 markdown 代码块、前缀文字等非标准格式。
    """
    # 尝试提取 ```json ... ``` 块
    match = re.search(r'```(?:json)?\s*([\s\S]*?)```', text, re.IGNORECASE)
    if match:
        text = match.group(1).strip()

    # 尝试提取第一个 [ ... ] 块
    match = re.search(r'(\[[\s\S]*\])', text)
    if match:
        text = match.group(1).strip()

    try:
        data = json.loads(text)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            # 有时 LLM 返回 {"test_cases": [...]}
            for key in ('test_cases', 'cases', 'testcases', 'data'):
                if key in data and isinstance(data[key], list):
                    return data[key]
    except (json.JSONDecodeError, ValueError):
        pass
    return None


def _normalize_case(raw: Dict) -> Optional[Dict]:
    """
    将 LLM 返回的用例字段归一化，映射到 TestCase 模型字段。
    """
    if not isinstance(raw, dict):
        return None

    # 字段别名映射
    title = (raw.get('title') or raw.get('用例标题') or raw.get('标题') or '').strip()
    if not title:
        return None

    preconditions = (
        raw.get('preconditions') or raw.get('前置条件') or raw.get('前提条件') or ''
    ).strip()

    steps = raw.get('steps') or raw.get('测试步骤') or raw.get('步骤') or []
    if isinstance(steps, str):
        steps = [s.strip() for s in re.split(r'\n|；|;|\d+\.', steps) if s.strip()]

    expected_result = (
        raw.get('expected_result') or raw.get('预期结果') or raw.get('期望结果') or ''
    ).strip()
    if not expected_result:
        expected_result = '功能正常，无报错'

    # 优先级归一化
    priority_raw = str(raw.get('priority') or raw.get('优先级') or 'Medium').strip()
    priority_map = {
        'high': 'High', '高': 'High', 'p0': 'High', 'p1': 'High',
        'medium': 'Medium', '中': 'Medium', 'p2': 'Medium',
        'low': 'Low', '低': 'Low', 'p3': 'Low',
    }
    priority = priority_map.get(priority_raw.lower(), 'Medium')

    # 类别归一化
    category_raw = str(raw.get('category') or raw.get('类别') or raw.get('用例类型') or '功能测试').strip()
    valid_categories = {'功能测试', '边界值', '异常测试', '格式校验', '权限测试', '性能测试', '其他'}
    category = category_raw if category_raw in valid_categories else '功能测试'

    return {
        'title': title,
        'preconditions': preconditions,
        'steps': steps if isinstance(steps, list) else [str(steps)],
        'expected_result': expected_result,
        'priority': priority,
        'category': category,
    }


def call_qwen(prompt: str, model: str = '') -> str:
    """
    调用通义千问 API，返回文本响应。
    """
    try:
        from dashscope import Generation
        api_key = getattr(settings, 'DASHSCOPE_API_KEY', None)
        if not api_key or api_key.startswith('sk-your'):
            raise ValueError('DASHSCOPE_API_KEY 未配置，请在 settings.py 中设置有效的 API Key')

        model_name = model or getattr(settings, 'QWEN_MODEL', 'qwen-plus') or 'qwen-plus'
        response = Generation.call(
            model=model_name,
            messages=[{'role': 'user', 'content': prompt}],
            api_key=api_key,
            result_format='message',
        )
        if response.status_code == 200:
            return response.output.choices[0]['message']['content']
        else:
            logger.error('Qwen API 错误: %s %s', response.status_code, response.message)
            return ''
    except ImportError:
        logger.error('dashscope 未安装，请执行 pip install dashscope')
        return ''
    except Exception as e:
        logger.error('call_qwen 异常 [%s]: %s', type(e).__name__, e, exc_info=True)
        return ''


def call_deepseek(prompt: str, model: str = '') -> str:
    """
    调用 DeepSeek OpenAI-compatible Chat Completions API，返回文本响应。
    """
    api_key = getattr(settings, 'DEEPSEEK_API_KEY', None)
    if not api_key or api_key.startswith('sk-your'):
        logger.error('DEEPSEEK_API_KEY 未配置，请在 .env 中设置有效的 API Key')
        return ''

    base_url = (getattr(settings, 'DEEPSEEK_BASE_URL', '') or 'https://api.deepseek.com').rstrip('/')
    model_name = model or getattr(settings, 'DEEPSEEK_MODEL', 'deepseek-v4-flash') or 'deepseek-v4-flash'
    url = f'{base_url}/chat/completions'

    try:
        response = requests.post(
            url,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            json={
                'model': model_name,
                'messages': [{'role': 'user', 'content': prompt}],
                'temperature': 0.2,
                'stream': False,
            },
            timeout=120,
        )
        if response.status_code >= 400:
            logger.error('DeepSeek API 错误: %s %s', response.status_code, response.text[:500])
            return ''

        data = response.json()
        choices = data.get('choices') or []
        if not choices:
            logger.error('DeepSeek API 返回 choices 为空: %s', data)
            return ''
        return (choices[0].get('message') or {}).get('content', '') or ''
    except requests.RequestException as e:
        logger.error('call_deepseek 请求异常 [%s]: %s', type(e).__name__, e, exc_info=True)
        return ''
    except (ValueError, KeyError, TypeError) as e:
        logger.error('call_deepseek 响应解析异常 [%s]: %s', type(e).__name__, e, exc_info=True)
        return ''


def call_llm(prompt: str, model_value: str = '') -> str:
    model_config = resolve_llm_model(model_value)
    provider = model_config['provider']
    model_name = model_config['model']
    if provider == 'deepseek':
        return call_deepseek(prompt, model=model_name)
    return call_qwen(prompt, model=model_name)


def generate_test_cases_with_llm(
    raw_text: str,
    rule_cases: List[Dict],
    attachment_text: str = '',
    model: str = '',
) -> List[Dict]:
    """
    调用 LLM 补充测试用例。
    - 支持同时传入文本描述和附件解析内容（两者会拼接供 LLM 分析）
    - 将规则引擎已生成的用例标题传入，避免重复
    - 返回 TestCase 模型兼容的 dict 列表
    """
    # 构建需求上下文：文本描述 + 附件内容
    requirement_parts = []
    if raw_text.strip():
        requirement_parts.append(f'【文本描述】\n{raw_text.strip()}')
    if attachment_text.strip():
        truncated = truncate_content(attachment_text.strip(), max_chars=6000)
        requirement_parts.append(f'【附件内容】\n{truncated}')

    if not requirement_parts:
        logger.warning('需求内容为空，跳过 LLM 生成步骤')
        return []

    requirement_context = '\n\n'.join(requirement_parts)

    existing_titles = [c.get('title', '') for c in rule_cases]
    existing_titles_str = '\n'.join(f'- {t}' for t in existing_titles) if existing_titles else '（暂无）'

    prompt = f"""你是一位资深软件测试工程师，精通黑盒测试、等价类划分、边界值分析等方法。

请根据以下需求描述，生成补充的功能测试用例。

【需求描述】
{requirement_context}

【规则引擎已生成的用例（请勿重复以下标题）】
{existing_titles_str}

【要求】
1. 生成 5~10 条测试用例，覆盖：正常流程、异常流程、边界场景、权限场景（如适用）
2. 侧重规则引擎未覆盖的场景（如业务逻辑、跨功能交互等）
3. 输出格式：严格按照 JSON 数组，每个对象包含以下字段：
   - title（字符串，用例标题）
   - preconditions（字符串，前置条件）
   - steps（字符串数组，每步操作）
   - expected_result（字符串，预期结果）
   - priority（枚举：High / Medium / Low）
   - category（枚举：功能测试 / 边界值 / 异常测试 / 格式校验 / 权限测试 / 其他）

请直接输出 JSON 数组，不要包含任何解释文字。
"""

    model_config = resolve_llm_model(model)
    resp_text = call_llm(prompt, model_config['value'])
    if not resp_text:
        logger.warning('LLM 返回空响应，跳过 LLM 生成步骤')
        return []

    raw_cases = _extract_json_from_text(resp_text)
    if raw_cases is None:
        logger.warning('LLM 返回内容无法解析为 JSON：%s', resp_text[:300])
        return []

    result = []
    for raw in raw_cases:
        normalized = _normalize_case(raw)
        if normalized:
            result.append(normalized)

    logger.info('LLM 生成用例数量：%d，模型：%s', len(result), model_config['value'])
    return result


def generate_test_cases_from_attachment(attachment_text: str, model: str = '') -> List[Dict]:
    """
    仅从附件内容生成测试用例（无规则引擎基础用例）。
    用于快速从附件直接生成，不依赖文本描述。
    """
    return generate_test_cases_with_llm('', [], attachment_text=attachment_text, model=model)
