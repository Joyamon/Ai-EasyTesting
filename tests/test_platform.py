"""五层架构与 P0 端到端闭环测试。"""
import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from evidence.verdict import completeness, evaluate_steps, VERDICT_FAIL, VERDICT_PASS, VERDICT_UNKNOWN
from execution.contracts import SCHEMA_VERSION, export_contract, import_contract, validate_contract
from execution.replay import replay_contract
from gates.junit import junit_xml
from gates.rules import evaluate_rules
from knowledge.document_parser import parse_document
from knowledge.retrieval import chunk_text, hash_embedding, HybridRetriever
from mcp_server.protocol import handle_request
from model_gateway.safety import BudgetGuard, redact_sensitive


def sample_contract():
    return {
        'schemaVersion': SCHEMA_VERSION,
        'id': 'TC-AUTH-001', 'title': '登录成功返回令牌', 'priority': 'P0',
        'source': 'manual', 'status': 'draft',
        'steps': [{
            'action': 'api_request', 'name': '提交登录', 'method': 'POST',
            'url': '/api/login', 'body': {'username': 'demo', 'password': 'secret'},
            'expect': {'status_code': 200, 'json_path': 'token'},
            'extract': {'auth_token': 'token'},
        }],
    }


class ContractTests(SimpleTestCase):
    def test_valid_and_roundtrip(self):
        ok, errors = validate_contract(sample_contract())
        self.assertTrue(ok, errors)
        restored, errors = import_contract(export_contract(sample_contract()))
        self.assertEqual(errors, [])
        self.assertEqual(restored['id'], 'TC-AUTH-001')

    def test_invalid_fields_rejected(self):
        ok, errors = validate_contract({'title': '无编号'})
        self.assertFalse(ok)
        self.assertIn('schemaVersion', ' '.join(errors))
        self.assertIn('steps', ' '.join(errors))

    def test_unknown_action_rejected(self):
        data = sample_contract()
        data['steps'][0]['action'] = 'drop_database'
        ok, errors = validate_contract(data)
        self.assertFalse(ok)
        self.assertIn('action', ' '.join(errors))


class EvidenceTests(SimpleTestCase):
    def test_empty_is_unknown(self):
        self.assertEqual(evaluate_steps([])[0], VERDICT_UNKNOWN)

    def test_missing_evidence_is_unknown(self):
        steps = [{'name': 's1', 'status': 'passed', 'screenshot': '', 'http': {}}]
        self.assertEqual(evaluate_steps(steps, True)[0], VERDICT_UNKNOWN)
        self.assertEqual(completeness(steps), 0.0)

    def test_failed_step_is_fail(self):
        steps = [{'name': 's1', 'status': 'failed', 'http': {'status': 500}}]
        self.assertEqual(evaluate_steps(steps, True)[0], VERDICT_FAIL)

    def test_complete_passed_is_pass(self):
        steps = [{'name': 's1', 'status': 'passed', 'http': {'status': 200}}]
        self.assertEqual(evaluate_steps(steps, True), (VERDICT_PASS, []))
        self.assertEqual(completeness(steps), 1.0)


