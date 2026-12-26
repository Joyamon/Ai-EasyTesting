"""P3 探索式测试、缺陷自动复现提单与编码 Agent 变更验证服务。"""
import hashlib
import re
import uuid
from typing import Dict, List, Tuple

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from agents.implementations import classify_failure
from evidence.models import EvidenceBundle
from evidence.verdict import VERDICT_FAIL, VERDICT_PASS, VERDICT_UNKNOWN
from execution.contracts import export_contract, import_contract
from execution.models import CaseContract
from execution.replay import replay_contract
from execution.ui_executor import PlaywrightSession, redact_mapping, redact_text
from gates.junit import junit_xml
from gates.rules import evaluate_gate, flaky_from_evidence, metrics_from_evidence
from orchestration.models import Project, Requirement, TaskRun

from .models import Defect, ExplorationRun

ROLE_PRIORITIES = {
    'qa': ('P0', 'P1', 'P2'),
    'developer': ('P0', 'P1'),
    'product': ('P0',),
    'guest': ('P2',),
}
DEFAULT_SEVERITY = {'P0': 'P0', 'P1': 'P1', 'P2': 'P2', 'P3': 'P3'}
MAX_ACTIONS = 50
MAX_CONTRACT_IDS = 50
MAX_GOAL_LENGTH = 300
_UUID_RE = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
_URL_RE = re.compile(r'https?://[^\s\'"]+')
_LONG_DIGITS_RE = re.compile(r'\b\d{5,}\b')


def defect_fingerprint(project_id, contract_key, category, reason) -> str:
    """稳定去重指纹（256-bit）：仅归一化 UUID/URL/5 位以上动态编号，保留 404/500 等短错误码。"""
    text = str(reason or '').lower()
    text = _UUID_RE.sub('<uuid>', text)
    text = _URL_RE.sub('<url>', text)
    text = _LONG_DIGITS_RE.sub('#', text)
    norm = re.sub(r'\s+', ' ', text).strip()[:400]
    raw = '|'.join([str(project_id), str(contract_key or ''), str(category or 'unknown'), norm])
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _redact_reasons(reasons) -> List[str]:
    return [redact_text(r) for r in (reasons or []) if r is not None]


def _redact_steps(steps) -> List[Dict]:
    result = []
    for step in (steps or []):
        if not isinstance(step, dict):
            continue
        clean = dict(step)
        if clean.get('error'):
            clean['error'] = redact_text(clean['error'])
        if isinstance(clean.get('dom'), dict):
            clean['dom'] = {k: (redact_text(v) if isinstance(v, str) else v)
                            for k, v in clean['dom'].items()}
        if isinstance(clean.get('state'), dict):
            clean['state'] = redact_mapping(clean['state'])
        if isinstance(clean.get('console'), list):
            clean['console'] = [redact_text(c) for c in clean['console'][-50:]]
        result.append(clean)
    return result


def failure_reason(bundle) -> str:
    """合并证据包判定依据与步骤错误文本，供归因与缺陷标题使用（已脱敏）。"""
    parts = _redact_reasons(bundle.reasons)
    for step in (bundle.steps or []):
        if isinstance(step, dict) and step.get('error'):
            parts.append(redact_text(step['error']))
    return redact_text('; '.join(parts))


def validate_inputs(role='qa', goal='', actions=None, contract_ids=None):
    """统一校验探索/验证入口参数，拒绝非法角色、超长输入与畸形集合。"""
    if role not in ROLE_PRIORITIES:
        raise ValueError(f'未知探索角色: {role}（仅支持 {", ".join(ROLE_PRIORITIES)}）')
    goal = str(goal or '')[:MAX_GOAL_LENGTH]
    if actions is not None:
        if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
            raise ValueError(f'actions 必须是长度不超过 {MAX_ACTIONS} 的列表')
        if any(not isinstance(item, dict) for item in actions):
            raise ValueError('actions 元素必须是对象')
    if contract_ids is not None:
        if not isinstance(contract_ids, list) or len(contract_ids) > MAX_CONTRACT_IDS:
            raise ValueError(f'contract_ids 必须是长度不超过 {MAX_CONTRACT_IDS} 的列表')
        if any(not isinstance(item, str) or not item.strip() for item in contract_ids):
            raise ValueError('contract_ids 元素必须是非空字符串契约编号')
    return goal


