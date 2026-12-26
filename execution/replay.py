"""CI 确定性回放器：零 LLM 调用，只执行已注册执行器与结构化断言。"""
from typing import Dict

from django.conf import settings

from evidence.verdict import completeness, evaluate_steps
from .contracts import validate_contract
from .registry import get_executor


def replay_contract(contract: Dict, base_url: str = '', timeout: float = None,
                    headers: Dict = None) -> Dict:
    timeout = timeout if timeout is not None else settings.AIQA['REPLAY']['TIMEOUT']
    require_evidence = settings.AIQA['REPLAY']['REQUIRE_EVIDENCE']

    ok, errors = validate_contract(contract)
    if not ok:
        return {'verdict': 'unknown', 'reasons': errors, 'steps': [],
                'variables': {}, 'completeness': 0.0, 'llm_calls': 0}

    evidence_steps = []
    variables: Dict = {}
    for step in contract['steps']:
        executor = get_executor(step['action'])
        evidence_steps.append(executor.execute(step, variables, base_url, timeout, headers))

    verdict, reasons = evaluate_steps(evidence_steps, require_evidence=require_evidence)
    return {
        'verdict': verdict,
        'reasons': reasons,
        'steps': evidence_steps,
        'variables': variables,
        'completeness': completeness(evidence_steps),
        'llm_calls': 0,
    }
