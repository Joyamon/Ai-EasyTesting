"""P3：探索式测试、缺陷自动复现/提单与 MCP 自助验证闭环测试。"""
import json
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from agents.implementations import classify_failure
from evidence.verdict import VERDICT_FAIL, VERDICT_PASS, VERDICT_UNKNOWN
from execution.contracts import SCHEMA_VERSION, export_contract
from mcp_server.protocol import handle_request


def _smoke_contract(cid='P3-SMOKE-001', expected='a'):
    return {
        'schemaVersion': SCHEMA_VERSION, 'id': cid, 'title': 'P3 确定性冒烟',
        'priority': 'P0', 'status': 'draft',
        'steps': [
            {'action': 'set_var', 'name': 'var', 'value': 'a'},
            {'action': 'assert', 'name': '校验', 'variable': 'var', 'expected': expected},
        ],
    }


class P3ExplorationAndDefectTests(TestCase):
    """锁定 R1–R4 与审计加固口径：草案不自动执行、二次复现、脱敏、隔离与自助验证。"""

    def setUp(self):
        from execution.models import CaseContract
        from orchestration.models import Project, Requirement

        self.project = Project.objects.create(name='P3 探索项目')
        self.req = Requirement.objects.create(
            project=self.project, title='订单提交', content='用户提交订单后看到欢迎语',
        )
        self.contract = CaseContract.objects.create(
            project=self.project, contract_id='P3-SMOKE-001', title='P3 确定性冒烟',
            priority='P0', status='active', source='manual',
            yaml_content=export_contract(_smoke_contract(expected='b')),
            requirement=self.req,
        )

    def test_exploration_compiles_draft_without_auto_executing(self):
        """R1 + 审计阻断项：探索草案只落库待审，绝不参与本次回放或提单。"""
        from defects.models import ExplorationRun
        from execution.models import CaseContract

        result = self._run_exploration(
            role='qa', goal='提交订单表单', contract_ids=['P3-SMOKE-001'],
            actions=[
                {'action': 'ui_fill', 'locator': 'xpath=//input[@id="user"]', 'value': 'alice'},
                {'action': 'ui_click', 'locator': 'xpath=//button[@id="submit_btn"]'},
            ],
        )
        # actions 与 contract_ids 互斥，明确拒绝而非静默回退
        self.assertEqual(result['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(result['compiled_contracts'], [])
        self.assertEqual(result['contracts'], [])

        result = self._run_exploration(
            role='qa', goal='订单提交',
            actions=[
                {'action': 'ui_fill', 'locator': 'xpath=//input[@id="user"]', 'value': 'alice'},
                {'action': 'ui_click', 'locator': 'xpath=//button[@id="submit_btn"]'},
            ],
        )
        self.assertEqual(result['llm_calls'], 0)
        self.assertEqual(len(result['compiled_contracts']), 1)
        draft = CaseContract.objects.get(contract_id=result['compiled_contracts'][0])
        self.assertEqual(draft.status, 'draft')
        self.assertEqual(draft.requirement, self.req)
        # 草案不在参与巡检契约列表中，且未被回放；仅按 goal 命中既有已审契约
        self.assertNotIn(draft.contract_id, result['contracts'])
        self.assertEqual(result['contracts'], ['P3-SMOKE-001'])
        self.assertTrue(all(r['contract_id'] != draft.contract_id for r in result['replays']))
        run = ExplorationRun.objects.get(id=result['exploration_run_id'])
        self.assertEqual(run.contract, draft)
        self.assertEqual(run.contracts, ['P3-SMOKE-001'])
        self.assertEqual([r['contract_id'] for r in run.replays], ['P3-SMOKE-001'])
        from defects.models import Defect
        self.assertTrue(all(d.contract_id != draft.contract_id
                            for d in Defect.objects.filter(project=self.project)))

    def test_auto_triage_requires_second_reproduction_and_strong_fingerprint(self):
        """R2/R3 + 审计：256-bit 指纹保留 404/500 区分，原子计数，fixed 缺陷回归重开。"""
        from defects.models import Defect
        from defects.service import auto_triage_defect, defect_fingerprint, failure_reason
        from evidence.models import EvidenceBundle

        fp1 = defect_fingerprint(self.project.id, 'C-1', 'product_bug', 'HTTP 404 not found')
        fp2 = defect_fingerprint(self.project.id, 'C-1', 'product_bug', 'HTTP 500 not found')
        self.assertEqual(len(fp1), 64)
        self.assertNotEqual(fp1, fp2)
        self.assertEqual(
            defect_fingerprint(self.project.id, 'C-1', 'env_issue', 'order 12345 timeout'),
            defect_fingerprint(self.project.id, 'C-1', 'env_issue', 'order 67890 timeout'),
        )
        self.assertEqual(
            defect_fingerprint(self.project.id, 'C-1', 'env_issue', 'https://a/1 failed'),
            defect_fingerprint(self.project.id, 'C-1', 'env_issue', 'https://b/2 failed'),
        )

        bundle = EvidenceBundle.objects.create(
            project=self.project, contract=self.contract, verdict=VERDICT_FAIL,
            completeness=1.0,
            reasons=['校验: 执行失败 (failed)'],
            steps=[{'name': '校验', 'status': 'failed',
                    'error': 'ConnectionError: 127.0.0.1:9 refused'}],
        )
        self.assertIn('ConnectionError', failure_reason(bundle))

        with mock.patch('defects.service.replay_contract') as replay:
            replay.side_effect = [
                {'verdict': VERDICT_FAIL, 'reasons': ['校验: 执行失败 (failed)'],
                 'steps': [{'name': '校验', 'status': 'failed',
                            'error': 'ConnectionError: refused'}],
                 'completeness': 1.0},
                {'verdict': VERDICT_PASS, 'reasons': [], 'steps': [], 'completeness': 1.0},
            ]
            flaky = self._run_exploration(contract_ids=['P3-SMOKE-001'])
        self.assertEqual(flaky['verdict'], VERDICT_PASS)
        self.assertEqual(flaky['defects'], [])
        self.assertEqual(flaky['skipped_flaky'], ['P3-SMOKE-001'])
        self.assertEqual(Defect.objects.filter(project=self.project).count(), 0)

        first, created = auto_triage_defect(
            self.project, self.contract, 'ConnectionError: 12345 refused', evidence=bundle)
        second, created2 = auto_triage_defect(
            self.project, self.contract, 'ConnectionError: 67890 refused', evidence=bundle)
        self.assertTrue(created and not created2)
        self.assertEqual(first.id, second.id)
        self.assertEqual(second.occurrences, 2)
        self.assertEqual(first.category, 'env_issue')
        self.assertTrue(first.reproduction)

        first.status = 'fixed'
        first.save(update_fields=['status'])
        third, created3 = auto_triage_defect(
            self.project, self.contract, 'ConnectionError: 99999 refused', evidence=bundle)
        self.assertFalse(created3)
        self.assertEqual(third.occurrences, 3)
        self.assertEqual(third.status, 'open')

    def test_env_issue_and_missing_goal_do_not_file_or_fallback(self):
        """审计：环境异常不自动提产品缺陷；goal 无匹配不静默回退角色全量。"""
        from defects.models import Defect

        with mock.patch('defects.service.replay_contract') as replay:
            replay.side_effect = [
                {'verdict': VERDICT_FAIL, 'reasons': ['ConnectionError: refused'],
                 'steps': [], 'completeness': 1.0},
                {'verdict': VERDICT_FAIL, 'reasons': ['ConnectionError: refused'],
                 'steps': [], 'completeness': 1.0},
            ]
            outcome = self._run_exploration(contract_ids=['P3-SMOKE-001'])
        self.assertEqual(outcome['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(outcome['environment_issues'], ['P3-SMOKE-001'])
        self.assertEqual(outcome['defects'], [])
        self.assertEqual(Defect.objects.filter(project=self.project).count(), 0)

        goal_outcome = self._run_exploration(goal='完全不存在的业务目标XYZ')
        self.assertEqual(goal_outcome['contracts'], [])
        self.assertEqual(goal_outcome['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(goal_outcome['selection_strategy'], 'goal_match')

        missing = self._run_exploration(contract_ids=['NOT-EXIST-999'])
        self.assertEqual(missing['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(missing['contracts'], [])

    def test_redaction_and_manual_report_provenance(self):
        """审计：证据/复现步骤/巡检记录全链路脱敏；人工上报标记 auto_created=False。"""
        from defects.models import Defect
        from defects.service import auto_triage_defect
        from evidence.models import EvidenceBundle

        secret = 'sk-1234567890abcdef1234567890abcdef'
        bundle = EvidenceBundle.objects.create(
            project=self.project, contract=self.contract, verdict=VERDICT_FAIL,
            completeness=1.0, reasons=[f'Authorization: Bearer {secret}'],
            steps=[{'name': '校验', 'status': 'failed',
                    'error': f'token={secret} leaked', 'state': {'api_key': secret}}],
        )
        defect, _ = auto_triage_defect(
            self.project, self.contract, f'token={secret}', evidence=bundle)
        defect.refresh_from_db()
        self.assertNotIn(secret, defect.reason)
        self.assertNotIn(secret, defect.title)
        # 即便历史证据包含未脱敏数据，缺陷复现步骤也必须脱敏后才落库。
        self.assertNotIn(secret, json.dumps(defect.reproduction, ensure_ascii=False))
        from defects.service import _record_evidence
        clean = _record_evidence(self.project, self.contract, {
            'verdict': VERDICT_FAIL, 'completeness': 1.0,
            'reasons': [f'Authorization: Bearer {secret}'],
            'steps': [{'name': '校验', 'error': f'token={secret}',
                       'state': {'api_key': secret}, 'console': [f'Bearer {secret}']}],
        })
        clean.refresh_from_db()
        self.assertNotIn(secret, json.dumps(clean.reasons, ensure_ascii=False))
        self.assertNotIn(secret, json.dumps(clean.steps, ensure_ascii=False))

        api = APIClient()
        resp = api.post('/api/v1/defects/report/', {
            'project_id': self.project.id, 'contract_id': 'P3-SMOKE-001',
            'reason': f'LocatorNotFound: submit 元素未找到 token={secret}',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['category'], 'stale_case')
        self.assertFalse(resp.data['auto_created'])
        self.assertNotIn(secret, json.dumps(resp.data, ensure_ascii=False))
        self.assertEqual(Defect.objects.filter(project=self.project, auto_created=False).count(), 1)

    def test_api_project_isolation_and_task_run_provenance(self):
        """审计：无 project_id 不跨项目读取；畸形 id 返回 400；TaskRun 关联且终态落库。"""
        from defects.models import Defect, ExplorationRun
        from orchestration.models import Project, TaskRun

        other = Project.objects.create(name='其他项目')
        api = APIClient()
        payload = {'project_id': self.project.id, 'contract_id': 'P3-SMOKE-001',
                   'reason': 'LocatorNotFound: submit 元素未找到'}
        resp = api.post('/api/v1/defects/report/', payload, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        resp2 = api.post('/api/v1/defects/report/', payload, format='json')
        self.assertEqual(resp2.status_code, 200, resp2.data)
        self.assertEqual(resp2.data['occurrences'], 2)
        self.assertEqual(api.get('/api/v1/defects/').data['count'], 0)
        self.assertEqual(api.get(f'/api/v1/defects/?project_id={other.id}').data['count'], 0)
        self.assertEqual(api.get('/api/v1/defects/?project_id=abc').status_code, 400)
        self.assertEqual(api.post('/api/v1/defects/report/',
                                  {'project_id': 'abc', 'reason': 'x'}, format='json').status_code,
                         404)

        run = api.post('/api/v1/exploration/run/',
                       {'project_id': self.project.id, 'role': 'developer',
                        'contract_ids': ['P3-SMOKE-001']}, format='json')
        self.assertEqual(run.status_code, 200, run.data)
        self.assertEqual(run.data['llm_calls'], 0)
        er = ExplorationRun.objects.get(id=run.data['exploration_run_id'])
        self.assertEqual(er.task_run_id, run.data['task_run_id'])
        tr = TaskRun.objects.get(id=run.data['task_run_id'])
        self.assertNotEqual(tr.status, 'running')
        self.assertEqual(tr.verdict, run.data['verdict'])
        self.assertEqual(api.get(f'/api/v1/exploration-runs/?project_id={self.project.id}').status_code,
                         200)
        self.assertEqual(api.get('/api/v1/exploration-runs/').data['count'], 0)
        self.assertEqual(Defect.objects.filter(project=self.project).count(), 2)
        self.assertEqual(Defect.objects.filter(project=self.project, auto_created=False).count(), 1)
        self.assertEqual(Defect.objects.filter(project=self.project, auto_created=True).count(), 1)

    def test_mcp_p3_tools_and_change_scope_isolation(self):
        """R4 + 审计：14 工具、严格 project_id、MCP 人工提单与变更验证只使用本次证据。"""
        from defects.models import Defect
        from evidence.models import EvidenceBundle
        from gates.models import QualityGate

        tools = handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}})
        names = {t['name'] for t in tools['result']['tools']}
        self.assertGreaterEqual(len(names), 14)
        self.assertTrue({'generate_contract', 'compile_exploration', 'run_exploration',
                         'list_defects', 'create_defect', 'verify_change'} <= names)
        self.assertNotIn('confirm',
                         next(t for t in tools['result']['tools']
                              if t['name'] == 'run_exploration')['inputSchema']['properties'])

        def call(name, args):
            resp = handle_request({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                                   'params': {'name': name, 'arguments': args}})['result']
            return json.loads(resp['content'][0]['text']), resp.get('isError', False)

        compiled, err = call('compile_exploration', {
            'goal': '提交订单', 'actions': [{'action': 'ui_click', 'locator': 'xpath=//button[@id="s"]'}],
        })
        self.assertFalse(err)
        self.assertEqual(compiled['status'], 'draft')
        self.assertTrue(compiled['review_required'])

        generated, err = call('generate_contract', {'project_id': self.project.id,
                                                    'requirement_text': '提交订单返回成功'})
        self.assertFalse(err)
        self.assertEqual(generated['source'], 'rule_based')

        created, err = call('create_defect', {
            'project_id': self.project.id, 'reason': 'LocatorNotFound: 提交按钮缺失',
        })
        self.assertFalse(err)
        self.assertTrue(created['created'])
        defect = Defect.objects.get(id=created['id'])
        self.assertFalse(defect.auto_created)

        listed, err = call('list_defects', {'project_id': self.project.id})
        self.assertFalse(err)
        self.assertEqual(len(listed), 1)
        _, err = call('list_defects', {})
        self.assertTrue(err)
        _, err = call('run_exploration', {'project_id': 'not-a-number'})
        self.assertTrue(err)
        _, err = call('verify_change', {'project_id': True})
        self.assertTrue(err)

        # 项目内已有历史失败证据与严格门禁；本次仅验证一个通过契约，不应被历史证据污染。
        EvidenceBundle.objects.create(
            project=self.project, contract=self.contract, verdict=VERDICT_FAIL,
            completeness=1.0, reasons=['历史失败'],
        )
        QualityGate.objects.create(
            project=self.project, name='严格门禁', is_active=True,
            rules={'min_pass_rate': 0.99, 'max_unknown_rate': 0.0},
        )
        passing = self.contract
        passing.yaml_content = export_contract(_smoke_contract(expected='a'))
        passing.save(update_fields=['yaml_content'])
        verified, err = call('verify_change', {
            'project_id': self.project.id, 'contract_ids': ['P3-SMOKE-001'],
        })
        self.assertFalse(err)
        self.assertEqual(verified['llm_calls'], 0)
        self.assertEqual(verified['verdict'], VERDICT_PASS)
        self.assertEqual(verified['metrics']['total'], 1)
        self.assertEqual(verified['metrics']['failed'], 0)
        self.assertIn('tests="1"', verified['junit'])
        self.assertIn('failures="0"', verified['junit'])

    def test_classify_failure_distinguishes_network_and_locator_timeout(self):
        """审计：locator 操作期间的传输异常不能归为 stale_case。"""
        self.assertEqual(classify_failure('Locator.click: ConnectionError: refused'), 'env_issue')
        self.assertEqual(classify_failure('Locator.click: Timeout 10000ms exceeded while waiting for locator'),
                         'stale_case')
        self.assertEqual(classify_failure('page.goto: Timeout 30000ms exceeded'), 'env_issue')
        self.assertEqual(classify_failure('AssertionError: expected 201 got 500'), 'product_bug')

    def test_invalid_service_inputs_are_rejected(self):
        from defects.service import auto_triage_defect, run_exploration, verify_change

        self.assertEqual(run_exploration(self.project, role='admin')['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(run_exploration(self.project, contract_ids=[123])['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(verify_change(self.project, contract_ids=[None])['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(verify_change(self.project, base_url='file:///C:/Windows/win.ini')['verdict'],
                         VERDICT_UNKNOWN)
        with self.assertRaises(ValueError):
            auto_triage_defect(self.project, self.contract, 'x', severity='P9')

    @override_settings(AIQA={**settings.AIQA,
                             'UI': {**settings.AIQA['UI'], 'ALLOW_FILE': True},
                             'REPLAY': {**settings.AIQA['REPLAY'], 'MODE': 'live'}})
    def test_e2e_ui_stale_locator_auto_files_defect(self):
        from defects.models import Defect
        from execution.contracts import import_contract
        from execution.models import CaseContract

        raw = (Path(settings.BASE_DIR) / 'contracts' / 'UI-ORDER-001.yaml').read_text(encoding='utf-8')
        data, errors = import_contract(raw)
        self.assertFalse(errors, errors)
        contract = CaseContract.objects.create(
            project=self.project, contract_id=data['id'], title=data['title'],
            priority='P0', status='active', source='manual', yaml_content=raw,
        )
        v2 = (Path(settings.BASE_DIR) / 'demo' / 'ui_order_form_v2.html').as_uri()
        result = self._run_exploration(contract_ids=[contract.contract_id], base_url=v2)
        self.assertEqual(result['llm_calls'], 0)
        self.assertEqual(result['verdict'], VERDICT_FAIL)
        self.assertEqual(len(result['defects']), 1)
        defect = Defect.objects.get(id=result['defects'][0])
        self.assertEqual(defect.category, 'stale_case')
        self.assertTrue(defect.auto_created)
        self.assertEqual(defect.contract, contract)
        self.assertIn('点击提交订单', defect.reason)

    def _run_exploration(self, **kwargs):
        from defects.service import run_exploration
        return run_exploration(self.project, **kwargs)
