"""模型网关安全：敏感字段脱敏与 token 预算守卫。"""
import re
from typing import Iterable


def redact_sensitive(text: str, keys: Iterable[str]) -> str:
    """在出网前对常见敏感字段做脱敏，避免密钥/口令进入模型上下文。"""
    result = text or ''
    for key in keys:
        if not key:
            continue
        pattern = re.compile(
            rf'(?i)(["\']?{re.escape(key)}["\']?\s*[:=]\s*["\']?)([^"\',\s;}}]+)',
        )
        result = pattern.sub(r'\1<REDACTED>', result)
    return result


def estimate_tokens(text: str) -> int:
    """粗略 token 估算（中英文混合，供预算守卫使用）。"""
    if not text:
        return 0
    cjk = len(re.findall(r'[\u4e00-\u9fff]', text))
    other = len(text) - cjk
    return max(1, int(cjk * 1.5 + other / 4))


class BudgetGuard:
    def __init__(self, max_tokens: int):
        self.max_tokens = max_tokens
        self.used = 0

    def allow(self, text: str) -> bool:
        needed = estimate_tokens(text)
        if self.max_tokens and self.used + needed > self.max_tokens:
            return False
        self.used += needed
        return True