def validate_base_url(base_url=''):
    if base_url:
        PlaywrightSession._validate_base_url(base_url)


def auto_triage_defect(project, contract, reason, evidence=None, severity='P2',
                       auto_created=True) -> Tuple[Defect, bool]:
    """按指纹去重创建/更新缺陷单；并发计数使用数据库原子自增。"""
    if severity not in DEFAULT_SEVERITY:
        raise ValueError(f'严重程度非法: {severity}（仅支持 {", ".join(DEFAULT_SEVERITY)}）')
    reason_text = redact_text(reason)[:500]
    category = classify_failure(reason_text)
    contract_key = contract.contract_id if contract else ''
    fingerprint = defect_fingerprint(project.id, contract_key, category, reason_text)
    defaults = {
        'contract': contract,
        'evidence': evidence,
        'category': category,
        'reason': reason_text,
        'auto_created': auto_created,
        'title': redact_text(f'[{category}] {contract_key}: {reason_text[:100]}' if contract_key
                             else f'[{category}] {reason_text[:140]}')[:300],
        'severity': DEFAULT_SEVERITY.get(getattr(contract, 'priority', ''), severity)
        if contract else severity,
    }
    with transaction.atomic():
        obj, created = Defect.objects.select_for_update().get_or_create(
            project=project, fingerprint=fingerprint, defaults=defaults,
        )
        if created:
            obj.reproduction = [
                {'action': 'replay_contract', 'contract_id': contract_key, 'expect': 'pass'},
                {'action': 'evidence', 'verdict': evidence.verdict if evidence else VERDICT_FAIL,
                 'reasons': _redact_reasons(evidence.reasons if evidence else [reason_text])[:10]},
            ]
            obj.save(update_fields=['reproduction'])
        else:
            Defect.objects.filter(pk=obj.pk).update(
                occurrences=F('occurrences') + 1, updated_at=timezone.now())
            update_fields = ['updated_at']
            if obj.status in ('fixed', 'closed'):
                obj.status = 'open'
                update_fields.append('status')
            if evidence is not None:
                obj.evidence = evidence
                obj.reason = reason_text
                update_fields.extend(['evidence', 'reason'])
            obj.save(update_fields=update_fields)
        obj.refresh_from_db()
    return obj, created


def _record_evidence(project, contract, outcome):
    return EvidenceBundle.objects.create(
        project=project, contract=contract,
        verdict=outcome['verdict'], completeness=outcome['completeness'],
        reasons=_redact_reasons(outcome['reasons']),
        steps=_redact_steps(outcome['steps']),
    )


def _save_draft(project, draft, requirement):
    """保存 AI 草案；若编号已被审阅/生效契约占用则分配新编号，绝不覆盖既有契约。"""
    cid = str(draft.get('id') or f'EXPLORE-{uuid.uuid4().hex[:8]}').strip()
    data = {**draft, 'id': cid}
    existing = CaseContract.objects.filter(project=project, contract_id=cid).first()
    if existing:
        if existing.status == 'draft' and existing.source in ('ai_generated', 'rule_based'):
            existing.title = str(draft.get('title') or existing.title)[:500]
            existing.yaml_content = export_contract(data)
            existing.traceability = draft.get('traceability') or {}
            existing.requirement = requirement
            existing.save(update_fields=['title', 'yaml_content', 'traceability', 'requirement', 'updated_at'])
            return existing
        data['id'] = f'{cid}-{uuid.uuid4().hex[:6]}'
    return CaseContract.objects.create(
        project=project, contract_id=data['id'],
        title=str(data.get('title') or '探索用例草案')[:500],
        priority=str(data.get('priority') or 'P2')[:10],
        yaml_content=export_contract(data), status='draft',
        source=str(data.get('source') or 'ai_generated')[:20],
        traceability=data.get('traceability') or {}, requirement=requirement,
    )


