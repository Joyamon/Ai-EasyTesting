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
from .attachment_parser import truncate_content
from .models import LLMConfig

logger = logging.getLogger(__name__)


def get_llm_model_options() -> List[Dict]:
    """Return configured model choices for the generation UI (DB-driven)."""
    options = []
    for config in LLMConfig.objects.filter(is_active=True).order_by('id'):
        for model_name in config.models:
            model_name = str(model_name or '').strip()
            if not model_name:
                continue
            options.append({
                'value': f'{config.id}:{model_name}',
                'label': f'{config.name} · {model_name}',
                'provider': config.provider,
                'model': model_name,
                'config_id': config.id,
            })
    return options


def resolve_llm_model(value: str = '') -> Optional[Dict]:
    """Resolve a submitted model value; fall back to default config; None if unavailable."""
    options = get_llm_model_options()
    by_value = {item['value']: item for item in options}
    requested = (value or '').strip()
    if requested in by_value:
        return by_value[requested]

    default_config = (
        LLMConfig.objects.filter(is_active=True, is_default=True).order_by('id').first()
        or LLMConfig.objects.filter(is_active=True).order_by('id').first()
    )
    if default_config is None or not default_config.models:
        return None
    return by_value.get(f'{default_config.id}:{default_config.models[0]}')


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
    priority_raw = str(raw.get('priority') or raw.get('优先级') or 'P2').strip()
    priority_map = {
        'p0': 'P0', 'p1': 'P1', 'p2': 'P2', 'p3': 'P3', 'p4': 'P4',
        'high': 'P1', '高': 'P1',
        'medium': 'P2', '中': 'P2',
        'low': 'P3', '低': 'P3',
    }
    priority = priority_map.get(priority_raw.lower(), 'P2')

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


def call_qwen(prompt: str, api_key: str = '', model: str = '') -> str:
    """
    调用通义千问 API，返回文本响应。
    """
    try:
        from dashscope import Generation
    except ImportError:
        logger.error('dashscope 未安装，请执行 pip install dashscope')
        return ''
    if not api_key:
        logger.error('qwen API Key 未配置')
        return ''

    model_name = model or 'qwen-plus'
    try:
        response = Generation.call(
            model=model_name,
            messages=[{'role': 'user', 'content': prompt}],
            api_key=api_key,
            result_format='message',
        )
        if response.status_code == 200:
            return response.output.choices[0]['message']['content']
        logger.error('Qwen API 错误: %s %s', response.status_code, response.message)
        return ''
    except Exception as e:
        logger.error('call_qwen 异常 [%s]: %s', type(e).__name__, e, exc_info=True)
        return ''


def call_deepseek(prompt: str, api_key: str = '', base_url: str = '', model: str = '') -> str:
    """
    调用 DeepSeek OpenAI-compatible Chat Completions API，返回文本响应。
    """
    if not api_key:
        logger.error('DeepSeek API Key 未配置')
        return ''

    base = (base_url or 'https://api.deepseek.com').rstrip('/')
    model_name = model or 'deepseek-v4-flash'
    url = f'{base}/chat/completions'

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
    if model_config is None:
        logger.error('没有可用的大模型配置')
        return ''
    config = LLMConfig.objects.get(id=model_config['config_id'])
    if config.provider == LLMConfig.PROVIDER_DEEPSEEK:
        return call_deepseek(
            prompt, api_key=config.api_key, base_url=config.base_url,
            model=model_config['model'],
        )
    return call_qwen(prompt, api_key=config.api_key, model=model_config['model'])


OUTPUT_CONTRACT = """【输出要求（必须遵守）】
1. 只输出 JSON 数组，不要输出任何解释文字或 Markdown 代码块以外的内容。
2. 每个对象包含以下字段：
   - title（字符串，用例标题）
   - preconditions（字符串，前置条件）
   - steps（字符串数组，每步操作）
   - expected_result（字符串，预期结果）
   - priority（枚举：P0 / P1 / P2 / P3 / P4，P0 最高、P4 最低）
   - category（枚举：功能测试 / 边界值 / 异常测试 / 格式校验 / 权限测试 / 性能测试 / 其他）
3. 如果上面的技能指令与本节冲突，以本节字段契约为准。"""


