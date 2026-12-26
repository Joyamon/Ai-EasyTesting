"""统一模型网关：OpenAI 兼容协议接入多模型，脱敏 + 预算 + 结构化响应提取。"""
import json
import logging
import re
from typing import Dict, List, Optional, Tuple

import requests
from django.conf import settings

from .safety import BudgetGuard, redact_sensitive

logger = logging.getLogger(__name__)


class ModelGateway:
    def __init__(self, model_value: str = ''):
        cfg = settings.AIQA['MODEL_GATEWAY']
        self.api_key = cfg['API_KEY']
        self.base_url = cfg['BASE_URL'].rstrip('/')
        self.model = model_value or cfg['MODEL']
        self.timeout = cfg['TIMEOUT']
        self.guard = BudgetGuard(cfg['MAX_TOKENS_PER_RUN'])
        self.sensitive_keys = cfg['SENSITIVE_KEYS']

    def is_configured(self) -> bool:
        # 本地 Ollama 等无需 API Key，仅当 URL 指向外网且无 key 时视为未配置
        if self.api_key:
            return True
        return any(host in self.base_url for host in ('127.0.0.1', 'localhost', 'ollama'))

    def call(self, prompt: str, system: str = '') -> Tuple[str, Dict]:
        """调用模型，返回 (文本, usage)。未配置或超预算时返回空文本与原因。"""
        if not self.is_configured():
            return '', {'error': '未配置模型网关（设置 AIQA_MODEL_API_KEY 或本地模型地址）'}
        safe_prompt = redact_sensitive(prompt, self.sensitive_keys)
        safe_system = redact_sensitive(system, self.sensitive_keys)
        if not self.guard.allow(safe_prompt + safe_system):
            return '', {'error': '超出单次运行 token 预算'}

        headers = {'Content-Type': 'application/json'}
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'
        payload = {
            'model': self.model,
            'messages': ([{'role': 'system', 'content': safe_system}] if safe_system else [])
                        + [{'role': 'user', 'content': safe_prompt}],
            'temperature': 0.2,
        }
        try:
            resp = requests.post(f'{self.base_url}/chat/completions',
                                 headers=headers, json=payload, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
            text = data['choices'][0]['message']['content'] or ''
            return text, {'usage': data.get('usage', {}), 'model': self.model}
        except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
            logger.warning('模型调用失败: %s: %s', type(exc).__name__, exc)
            return '', {'error': f'{type(exc).__name__}: {exc}'}


def extract_json_list(text: str) -> Optional[List[Dict]]:
    """从模型响应中稳健提取 JSON 数组。"""
    match = re.search(r'```(?:json)?\s*([\s\S]*?)```', text or '', re.IGNORECASE)
    candidate = match.group(1) if match else text
    match = re.search(r'(\[[\s\S]*\])', candidate or '')
    if match:
        candidate = match.group(1)
    try:
        data = json.loads(candidate)
    except (ValueError, TypeError):
        return None
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ('contracts', 'cases', 'test_cases', 'data'):
            if isinstance(data.get(key), list):
                return [item for item in data[key] if isinstance(item, dict)]
    return None