def _compile_exploration(project, goal, actions):
    from agents.registry import get_agent

    requirement = None
    if goal:
        requirement = Requirement.objects.filter(project=project).filter(
            Q(title__icontains=goal) | Q(content__icontains=goal)).order_by('id').first()
    result = get_agent('generator').run({
        'mode': 'explore', 'requirement_text': goal or '探索巡检',
        'exploration_steps': actions,
        'requirement_id': requirement.id if requirement else None,
    })
    if result.get('verdict') != VERDICT_PASS or not result.get('contracts'):
        return None, _redact_reasons(result.get('reasons') or ['探索动作编译失败'])
    return _save_draft(project, result['contracts'][0], requirement), []


def _select_contracts(project, role, goal, contract_ids):
    """仅选择已审阅/生效契约；goal 无匹配时不静默回退到全量。返回 (contracts, missing, strategy)。"""
    base = CaseContract.objects.filter(project=project, status__in=('reviewed', 'active'))
    if contract_ids is not None:
        unique_ids = list(dict.fromkeys(contract_ids))
        qs = base.filter(contract_id__in=unique_ids).order_by('contract_id')[:MAX_CONTRACT_IDS]
        found = [c.contract_id for c in qs]
        missing = sorted(set(unique_ids) - set(found))
        return list(qs), missing, 'explicit_contract_ids'
    if goal:
        matched = base.filter(
            Q(title__icontains=goal) | Q(contract_id__icontains=goal)
            | Q(requirement__title__icontains=goal) | Q(requirement__content__icontains=goal)
        ).order_by('priority', 'contract_id')[:MAX_CONTRACT_IDS]
        return list(matched), [], 'goal_match'
    selected = list(base.filter(priority__in=ROLE_PRIORITIES[role])
                    .order_by('priority', 'contract_id')[:20])
    return selected, [], 'role_priority'


