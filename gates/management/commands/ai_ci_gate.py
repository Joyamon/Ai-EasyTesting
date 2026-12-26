"""CI 门禁命令：离线回放 YAML 契约目录，输出 JUnit XML 与标准退出码。"""
from pathlib import Path
from typing import Dict, List

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test import override_settings

from evidence.verdict import (VERDICT_FAIL, VERDICT_PASS, VERDICT_UNKNOWN, completeness)
from execution.contracts import import_contract
from execution.replay import replay_contract
from gates.junit import junit_xml
from gates.rules import DEFAULT_RULES, evaluate_rules
from gates.models import QualityGate

EXIT_CODES = {VERDICT_PASS: 0, VERDICT_FAIL: 1, VERDICT_UNKNOWN: 2}


def load_contract_files(paths: List[str]) -> List[Dict]:
    files: List[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files.extend(sorted(path.rglob('*.yaml')) + sorted(path.rglob('*.yml')))
        elif path.is_file():
            files.append(path)
        else:
            raise CommandError(f'契约路径不存在: {raw}')
    contracts = []
    for path in files:
        data, errors = import_contract(path.read_text(encoding='utf-8'))
        if data is None:
            raise CommandError(f'契约 {path} 校验失败: {"; ".join(errors)}')
        contracts.append(data)
    return contracts


class Command(BaseCommand):
    help = 'CI 确定性回放 YAML 契约并输出门禁 JUnit XML（退出码 0=pass / 1=fail / 2=unknown）'

    def add_arguments(self, parser):
        parser.add_argument('--contracts', nargs='+', required=True,
                            help='YAML 契约文件或目录（可多个）')
        parser.add_argument('--base-url', default='', help='api_request 的基础 URL')
        parser.add_argument('--mode', default='mock', choices=['mock', 'hybrid', 'live'],
                            help='回放模式，默认 mock（离线确定性回放）')
        parser.add_argument('--allow-live', action='store_true',
                            help='显式允许 --mode hybrid/live 联网执行')
        parser.add_argument('--project-id', type=int, default=None,
                            help='可选：从指定项目读取启用的质量门禁规则')
        parser.add_argument('--gate-id', type=int, default=None, help='可选：指定启用的质量门禁 ID')
        parser.add_argument('--junit-out', default='', help='JUnit XML 输出路径（省略则打印到 stdout）')

    def handle(self, *args, **options):
        mode = options['mode']
        if mode != 'mock' and not options['allow_live']:
            raise CommandError(f'--mode {mode} 会联网，需显式传 --allow-live')
        contracts = load_contract_files(options['contracts'])
        if not contracts:
            raise CommandError('未找到任何 YAML 契约')

        replay = {**settings.AIQA['REPLAY'], 'MODE': mode}
        results = []
        with override_settings(AIQA={**settings.AIQA, 'REPLAY': replay}):
            for contract in contracts:
                outcome = replay_contract(contract, base_url=options['base_url'] or '')
                results.append({
                    'id': contract['id'], 'title': contract.get('title', contract['id']),
                    'priority': contract.get('priority', 'P2'),
                    'verdict': outcome['verdict'],
                    'completeness': outcome['completeness'],
                    'reason': '; '.join(str(r) for r in outcome['reasons']),
                })

        gate = None
        if options['project_id'] or options['gate_id']:
            qs = QualityGate.objects.filter(is_active=True)
            if options['gate_id']:
                qs = qs.filter(id=options['gate_id'])
            if options['project_id']:
                qs = qs.filter(project_id=options['project_id'])
            gate = qs.order_by('id').first()
            if gate is None:
                raise CommandError('未找到启用的质量门禁')
        rules = gate.rules or DEFAULT_RULES if gate else DEFAULT_RULES
        suite_name = gate.name if gate else 'Ai-EasyTesting CI'

        total = len(results)
        metrics = {
            'total': total,
            'passed': sum(1 for r in results if r['verdict'] == VERDICT_PASS),
            'failed': sum(1 for r in results if r['verdict'] == VERDICT_FAIL),
            'unknown': sum(1 for r in results if r['verdict'] == VERDICT_UNKNOWN),
            'p0_failed': sum(1 for r in results
                             if r['verdict'] == VERDICT_FAIL and r['priority'] == 'P0'),
            'evidence_completeness': sum(r['completeness'] for r in results) / total,
        }
        verdict = evaluate_rules(rules, metrics)
        final_verdict = verdict['verdict']
        # 证据不足不得静默绿灯；无显式失败时按 unknown 区分「证据缺口」与「产品缺陷」
        if metrics['unknown'] > 0:
            final_verdict = VERDICT_UNKNOWN if metrics['failed'] == 0 else VERDICT_FAIL
        xml = junit_xml(suite_name, results)
        if options['junit_out']:
            Path(options['junit_out']).write_text(xml, encoding='utf-8')
            summary_stream = self.stdout
        else:
            self.stdout.write(xml)
            summary_stream = self.stderr
        summary_stream.write(f"CI 门禁: {final_verdict} | pass={metrics['passed']} "
                             f"fail={metrics['failed']} unknown={metrics['unknown']} | mode={mode}")
        for check in verdict['checks']:
            if not check['ok']:
                self.stderr.write(f"  [未通过] {check['rule']}: {check['detail']}")
        exit_code = EXIT_CODES.get(final_verdict, 2)
        if exit_code:
            raise SystemExit(exit_code)