def _build_requirement_context(raw_text: str, attachment_text: str) -> str:
    requirement_parts = []
    if raw_text.strip():
        requirement_parts.append(f'【需求描述】\n{raw_text.strip()}')
    if attachment_text.strip():
        truncated = truncate_content(attachment_text.strip(), max_chars=6000)
        requirement_parts.append(f'【附件内容】\n{truncated}')
    return '\n\n'.join(requirement_parts)


def generate_test_cases_with_skill(
    raw_text: str,
    attachment_text: str = '',
    skill_prompt: str = '',
    model: str = '',
    stage_callback=None,
) -> List[Dict]:
    """
    使用技能提示词 + 需求上下文调用 LLM 生成测试用例。
    返回 TestCase 模型兼容的 dict 列表；LLM 失败或无内容时返回空列表。
    stage_callback: 可选回调，在解析模型响应前以 'parsing' 调用一次。
    """
    requirement_context = _build_requirement_context(raw_text, attachment_text)
    if not requirement_context:
        logger.warning('需求内容为空，跳过 LLM 生成步骤')
        return []

    if not (skill_prompt or '').strip():
        logger.warning('技能提示词为空，跳过 LLM 生成步骤')
        return []

    prompt = f"""{skill_prompt.strip()}

{requirement_context}

{OUTPUT_CONTRACT}
"""

    model_config = resolve_llm_model(model)
    if model_config is None:
        logger.warning('没有可用的大模型配置，跳过 LLM 生成步骤')
        return []
    resp_text = call_llm(prompt, model_config['value'])
    if not resp_text:
        logger.warning('LLM 返回空响应，跳过 LLM 生成步骤')
        return []

    if stage_callback:
        stage_callback('parsing')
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


QWEN_DEFAULT_BASE_URL = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
DEEPSEEK_DEFAULT_BASE_URL = 'https://api.deepseek.com'


def provider_base_url(config) -> str:
    if config.provider == LLMConfig.PROVIDER_QWEN:
        return QWEN_DEFAULT_BASE_URL
    return (config.base_url or DEEPSEEK_DEFAULT_BASE_URL).rstrip('/')


def list_provider_models(config) -> List[str]:
    """调用供应商 /models 接口拉取可用模型名；失败抛 ValueError。"""
    if not config.api_key:
        raise ValueError('API Key 为空，请先保存 API Key 再拉取')
    url = f'{provider_base_url(config)}/models'
    try:
        response = requests.get(
            url,
            headers={'Authorization': f'Bearer {config.api_key}'},
            timeout=30,
        )
    except requests.RequestException as e:
        raise ValueError(f'连接供应商失败：{e}')
    if response.status_code >= 400:
        raise ValueError(f'供应商返回错误 {response.status_code}：{response.text[:200]}')
    try:
        data = response.json()
        models = sorted({str(item['id']) for item in data.get('data', []) if item.get('id')})
    except (ValueError, KeyError, TypeError):
        raise ValueError('供应商返回的模型列表格式无法解析')
    if not models:
        raise ValueError('供应商未返回任何模型')
    return models


def test_llm_config(config, model: str = ''):
    """用配置发一条极短请求验证连通性，返回 (ok, message)。"""
    model_name = model or (config.models[0] if config.models else '')
    if not model_name:
        return False, '该配置还没有模型，请先拉取或填写模型清单'
    if not config.api_key:
        return False, 'API Key 为空，请先填写并保存'
    prompt = '请只回复 ok 两个字'
    if config.provider == LLMConfig.PROVIDER_DEEPSEEK:
        text = call_deepseek(prompt, api_key=config.api_key, base_url=config.base_url, model=model_name)
    else:
        text = call_qwen(prompt, api_key=config.api_key, model=model_name)
    if text:
        return True, '连接成功，模型已响应'
    return False, '连接失败：无响应，请检查 API Key、模型名或网络'