class ReplayTests(SimpleTestCase):
    def test_zero_llm_replay_and_extraction(self):
        resp = mock.Mock(status_code=200, text='{"token": "abc"}')
        resp.json.return_value = {'token': 'abc'}
        with mock.patch('execution.registry.requests.request', return_value=resp) as req, \
             mock.patch('model_gateway.gateway.ModelGateway.call',
                        side_effect=AssertionError('CI 回放禁止调用模型')):
            outcome = replay_contract(sample_contract(), base_url='http://localhost:8000')
        self.assertEqual(outcome['verdict'], VERDICT_PASS)
        self.assertEqual(outcome['llm_calls'], 0)
        self.assertEqual(outcome['variables']['auth_token'], 'abc')
        self.assertEqual(req.call_count, 1)

    def test_ui_action_is_unknown_not_silent_pass(self):
        data = sample_contract()
        data['steps'] = [{'action': 'ui_click', 'name': '点击登录'}]
        outcome = replay_contract(data)
        self.assertEqual(outcome['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(outcome['llm_calls'], 0)


class GatewaySafetyTests(SimpleTestCase):
    def test_redact_sensitive(self):
        text = '{"password": "p@ss123", "token": "abc.def", "note": "hello"}'
        safe = redact_sensitive(text, ['password', 'token'])
        self.assertNotIn('p@ss123', safe)
        self.assertNotIn('abc.def', safe)
        self.assertIn('hello', safe)

    def test_budget_guard(self):
        guard = BudgetGuard(10)
        self.assertTrue(guard.allow('short'))
        self.assertFalse(guard.allow('a' * 200))


class KnowledgeTests(SimpleTestCase):
    def test_parse_and_chunk(self):
        self.assertIn('登录', parse_document('req.md', '# 登录\n需求'))
        self.assertEqual(len(chunk_text('段落一\n\n段落二', 800)), 1)

    def test_hybrid_retriever_ranks_relevant(self):
        docs = [
            {'text': '登录接口返回 token 与过期时间'},
            {'text': '购物车结算与优惠券规则'},
        ]
        for d in docs:
            d['embedding'] = hash_embedding(d['text'], 64)
        ranked = HybridRetriever(64).rank('登录 token 过期', docs, top_k=2)
        self.assertIn('登录', ranked[0][0]['text'])


class AgentTests(SimpleTestCase):
    def test_generator_rule_based_draft(self):
        from agents.implementations import GeneratorAgent
        result = GeneratorAgent().run({
            'mode': 'rule_based', 'requirement_text': '用户登录成功返回令牌。密码错误返回 401。',
            'requirement_id': 1,
        })
        self.assertEqual(result['verdict'], VERDICT_PASS)
        self.assertTrue(result['review_required'])
        self.assertEqual(result['contracts'][0]['source'], 'rule_based')
        self.assertEqual(result['contracts'][0]['status'], 'draft')

    def test_generator_llm_unconfigured_returns_unknown(self):
        from agents.implementations import GeneratorAgent
        with mock.patch('model_gateway.gateway.ModelGateway.is_configured', return_value=False):
            result = GeneratorAgent().run({'mode': 'llm', 'requirement_text': '某需求'})
        self.assertEqual(result['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(result['contracts'], [])

    def test_analyzer_clusters_and_classifies(self):
        from agents.implementations import AnalyzerAgent
        result = AnalyzerAgent().run({'failures': [
            {'error': 'ConnectionError: timeout', 'endpoint': '/api/a'},
            {'error': 'ConnectionError: timeout', 'endpoint': '/api/a'},
            {'error': 'LocatorNotFound: submit', 'endpoint': '/login'},
        ]})
        self.assertEqual(len(result['clusters']), 2)
        categories = {c['category'] for c in result['clusters']}
        self.assertEqual(categories, {'env_issue', 'stale_case'})

    def test_healer_requires_verification(self):
        from agents.implementations import HealerAgent
        result = HealerAgent().run({'original_locator': '//button[@id="old"]',
                                    'suggested_locator': 'text=登录', 'strategy': 'text',
                                    'verified': False})
        self.assertEqual(result['verdict'], VERDICT_UNKNOWN)
        result = HealerAgent().run({'original_locator': '//button[@id="old"]',
                                    'suggested_locator': 'text=登录', 'strategy': 'text',
                                    'verified': True})
        self.assertEqual(result['verdict'], VERDICT_PASS)

    def test_contract_key_ignores_database_pk_and_blank(self):
        from agents.implementations import _contract_key, OptimizerAgent, PlannerAgent

        self.assertEqual(_contract_key({'id': 1, 'contract_id': 'RULE-001'}), 'RULE-001')
        self.assertEqual(_contract_key({'id': 'RULE-002'}), 'RULE-002')
        self.assertIsNone(_contract_key({'id': 1}))
        self.assertIsNone(_contract_key({'id': 1, 'contract_id': ''}))
        self.assertIsNone(_contract_key({'id': 1, 'contract_id': 7}))

        unkeyed = [{'id': 3, 'contract_id': '', 'priority': 'P0'}]
        planned = PlannerAgent().run({'contracts': unkeyed})
        self.assertEqual(planned['selected_ids'], [])
        self.assertIn('1', planned['reasons'][0])
        optimized = OptimizerAgent().run({'contracts': unkeyed})
        self.assertEqual(optimized['duplicate_ids'], [])
        self.assertIn('1', optimized['reasons'][0])


class GateTests(SimpleTestCase):
    def test_gate_rules_and_junit(self):
        metrics = {'total': 10, 'passed': 10, 'failed': 0, 'unknown': 0,
                   'p0_failed': 0, 'evidence_completeness': 1.0}
        result = evaluate_rules({
            'min_pass_rate': 0.95, 'max_unknown_rate': 0.05,
            'forbid_p0_failure': True, 'require_evidence': True,
        }, metrics)
        self.assertEqual(result['verdict'], VERDICT_PASS)
        self.assertTrue(result['passed'])

        metrics['evidence_completeness'] = 0.0
        self.assertEqual(evaluate_rules({'require_evidence': True}, metrics)['verdict'], VERDICT_UNKNOWN)
        metrics['p0_failed'] = 1
        self.assertEqual(evaluate_rules({'forbid_p0_failure': True}, metrics)['verdict'], VERDICT_FAIL)
        self.assertIn('tests="1"', junit_xml('PR', [{'id': 'TC-1', 'verdict': VERDICT_PASS}]))


class MCPTests(SimpleTestCase):
    def test_protocol(self):
        init = handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}})
        self.assertEqual(init['result']['serverInfo']['name'], 'ai-easytesting')
        tools = handle_request({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}})
        self.assertGreaterEqual(len(tools['result']['tools']), 8)
        err = handle_request({'jsonrpc': '2.0', 'id': 3, 'method': 'bad', 'params': {}})
        self.assertEqual(err['error']['code'], -32601)
        call = handle_request({'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
                               'params': {'name': 'validate_contract',
                                          'arguments': {'contract': sample_contract()}}})
        self.assertTrue(json.loads(call['result']['content'][0]['text'])['valid'])