def run_exploration(project, goal='', role='qa', actions=None, contract_ids=None,
                    base_url='', task_run: TaskRun = None) -> Dict:
    """探索式巡检闭环：编译草案（不自动执行）→ 回放已审契约 → 二次复现 → 自动提单。

    返回中的 llm_calls 仅指回放阶段（恒为 0）；探索编译阶段如启用 LLM 模型由模型网关单独计费。
    """
    try:
        goal = validate_inputs(role, goal, actions, contract_ids)
        validate_base_url(base_url)
    except ValueError as exc:
        return {'verdict': VERDICT_UNKNOWN, 'compiled_contracts': [], 'contracts': [],
                'replays': [], 'defects': [], 'skipped_flaky': [], 'environment_issues': [],
                'reasons': [str(exc)], 'llm_calls': 0, 'exploration_run_id': None}
    if actions is not None and contract_ids is not None:
        return {'verdict': VERDICT_UNKNOWN, 'compiled_contracts': [], 'contracts': [],
                'replays': [], 'defects': [], 'skipped_flaky': [], 'environment_issues': [],
                'reasons': ['actions 与 contract_ids 互斥，禁止同一次巡检既编译又指定目标'],
                'llm_calls': 0, 'exploration_run_id': None}

    reasons: List[str] = []
    draft_obj = None
    if actions is not None:
        draft_obj, errors = _compile_exploration(project, goal, actions)
        if draft_obj is None:
            run = ExplorationRun.objects.create(
                project=project, task_run=task_run, role=role, goal=goal,
                actions=actions, verdict=VERDICT_UNKNOWN, reasons=_redact_reasons(errors),
            )
            return {'verdict': VERDICT_UNKNOWN, 'compiled_contracts': [], 'contracts': [],
                    'replays': [], 'defects': [], 'skipped_flaky': [], 'environment_issues': [],
                    'reasons': errors, 'llm_calls': 0, 'exploration_run_id': run.id}
        reasons.append(f'{draft_obj.contract_id}: 探索草案已生成（status=draft），需人工审阅后才可执行')

    contracts, missing, strategy = _select_contracts(project, role, goal, contract_ids)
    reasons.append(f'契约选择策略: {strategy}')
    if missing:
        reasons.append(f'未找到已审阅/生效契约: {", ".join(missing)}')
    replays, defect_ids, skipped_flaky, environment_issues = [], [], [], []
    has_fail, has_unknown = False, bool(missing)

    for contract in contracts:
        data, errors = import_contract(contract.yaml_content)
        if data is None:
            has_unknown = True
            reasons.extend(_redact_reasons(errors))
            continue
        first = replay_contract(data, base_url=base_url)
        if first['verdict'] != VERDICT_FAIL:
            _record_evidence(project, contract, first)
            has_unknown = has_unknown or first['verdict'] == VERDICT_UNKNOWN
            reasons.extend(_redact_reasons(first['reasons']))
            replays.append({'contract_id': contract.contract_id, 'verdict': first['verdict']})
            continue
        _record_evidence(project, contract, first)
        # 自动提单强制二次复现确认，禁止单次失败直接建单。
        second = replay_contract(data, base_url=base_url)
        bundle = _record_evidence(project, contract, second)
        if second['verdict'] == VERDICT_UNKNOWN:
            has_unknown = True
            skipped_flaky.append(contract.contract_id)
            reasons.append(f'{contract.contract_id}: 二次回放为 unknown，证据不足，未自动提单')
            replays.append({'contract_id': contract.contract_id, 'verdict': VERDICT_UNKNOWN})
            continue
        if second['verdict'] != VERDICT_FAIL:
            skipped_flaky.append(contract.contract_id)
            reasons.append(f'{contract.contract_id}: 二次回放为 pass，按不稳定跳过自动提单')
            replays.append({'contract_id': contract.contract_id, 'verdict': second['verdict']})
            continue
        failure = failure_reason(bundle)
        category = classify_failure(failure)
        if category == 'env_issue':
            has_unknown = True
            environment_issues.append(contract.contract_id)
            reasons.append(f'{contract.contract_id}: 环境异常（connection/timeout/5xx），不自动提产品缺陷')
            replays.append({'contract_id': contract.contract_id, 'verdict': VERDICT_FAIL,
                            'category': category})
            continue
        has_fail = True
        defect, _ = auto_triage_defect(project, contract, failure, evidence=bundle)
        if defect.id not in defect_ids:
            defect_ids.append(defect.id)
        replays.append({'contract_id': contract.contract_id, 'verdict': VERDICT_FAIL,
                        'defect_id': defect.id})

    verdict = VERDICT_FAIL if has_fail else (VERDICT_UNKNOWN if has_unknown or not contracts else VERDICT_PASS)
    run = ExplorationRun.objects.create(
        project=project, task_run=task_run, role=role, goal=goal,
        actions=_redact_steps(actions or []), contract=draft_obj,
        verdict=verdict, contracts=[c.contract_id for c in contracts], replays=replays,
        defects=defect_ids, skipped_flaky=skipped_flaky,
        environment_issues=environment_issues, reasons=_redact_reasons(reasons),
    )
    return {
        'verdict': verdict, 'compiled_contracts': [draft_obj.contract_id] if draft_obj else [],
        'contracts': [c.contract_id for c in contracts], 'replays': replays,
        'defects': defect_ids, 'skipped_flaky': skipped_flaky,
        'environment_issues': environment_issues, 'selection_strategy': strategy,
        'reasons': _redact_reasons(reasons), 'llm_calls': 0, 'exploration_run_id': run.id,
    }


