"""CI 确定性回放器：零 LLM 调用，只执行已注册执行器与结构化断言。"""
from contextlib import nullcontext
from typing import Dict

from django.conf import settings

from evidence.verdict import completeness, evaluate_steps
from .contracts import validate_contract
from .registry import get_executor
from .ui_executor import PlaywrightSession, UI_ACTIONS


def replay_contract(contract: Dict, base_url: str = '', timeout: float = None,
                    headers: Dict = None) -> Dict:
    timeout = timeout if timeout is not None else settings.AIQA['REPLAY']['TIMEOUT']
    require_evidence = settings.AIQA['REPLAY']['REQUIRE_EVIDENCE']
    mode = str(settings.AIQA['REPLAY'].get('MODE', 'live')).strip().lower()

    ok, errors = validate_contract(contract)
    if not ok:
        return {'verdict': 'unknown', 'reasons': errors, 'steps': [],
                'variables': {}, 'completeness': 0.0, 'llm_calls': 0}

    steps = contract['steps']
    needs_ui = bool(base_url) and any(step.get('action') in UI_ACTIONS for step in steps)
    # 离线 CI（mock/hybrid）不依赖真实浏览器；UI 步骤明确返回 unknown，禁止回退联网。
    ui_offline = mode != 'live' and any(step.get('action') in UI_ACTIONS for step in steps)
    ui_context = PlaywrightSession(base_url=base_url, timeout=timeout) if needs_ui and not ui_offline else nullcontext(None)
    evidence_steps = []
    variables: Dict = {}
    with ui_context as ui_session:
        for index, step in enumerate(steps):
            action = step.get('action')
            if action in UI_ACTIONS and ui_offline:
                evidence_steps.append({'name': step.get('name') or action, 'status': 'unknown',
                                       'error': f'离线模式 {mode} 不支持 UI 回放，需 live 模式并提供 base_url'})
                continue
            executor = get_executor(action)
            try:
                evidence_steps.append(executor.execute(step, variables, base_url, timeout, headers,
                                                       session=ui_session))
            except Exception as exc:  # aqg: top-level boundary — 执行器异常不得令回放崩溃，必须落为 unknown
                evidence_steps.append({'name': step.get('name') or action, 'status': 'unknown',
                                       'error': f'执行器异常: {type(exc).__name__}: {str(exc)[:200]}'})

    verdict, reasons = evaluate_steps(evidence_steps, require_evidence=require_evidence)
    return {
        'verdict': verdict,
        'reasons': reasons,
        'steps': evidence_steps,
        'variables': variables,
        'completeness': completeness(evidence_steps),
        'llm_calls': 0,
    }