class PipelineE2ETests(TestCase):
    """P0 端到端闭环：需求 -> RAG -> 生成契约 -> 回放 -> 证据 -> 门禁。"""

    def setUp(self):
        self.user = User.objects.create_user('qa', password='TestPass12345!')
        self.api = APIClient()
        self.api.force_authenticate(self.user)
        from orchestration.models import Project, Requirement
        from gates.models import QualityGate

        self.project = Project.objects.create(name='AIQA 闭环演示', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='登录签发令牌',
            content='用户输入正确用户名密码后登录成功并返回 token。密码为空时返回参数错误。',
        )
        from knowledge.services import KnowledgeService
        KnowledgeService.ingest(self.project, '登录接口规范',
                                'POST /api/login 返回 token，密码不能为空，错误码 401。', 'spec')
        self.gate = QualityGate.objects.create(
            project=self.project, name='PR 门禁', gate_type='pr',
            rules={'min_pass_rate': 0.95, 'forbid_p0_failure': True,
                   'require_evidence': True, 'min_evidence_completeness': 0.9},
        )

    def test_full_pipeline_and_api(self):
        from evidence.models import EvidenceBundle
        from execution.models import CaseContract
        from gates.models import GateEvaluation
        from orchestration.models import TaskRun

        resp = self.api.post('/api/v1/pipeline/run/', {
            'project_id': self.project.id,
            'requirement_id': self.requirement.id,
            'mode': 'rule_based',
            'gate_id': self.gate.id,
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['generation']['verdict'], VERDICT_PASS)
        self.assertGreater(len(resp.data['generation']['created_contracts']), 0)
        self.assertTrue(all(item['verdict'] == VERDICT_PASS for item in resp.data['replays']))
        self.assertEqual(resp.data['gate']['verdict'], VERDICT_PASS)
        self.assertTrue(resp.data['gate']['passed'])
        self.assertEqual(EvidenceBundle.objects.filter(project=self.project).count(),
                         CaseContract.objects.filter(project=self.project).count())
        self.assertEqual(GateEvaluation.objects.filter(gate=self.gate).count(), 1)
        # 1 次生成 + 2 次契约回放 + 1 次门禁评估 = 4
        self.assertEqual(TaskRun.objects.filter(project=self.project).count(), 4)

        # 知识检索与 MCP HTTP 端点
        search = self.api.get(f'/api/v1/knowledge/search/?project_id={self.project.id}&q=token')
        self.assertGreater(len(search.data['hits']), 0)
        mcp = self.api.post('/api/v1/mcp/', {
            'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': 'list_contracts', 'arguments': {'project_id': self.project.id}},
        }, format='json')
        self.assertIn('RULE-', mcp.data['result']['content'][0]['text'])

    def test_pipeline_gate_junit_has_case_details(self):
        from evidence.models import EvidenceBundle
        from execution.models import CaseContract
        from gates.models import GateEvaluation

        payload = {'project_id': self.project.id, 'requirement_id': self.requirement.id,
                   'mode': 'rule_based', 'gate_id': self.gate.id}
        self.api.post('/api/v1/pipeline/run/', payload, format='json')
        # 重复执行闭环不得累积旧证据包对应的用例
        self.api.post('/api/v1/pipeline/run/', payload, format='json')
        evaluation = GateEvaluation.objects.filter(gate=self.gate).latest('id')
        xml = evaluation.junit_xml
        self.assertIn('tests="2"', xml)
        for cid in ('RULE-001', 'RULE-002'):
            self.assertIn(f'[{cid}]', xml)
        self.assertEqual(evaluation.task_run.task_type, 'gate')
        self.assertEqual(evaluation.metrics['total'], 2)

        # 未传 results 时按每契约最新证据包生成明细；显式传 [] 时保留空套件语义
        auto = self.api.post(f'/api/v1/gates/{self.gate.id}/evaluate/', {}, format='json')
        self.assertEqual(auto.status_code, 200)
        self.assertIn('tests="2"', GateEvaluation.objects.get(id=auto.data['evaluation_id']).junit_xml)
        empty = self.api.post(f'/api/v1/gates/{self.gate.id}/evaluate/', {'results': []}, format='json')
        self.assertEqual(empty.status_code, 200)
        self.assertIn('tests="0"', GateEvaluation.objects.get(id=empty.data['evaluation_id']).junit_xml)
        invalid = self.api.post(f'/api/v1/gates/{self.gate.id}/evaluate/', {'results': ''}, format='json')
        self.assertEqual(invalid.status_code, 400)

        # 失败证据必须映射为 <failure>，不得静默绿灯
        EvidenceBundle.objects.create(
            project=self.project, contract=CaseContract.objects.get(project=self.project, contract_id='RULE-001'),
            verdict=VERDICT_FAIL, completeness=1.0, reasons=[{'code': 500}],
        )
        failed = self.api.post(f'/api/v1/gates/{self.gate.id}/evaluate/', {}, format='json')
        failed_xml = GateEvaluation.objects.get(id=failed.data['evaluation_id']).junit_xml
        self.assertIn('failures="1"', failed_xml)
        self.assertIn('<failure message=', failed_xml)

    def test_contract_id_semantics_across_api_and_agents(self):
        from agents.implementations import OptimizerAgent, PlannerAgent
        from execution.models import CaseContract

        self.api.post('/api/v1/pipeline/run/', {
            'project_id': self.project.id, 'requirement_id': self.requirement.id,
            'mode': 'rule_based', 'gate_id': self.gate.id,
        }, format='json')
        CaseContract.objects.filter(project=self.project, contract_id='RULE-001').update(evidence_complete=True)
        contracts = self.api.get(f'/api/v1/contracts/?project_id={self.project.id}').data['results']
        evidence = self.api.get(f'/api/v1/evidence/?project_id={self.project.id}').data['results']

        planned = PlannerAgent().run({'contracts': contracts, 'requirement_id': self.requirement.id})
        self.assertEqual(set(planned['selected_ids']), {'RULE-001', 'RULE-002'})
        optimized = OptimizerAgent().run({'contracts': contracts, 'evidence': evidence})
        self.assertEqual(optimized['duplicate_ids'], [])
        self.assertEqual(optimized['missing_evidence_ids'], ['RULE-002'])

        self.assertTrue(all(e.get('contract_id', '').startswith('RULE-') for e in evidence))
        self.assertTrue(all(e.get('contract_title') for e in evidence))

