"""证据三态判定引擎：pass / fail / unknown，证据不足禁止静默通过。"""
from typing import Dict, Iterable, List, Tuple

VERDICT_PASS = 'pass'
VERDICT_FAIL = 'fail'
VERDICT_UNKNOWN = 'unknown'
VERDICT_CHOICES = [(VERDICT_PASS, '通过'), (VERDICT_FAIL, '失败'), (VERDICT_UNKNOWN, '无法判定')]

EVIDENCE_KEYS = ('screenshot', 'http', 'dom', 'console', 'state', 'app_state', 'logs')
PASS_STATUSES = {'pass', 'passed', 'success'}
FAIL_STATUSES = {'fail', 'failed', 'error'}


def has_evidence(step: Dict) -> bool:
    for key in EVIDENCE_KEYS:
        value = step.get(key)
        if isinstance(value, (dict, list)) and value:
            return True
        if isinstance(value, str) and value.strip():
            return True
    return False


def evaluate_steps(steps: Iterable[Dict], require_evidence: bool = True) -> Tuple[str, List[str]]:
    """返回 (verdict, reasons)。"""
    steps = list(steps or [])
    if not steps:
        return VERDICT_UNKNOWN, ['无步骤证据，无法判定']

    reasons: List[str] = []
    has_fail = False
    has_unknown = False
    for index, step in enumerate(steps, 1):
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
        if require_evidence and not has_evidence(step):
            has_unknown = True
            reasons.append(f'{name}: 证据缺失')

    if has_fail:
        return VERDICT_FAIL, reasons
    if has_unknown:
        return VERDICT_UNKNOWN, reasons
    return VERDICT_PASS, []


def completeness(steps: Iterable[Dict]) -> float:
    steps = list(steps or [])
    return sum(1 for s in steps if has_evidence(s)) / len(steps) if steps else 0.0
