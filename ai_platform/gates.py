"""质量门禁引擎：基于测试运行结果与证据完整度输出 pass / fail / unknown。"""
from typing import Dict, List
from xml.sax.saxutils import escape

from .evidence import VERDICT_FAIL, VERDICT_PASS, VERDICT_UNKNOWN

DEFAULT_RULES = {
    'min_pass_rate': 0.95,
    'max_unknown_rate': 0.05,
    'forbid_p0_failure': True,
    'require_evidence': True,
    'min_evidence_completeness': 0.9,
    'min_coverage': 0.0,
    'max_flaky_rate': 0.05,
}


def evaluate_rules(rules: Dict, metrics: Dict) -> Dict:
    """只评估 rules 中显式声明的规则，其余不生效。"""
    checks: List[Dict] = []
    total = int(metrics.get('total') or 0)
    if total <= 0:
        return {
            'verdict': VERDICT_UNKNOWN,
            'passed': False,
            'checks': [{'rule': 'non_empty_results', 'ok': False, 'verdict': VERDICT_UNKNOWN,
                        'detail': '无可执行结果，无法判定'}],
            'metrics': metrics,
        }

    passed = int(metrics.get('passed') or 0)
    failed = int(metrics.get('failed') or 0)
    unknown = int(metrics.get('unknown') or 0)
    pass_rate = passed / total
    unknown_rate = unknown / total
    completeness = float(metrics.get('evidence_completeness') or 0.0)

    def add(rule: str, ok: bool, verdict_on_fail: str, detail: str):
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
        'verdict': verdict,
        'passed': verdict == VERDICT_PASS,
        'checks': checks,
        'metrics': {**metrics, 'pass_rate': pass_rate, 'unknown_rate': unknown_rate,
                    'failed': failed},
    }


def junit_xml(suite_name: str, results: List[Dict]) -> str:
    """生成标准 JUnit XML，供 Jenkins / GitHub Actions 等 CI 消费。"""
    total = len(results)
    failures = sum(1 for item in results if item.get('verdict') == VERDICT_FAIL)
    skipped = sum(1 for item in results if item.get('verdict') == VERDICT_UNKNOWN)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<testsuite name="{escape(suite_name)}" tests="{total}" '
        f'failures="{failures}" skipped="{skipped}">',
    ]
    for item in results:
        case_id = escape(str(item.get('id') or ''))
        title = escape(str(item.get('title') or case_id))
        verdict = item.get('verdict') or VERDICT_UNKNOWN
        duration = item.get('duration') or 0
        lines.append(
            f'  <testcase classname="ai_platform" name="{title} [{case_id}]" '
            f'time="{float(duration):.3f}">'
        )
        if verdict == VERDICT_FAIL:
            lines.append(f'    <failure message="{escape(str(item.get("reason") or "failed"))}"/>')
        elif verdict == VERDICT_UNKNOWN:
            lines.append(f'    <skipped message="{escape(str(item.get("reason") or "unknown"))}"/>')
        lines.append('  </testcase>')
    lines.append('</testsuite>')
    return '\n'.join(lines)
