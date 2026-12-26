"""质量门禁规则引擎。"""
from typing import Dict, List

from django.conf import settings

from evidence.verdict import VERDICT_FAIL, VERDICT_PASS, VERDICT_UNKNOWN
from .junit import junit_xml
from .models import GateEvaluation, QualityGate

DEFAULT_RULES = settings.AIQA['GATES']['DEFAULT_RULES']


def evaluate_rules(rules: Dict, metrics: Dict) -> Dict:
    checks: List[Dict] = []
    total = int(metrics.get('total') or 0)
    if total <= 0:
        return {
            'verdict': VERDICT_UNKNOWN, 'passed': False,
            'checks': [{'rule': 'non_empty_results', 'ok': False,
                        'verdict': VERDICT_UNKNOWN, 'detail': '无可执行结果，无法判定'}],
            'metrics': metrics,
        }

    passed = int(metrics.get('passed') or 0)
    failed = int(metrics.get('failed') or 0)
    unknown = int(metrics.get('unknown') or 0)
    pass_rate = passed / total
    unknown_rate = unknown / total
    completeness = float(metrics.get('evidence_completeness') or 0.0)

    def add(rule, ok, verdict_on_fail, detail):
        checks.append({'rule': rule, 'ok': ok,
                       'verdict': VERDICT_PASS if ok else verdict_on_fail, 'detail': detail})

    if 'min_pass_rate' in rules:
        threshold = float(rules['min_pass_rate'])
        add('min_pass_rate', pass_rate >= threshold, VERDICT_FAIL,
            f'通过率 {pass_rate:.2%}（要求 ≥ {threshold:.2%}）')
    if 'max_unknown_rate' in rules:
        threshold = float(rules['max_unknown_rate'])
        add('max_unknown_rate', unknown_rate <= threshold, VERDICT_UNKNOWN,
            f'不可判定率 {unknown_rate:.2%}（要求 ≤ {threshold:.2%}）')
    if rules.get('forbid_p0_failure'):
        p0_failed = int(metrics.get('p0_failed') or 0)
        add('forbid_p0_failure', p0_failed == 0, VERDICT_FAIL,
            f'P0 失败数 {p0_failed}（要求 0）')
    if rules.get('require_evidence'):
        threshold = float(rules.get('min_evidence_completeness', 1.0))
        add('min_evidence_completeness', completeness >= threshold, VERDICT_UNKNOWN,
            f'证据完整度 {completeness:.2%}（要求 ≥ {threshold:.2%}）')
    if 'min_coverage' in rules:
        threshold = float(rules['min_coverage'])
        coverage = float(metrics.get('coverage') or 0.0)
        add('min_coverage', coverage >= threshold, VERDICT_FAIL,
            f'覆盖率 {coverage:.2%}（要求 ≥ {threshold:.2%}）')
    if 'max_flaky_rate' in rules:
        threshold = float(rules['max_flaky_rate'])
        flaky_rate = float(metrics.get('flaky_rate') or 0.0)
        add('max_flaky_rate', flaky_rate <= threshold, VERDICT_FAIL,
            f'Flaky 率 {flaky_rate:.2%}（要求 ≤ {threshold:.2%}）')

    failed_checks = [c for c in checks if not c['ok']]
    if not failed_checks:
        verdict = VERDICT_PASS
    elif any(c['verdict'] == VERDICT_FAIL for c in failed_checks):
        verdict = VERDICT_FAIL
    else:
        verdict = VERDICT_UNKNOWN

    return {
        'verdict': verdict, 'passed': verdict == VERDICT_PASS, 'checks': checks,
        'metrics': {**metrics, 'pass_rate': pass_rate, 'unknown_rate': unknown_rate, 'failed': failed},
    }


def latest_evidence_bundles(project) -> List:
    """每个契约仅保留最新一份证据包，避免多次回放累积导致门禁报告失真。"""
    from evidence.models import EvidenceBundle

    seen, latest = set(), []
    qs = EvidenceBundle.objects.filter(project=project).select_related('contract').order_by('-id')
    for bundle in qs:
        key = bundle.contract_id if bundle.contract_id is not None else ('bundle', bundle.id)
        if key in seen:
            continue
        seen.add(key)
        latest.append(bundle)
    return latest


def flaky_from_evidence(project, bundles=None, limit: int = None) -> Dict:
    """按契约统计最近窗口内 pass/fail 交替次数；unknown 不计入 flaky。

    口径：同一契约在窗口内同时出现 pass 与 fail 才计为 flaky；分母为有证据的契约数。
    窗口默认取最近 200 条证据包，避免无界历史扫描。
    """
    from evidence.models import EvidenceBundle

    limit = int(limit if limit is not None else settings.AIQA.get('ANALYSIS', {}).get('HISTORY_LIMIT', 200))
    if bundles is None:
        qs = (EvidenceBundle.objects.filter(project=project).select_related('contract')
              .order_by('-id')[:max(1, limit)])
        queried = list(reversed(qs))
    else:
        queried = list(bundles)[-max(1, limit):]
    history: Dict[str, List[str]] = {}
    for bundle in queried:
        key = bundle.contract.contract_id if bundle.contract else f'bundle-{bundle.id}'
        history.setdefault(key, []).append(bundle.verdict)
    flaky_ids = sorted(key for key, verdicts in history.items()
                       if VERDICT_PASS in verdicts and VERDICT_FAIL in verdicts)
    total = len(history)
    return {
        'flaky_rate': len(flaky_ids) / total if total else 0.0,
        'flaky_contract_ids': flaky_ids,
        'total_contracts': total,
        'window': len(queried),
        'history': {key: {'runs': len(verdicts), 'verdicts': verdicts}
                    for key, verdicts in sorted(history.items())},
    }


