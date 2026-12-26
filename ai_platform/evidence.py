"""证据采集与三态判定引擎。

核心原则（对齐方案洞察 2）：结论只可能是 pass / fail / unknown，
证据不足时明确返回 unknown，禁止静默通过。
"""
from typing import Dict, Iterable, List, Tuple

VERDICT_PASS = 'pass'
VERDICT_FAIL = 'fail'
VERDICT_UNKNOWN = 'unknown'

EVIDENCE_KEYS = ('screenshot', 'http', 'dom', 'console', 'state', 'app_state', 'logs')
PASS_STATUSES = {'pass', 'passed', 'success'}
FAIL_STATUSES = {'fail', 'failed', 'error'}


def has_evidence(step: Dict) -> bool:
    """判断单个步骤是否携带至少一项非空证据。"""
    for key in EVIDENCE_KEYS:
        value = step.get(key)
        if isinstance(value, (dict, list)) and value:
            return True
        if isinstance(value, str) and value.strip():
            return True
    return False


class EvidenceCollector:
    """聚合步骤证据并给出严格三态判定。"""

    def __init__(self, steps: Iterable[Dict], require_evidence: bool = False):
        self.steps = list(steps or [])
        self.require_evidence = require_evidence

    @property
    def completeness(self) -> float:
        if not self.steps:
            return 0.0
        return sum(1 for step in self.steps if has_evidence(step)) / len(self.steps)

    def evaluate(self) -> Tuple[str, List[str]]:
        """返回 (verdict, reasons)。"""
        if not self.steps:
            return VERDICT_UNKNOWN, ['无步骤证据，无法判定']

        reasons: List[str] = []
        has_fail = False
        has_unknown = False

        for index, step in enumerate(self.steps, start=1):
            name = step.get('name') or f'step_{index}'
            status = str(step.get('status') or '').strip().lower()

            if status in FAIL_STATUSES:
                has_fail = True
                reasons.append(f'{name}: 执行失败 ({status})')
                continue

            if status not in PASS_STATUSES:
                has_unknown = True
                reasons.append(f'{name}: 状态不可判定 ({status or "empty"})')
                continue

            if self.require_evidence and not has_evidence(step):
                has_unknown = True
                reasons.append(f'{name}: 证据缺失')

        if has_fail:
            return VERDICT_FAIL, reasons
        if has_unknown:
            return VERDICT_UNKNOWN, reasons
        return VERDICT_PASS, []