def generate_contracts(project, requirement_text, requirement_id=None, mode='rule_based',
                       model_value='') -> Dict:
    """编码 Agent 通过 MCP 生成待审契约草案并落库（不自动执行、不覆盖既有契约）。"""
    from agents.registry import get_agent
    from knowledge.services import KnowledgeService

    text = str(requirement_text or '').strip()[:MAX_GOAL_LENGTH]
    if not text:
        return {'verdict': VERDICT_UNKNOWN, 'reasons': ['需求内容为空'], 'contracts': []}
    requirement = (Requirement.objects.filter(id=requirement_id, project=project).first()
                   if requirement_id else None)
    snippets = KnowledgeService.retrieve(project, text, top_k=5)
    result = get_agent('generator').run({
        'mode': mode, 'requirement_text': text,
        'requirement_id': requirement.id if requirement else None,
        'knowledge_snippets': snippets, 'model_value': model_value,
    })
    created = []
    for draft in result.get('contracts', []):
        created.append(_save_draft(project, draft, requirement).contract_id)
    return {**result, 'created_contracts': created, 'knowledge_hits': len(snippets)}


def verify_change(project, contract_ids=None, gate_id=None, base_url='',
                  task_run: TaskRun = None) -> Dict:
    """编码 Agent 自助验证变更：仅基于本次回放证据输出门禁与 JUnit（零 LLM）。"""
    try:
        goal = validate_inputs('qa', '', None, contract_ids)
        validate_base_url(base_url)
    except ValueError as exc:
        return {'verdict': VERDICT_UNKNOWN, 'llm_calls': 0, 'replays': [],
                'metrics': {}, 'checks': [], 'gate_verdict': VERDICT_UNKNOWN,
                'junit': junit_xml('变更验证', []), 'reasons': [str(exc)]}

    contracts, missing, strategy = _select_contracts(project, 'qa', '', contract_ids)
    bundles, replays = [], []
    has_unknown, has_fail = bool(missing), False
    for contract in contracts:
        data, errors = import_contract(contract.yaml_content)
        if data is None:
            has_unknown = True
            replays.append({'contract_id': contract.contract_id, 'verdict': VERDICT_UNKNOWN,
                            'reasons': _redact_reasons(errors)})
            continue
        outcome = replay_contract(data, base_url=base_url)
        bundles.append(_record_evidence(project, contract, outcome))
        has_fail = has_fail or outcome['verdict'] == VERDICT_FAIL
        has_unknown = has_unknown or outcome['verdict'] == VERDICT_UNKNOWN
        replays.append({'contract_id': contract.contract_id, 'verdict': outcome['verdict'],
                        'reasons': _redact_reasons(outcome['reasons'])})
    if missing:
        replays.extend({'contract_id': cid, 'verdict': VERDICT_UNKNOWN,
                        'reasons': ['未找到已审阅/生效契约']} for cid in missing)

    results = [{'id': b.contract.contract_id if b.contract else '',
                'title': b.contract.title if b.contract else '',
                'verdict': b.verdict,
                'reason': '; '.join(str(r) for r in (b.reasons or []))}
               for b in bundles]
    metrics = metrics_from_evidence(project, bundles=bundles,
                                    flaky=flaky_from_evidence(project, bundles=bundles))
    gate_outcome = evaluate_gate(project, gate_id=gate_id, metrics=metrics,
                                 results=results, task_run=task_run)
    verdict = (VERDICT_FAIL if has_fail else
               (VERDICT_UNKNOWN if has_unknown or not contracts else VERDICT_PASS))
    if gate_outcome.get('verdict') == VERDICT_FAIL:
        verdict = VERDICT_FAIL
    elif gate_outcome.get('verdict') == VERDICT_UNKNOWN and verdict == VERDICT_PASS:
        verdict = VERDICT_UNKNOWN
    return {
        'verdict': verdict, 'llm_calls': 0, 'replays': replays,
        'metrics': gate_outcome.get('metrics') or metrics,
        'checks': gate_outcome.get('checks') or [],
        'gate_verdict': gate_outcome.get('verdict'),
        'selection_strategy': strategy, 'missing_contract_ids': missing,
        'junit': junit_xml('变更验证', results),
    }