def failure_clusters_from_evidence(project, bundles=None) -> List[Dict]:
    """把失败证据按归因类别聚类，供 Analyzer 与诊断接口消费。"""
    from agents.implementations import classify_failure

    qs = (bundles if bundles is not None
          else latest_evidence_bundles(project))
    clusters: Dict[str, Dict] = {}
    for bundle in qs:
        if bundle.verdict != VERDICT_FAIL:
            continue
        cid = bundle.contract.contract_id if bundle.contract else f'bundle-{bundle.id}'
        snippet = '; '.join(str(reason) for reason in (bundle.reasons or []))[:300]
        category = classify_failure(snippet)
        entry = clusters.setdefault(category, {
            'category': category, 'case_ids': [], 'reasons': [], 'count': 0,
        })
        entry['count'] += 1
        if cid not in entry['case_ids']:
            entry['case_ids'].append(cid)
        if snippet and snippet not in entry['reasons'] and len(entry['reasons']) < 20:
            entry['reasons'].append(snippet)
    return sorted(clusters.values(), key=lambda item: (-item['count'], item['category']))


def metrics_from_evidence(project, bundles=None, flaky=None) -> Dict:
    """从项目证据包汇总门禁指标；flaky 可显式指定统计口径，默认与 bundles 同范围。"""
    items = list(bundles if bundles is not None else latest_evidence_bundles(project))
    total = len(items)
    flaky_info = flaky if flaky is not None else flaky_from_evidence(project, bundles=bundles)
    return {
        'total': total,
        'passed': sum(1 for b in items if b.verdict == VERDICT_PASS),
        'failed': sum(1 for b in items if b.verdict == VERDICT_FAIL),
        'unknown': sum(1 for b in items if b.verdict == VERDICT_UNKNOWN),
        'p0_failed': sum(1 for b in items
                         if b.verdict == VERDICT_FAIL and getattr(b.contract, 'priority', '') == 'P0'),
        'evidence_completeness': sum(b.completeness for b in items) / total if total else 0.0,
        'flaky_rate': flaky_info['flaky_rate'],
    }


def results_from_evidence(project, bundles=None) -> List[Dict]:
    """从项目证据包生成 JUnit 用例明细，保留契约编号与标题。"""
    items = list(bundles if bundles is not None else latest_evidence_bundles(project))
    return sorted([{
        'id': bundle.contract.contract_id if bundle.contract else '',
        'title': bundle.contract.title if bundle.contract else '',
        'verdict': bundle.verdict,
        'reason': '; '.join(str(reason) for reason in (bundle.reasons or [])),
    } for bundle in items], key=lambda item: item['id'])


def evaluate_gate(project, gate_id=None, metrics=None, results=None, task_run=None) -> Dict:
    gate = (QualityGate.objects.filter(id=gate_id, project=project).first() if gate_id
            else QualityGate.objects.filter(project=project, is_active=True).first())
    if gate is None:
        return {'verdict': VERDICT_UNKNOWN, 'passed': False,
                'reasons': ['未找到启用的质量门禁'], 'checks': [], 'metrics': metrics or {}}

    snapshot = latest_evidence_bundles(project)
    full_flaky = flaky_from_evidence(project)
    final_metrics = (metrics_from_evidence(project, snapshot, flaky=full_flaky)
                     if not metrics else dict(metrics))
    if metrics:
        final_metrics.setdefault('total', 0)
        final_metrics.setdefault('passed', 0)
        final_metrics.setdefault('failed', 0)
        final_metrics.setdefault('unknown', 0)
        final_metrics.setdefault('p0_failed', 0)
        final_metrics.setdefault('evidence_completeness', 0.0)
        final_metrics.setdefault('flaky_rate', full_flaky['flaky_rate'])
    outcome = evaluate_rules(gate.rules or DEFAULT_RULES, final_metrics)
    xml = junit_xml(gate.name, results if results is not None else results_from_evidence(project, snapshot))
    evaluation = GateEvaluation.objects.create(
        gate=gate, task_run=task_run, verdict=outcome['verdict'], passed=outcome['passed'],
        metrics=outcome['metrics'], checks=outcome['checks'], junit_xml=xml,
    )
    return {**outcome, 'evaluation_id': evaluation.id, 'gate_id': gate.id}
