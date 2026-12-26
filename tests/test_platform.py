"""五层架构与 P0 端到端闭环测试。"""
import json
import os
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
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


class OfflineReplayTests(SimpleTestCase):
    """P1 离线快照录制与确定性回放。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        replay = {**settings.AIQA['REPLAY'], 'MOCK_DIR': self.tmp.name, 'MODE': 'mock'}
        self.settings_override = override_settings(AIQA={**settings.AIQA, 'REPLAY': replay})
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

    def test_record_lookup_and_miss(self):
        from execution.mocks import get_registry

        registry = get_registry()
        path = registry.record('POST', 'http://svc/api/orders?b=2&a=1',
                               201, '{"order_no": "ORD-1"}', {'sku': 'A', 'qty': 1})
        self.assertTrue(os.path.exists(path))
        # 环境无关 + query/body 顺序无关
        hit = registry.lookup('POST', 'http://other-host:8080/api/orders?a=1&b=2',
                              {'qty': 1, 'sku': 'A'})
        self.assertEqual(hit.status_code, 201)
        self.assertEqual(hit.json()['order_no'], 'ORD-1')
        self.assertIsNone(registry.lookup('GET', 'http://svc/api/orders', {'sku': 'A'}))
        self.assertIsNone(registry.lookup('POST', 'http://svc/api/orders', {'sku': 'B'}))

    def test_params_and_query_encoding_do_not_collide(self):
        from execution.mocks import fingerprint, get_registry

        registry = get_registry()
        registry.record('GET', 'http://svc/api/orders', 200, '{"status": "paid"}',
                        params={'status': 'paid'})
        registry.record('GET', 'http://svc/api/orders', 200, '{"status": "cancelled"}',
                        params={'status': 'cancelled'})
        self.assertEqual(registry.lookup('GET', 'http://svc/api/orders',
                                         params={'status': 'paid'}).json()['status'], 'paid')
        self.assertEqual(registry.lookup('GET', 'http://svc/api/orders',
                                         params={'status': 'cancelled'}).json()['status'], 'cancelled')
        self.assertNotEqual(fingerprint('GET', 'http://svc/api?a=1%26b=2'),
                            fingerprint('GET', 'http://svc/api?a=1&b=2'))

    @staticmethod
    def _order_contract():
        return {
            'schemaVersion': SCHEMA_VERSION, 'id': 'API-ORDER-001',
            'title': '创建订单返回 201', 'priority': 'P0', 'steps': [
                {'action': 'api_request', 'name': '创建订单', 'method': 'POST',
                 'url': 'http://127.0.0.1:9/api/orders', 'body': {'sku': 'A', 'qty': 1},
                 'expect': {'status_code': 201, 'json_path': 'order_no'},
                 'extract': {'order_no': 'order_no'}},
                {'action': 'assert', 'name': '校验订单号', 'variable': 'order_no',
                 'expected': 'ORD-1'},
            ],
        }

    def test_mock_replay_uses_snapshot_without_network(self):
        from execution.mocks import get_registry
        from execution.replay import replay_contract

        c = self._order_contract()
        get_registry().record('POST', c['steps'][0]['url'], 201, '{"order_no": "ORD-1"}',
                              c['steps'][0]['body'])
        with mock.patch('execution.registry.requests.request',
                        side_effect=AssertionError('mock 模式禁止联网')):
            outcome = replay_contract(c)
        self.assertEqual(outcome['verdict'], VERDICT_PASS)
        self.assertEqual(outcome['llm_calls'], 0)
        self.assertTrue(outcome['steps'][0]['http']['mock'])
        self.assertEqual(outcome['steps'][0]['http']['status'], 201)
        self.assertEqual(outcome['variables']['order_no'], 'ORD-1')

    def test_mock_miss_is_unknown(self):
        from execution.replay import replay_contract

        replay = {**settings.AIQA['REPLAY'], 'MODE': 'mock'}
        contract = {**self._order_contract(), 'steps': self._order_contract()['steps'][:1]}
        with override_settings(AIQA={**settings.AIQA, 'REPLAY': replay}), \
             mock.patch('execution.registry.requests.request',
                        side_effect=AssertionError('mock 模式禁止联网')):
            outcome = replay_contract(contract)
        self.assertEqual(outcome['verdict'], VERDICT_UNKNOWN)
        self.assertEqual(outcome['steps'][0]['status'], 'unknown')
        self.assertEqual(outcome['llm_calls'], 0)

    def test_hybrid_auto_record_sanitizes_and_skips_errors(self):
        from execution.mocks import get_registry
        from execution.replay import replay_contract

        replay = {**settings.AIQA['REPLAY'], 'MODE': 'hybrid', 'AUTO_RECORD': True}
        resp = mock.Mock(status_code=201, text='{"order_no": "ORD-1", "token": "secret-abc"}')
        resp.json.return_value = {'order_no': 'ORD-1', 'token': 'secret-abc'}
        resp.headers = {'Set-Cookie': 'sid=xyz', 'Content-Type': 'application/json'}
        with override_settings(AIQA={**settings.AIQA, 'REPLAY': replay}), \
             mock.patch('execution.registry.requests.request', return_value=resp) as req:
            outcome = replay_contract(self._order_contract())
        self.assertEqual(outcome['verdict'], VERDICT_PASS)
        self.assertFalse(outcome['steps'][0]['http']['mock'])
        self.assertEqual(req.call_count, 1)
        c = self._order_contract()
        hit = get_registry().lookup('POST', c['steps'][0]['url'], c['steps'][0]['body'])
        self.assertEqual(hit.status_code, 201)
        raw = (Path(self.tmp.name) / f"{get_registry().fingerprint('POST', c['steps'][0]['url'], c['steps'][0]['body'])}.json").read_text(encoding='utf-8')
        self.assertNotIn('secret-abc', raw)
        self.assertNotIn('sid=xyz', raw)
        self.assertIn('<REDACTED>', raw)
        # 第二次回放命中快照，零网络调用
        with mock.patch('execution.registry.requests.request',
                        side_effect=AssertionError('命中快照不应联网')):
            second = replay_contract(c)
        self.assertEqual(second['verdict'], VERDICT_PASS)
        self.assertTrue(second['steps'][0]['http']['mock'])

        # 5xx 响应不得固化为快照
        bad = mock.Mock(status_code=500, text='server error')
        bad.json.return_value = {}
        bad.headers = {}
        bad_contract = {**c, 'id': 'API-ORDER-500',
                        'steps': [{**c['steps'][0], 'body': {'sku': 'SKU-500', 'quantity': 1},
                                   'expect': {'status_code': 201}}]}
        with override_settings(AIQA={**settings.AIQA, 'REPLAY': replay}), \
             mock.patch('execution.registry.requests.request', return_value=bad):
            self.assertEqual(replay_contract(bad_contract)['verdict'], VERDICT_FAIL)
        self.assertEqual(len(list(Path(self.tmp.name).glob('*.json'))), 1)

    def test_invalid_mode_and_corrupt_snapshot_fail_closed(self):
        from execution.mocks import get_registry
        from execution.replay import replay_contract

        contract = {**self._order_contract(), 'steps': self._order_contract()['steps'][:1]}
        with override_settings(AIQA={**settings.AIQA, 'REPLAY': {
                **settings.AIQA['REPLAY'], 'MODE': 'mokk'}}), \
             mock.patch('execution.registry.requests.request',
                        side_effect=AssertionError('非法模式禁止联网')):
            outcome = replay_contract(contract)
        self.assertEqual(outcome['verdict'], VERDICT_UNKNOWN)
        self.assertIn('非法回放模式', outcome['steps'][0]['error'])

        (Path(self.tmp.name) / 'broken.json').write_text('{invalid', encoding='utf-8')
        get_registry().load()
        self.assertIsNone(get_registry().lookup('POST', 'http://svc/unknown'))


class CIGateCommandTests(SimpleTestCase):
    """CI 门禁命令：离线回放契约目录，输出 JUnit 与退出码。"""

    def test_command_pass_and_unknown(self):
        from execution.mocks import get_registry

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        replay = {**settings.AIQA['REPLAY'], 'MODE': 'mock', 'MOCK_DIR': tmp.name}
        with override_settings(AIQA={**settings.AIQA, 'REPLAY': replay}):
            contract = OfflineReplayTests._order_contract()
            get_registry().record('POST', contract['steps'][0]['url'], 201,
                                  '{"order_no": "ORD-1"}', contract['steps'][0]['body'])
            with open(os.path.join(tmp.name, 'order.yaml'), 'w', encoding='utf-8') as f:
                f.write(json.dumps(contract))
            junit = os.path.join(tmp.name, 'report.xml')
            out = StringIO()
            with mock.patch('sys.stdout', out):
                call_command('ai_ci_gate', '--contracts', tmp.name, '--junit-out', junit)
            with open(junit, encoding='utf-8') as f:
                xml = f.read()
            self.assertIn('tests="1" failures="0" skipped="0"', xml)
            self.assertIn('[API-ORDER-001]', xml)

            # 增加不支持动作 -> unknown，门禁非零退出
            unknown = {**contract, 'id': 'API-ORDER-002', 'steps': [{'action': 'ui_click', 'name': '点击'}]}
            with open(os.path.join(tmp.name, 'unknown.yaml'), 'w', encoding='utf-8') as f:
                f.write(json.dumps(unknown))
            with self.assertRaises(SystemExit) as ctx:
                call_command('ai_ci_gate', '--contracts', tmp.name, '--junit-out', junit)
            self.assertEqual(ctx.exception.code, 2)  # 无显式失败、仅证据缺口 -> unknown
            with open(junit, encoding='utf-8') as f:
                self.assertIn('skipped="1"', f.read())

            only_unknown = os.path.join(tmp.name, 'unknown_only')
            os.makedirs(only_unknown, exist_ok=True)
            with open(os.path.join(only_unknown, 'unknown.yaml'), 'w', encoding='utf-8') as f:
                f.write(json.dumps(unknown))
            with self.assertRaises(SystemExit) as ctx2:
                call_command('ai_ci_gate', '--contracts', only_unknown, '--junit-out', junit)
            self.assertEqual(ctx2.exception.code, 2)

            # stdout 模式：stdout 必须是纯 XML，摘要走 stderr
            stdout_xml = StringIO()
            stderr_buf = StringIO()
            with mock.patch('sys.stdout', stdout_xml), mock.patch('sys.stderr', stderr_buf):
                with self.assertRaises(SystemExit) as ctx_stdout:
                    call_command('ai_ci_gate', '--contracts', only_unknown)
            self.assertEqual(ctx_stdout.exception.code, 2)
            import xml.etree.ElementTree as ET
            root = ET.fromstring(stdout_xml.getvalue())
            self.assertEqual(root.attrib['tests'], '1')
            self.assertIn('CI 门禁:', stderr_buf.getvalue())

            # 非 mock 模式必须显式 --allow-live
            with self.assertRaises(CommandError):
                call_command('ai_ci_gate', '--contracts', only_unknown, '--mode', 'live')


class CIGateDBTests(TestCase):
    """CI 门禁命令的门禁选择与 fail 退出码。"""

    def test_gate_scoping_and_fail_exit_code(self):
        from gates.models import QualityGate
        from orchestration.models import Project

        p1 = Project.objects.create(name='CI 项目 1')
        p2 = Project.objects.create(name='CI 项目 2')
        g1 = QualityGate.objects.create(project=p1, name='启用门禁', is_active=True,
                                        rules={'min_pass_rate': 0.95})
        g_off = QualityGate.objects.create(project=p1, name='停用门禁', is_active=False)
        g2 = QualityGate.objects.create(project=p2, name='跨项目门禁', is_active=True)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with open(Path(tmp.name) / 'fail.yaml', 'w', encoding='utf-8') as f:
            f.write(json.dumps({'schemaVersion': SCHEMA_VERSION, 'id': 'CI-FAIL',
                                'title': '未注册动作', 'steps': [{'action': 'ui_click', 'name': '点击'}]}))
        with self.assertRaises(CommandError):
            call_command('ai_ci_gate', '--contracts', tmp.name, '--gate-id', g_off.id)
        with self.assertRaises(CommandError):
            call_command('ai_ci_gate', '--contracts', tmp.name, '--project-id', p1.id,
                         '--gate-id', g2.id)
        with self.assertRaises(SystemExit) as ctx:
            call_command('ai_ci_gate', '--contracts', tmp.name, '--project-id', p1.id,
                         '--gate-id', g1.id, '--junit-out', Path(tmp.name) / 'report.xml')
        self.assertEqual(ctx.exception.code, 2)  # 无显式失败、仅 unknown -> 2
        # 显式失败条目 -> 退出码 1
        with open(Path(tmp.name) / 'hard_fail.yaml', 'w', encoding='utf-8') as f:
            f.write(json.dumps({'schemaVersion': SCHEMA_VERSION, 'id': 'CI-HARD-FAIL',
                                'title': '断言不等', 'steps': [
                                    {'action': 'set_var', 'name': 'x', 'value': 'a'},
                                    {'action': 'assert', 'name': '校验', 'variable': 'x',
                                     'expected': 'b'}]}))
        with self.assertRaises(SystemExit) as ctx2:
            call_command('ai_ci_gate', '--contracts', Path(tmp.name) / 'hard_fail.yaml',
                         '--project-id', p1.id, '--gate-id', g1.id)
        self.assertEqual(ctx2.exception.code, 1)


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

    def test_import_yaml_links_requirement_and_replays_offline(self):
        from execution.models import CaseContract
        from execution.mocks import get_registry

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        replay = {**settings.AIQA['REPLAY'], 'MODE': 'mock', 'MOCK_DIR': tmp.name}
        with override_settings(AIQA={**settings.AIQA, 'REPLAY': replay}):
            url = 'http://127.0.0.1:9/api/orders'
            body = {'sku': 'SKU-001', 'quantity': 2}
            get_registry().record('POST', url, 201, '{"order_no": "ORD-10001"}', request_body=body)
            yaml_text = json.dumps({
                'schemaVersion': SCHEMA_VERSION, 'id': 'API-ORDER-201',
                'title': '创建订单成功', 'priority': 'P0',
                'traceability': {'requirement_id': self.requirement.id},
                'steps': [{'action': 'api_request', 'name': '创建订单', 'method': 'POST',
                           'url': url, 'body': body, 'expect': {'status_code': 201, 'json_path': 'order_no'},
                           'extract': {'order_no': 'order_no'}}],
            })
            imported = self.api.post('/api/v1/contracts/import_yaml/', {
                'project_id': self.project.id, 'yaml_text': yaml_text,
            }, format='json')
            self.assertEqual(imported.status_code, 201, imported.data)
            obj = CaseContract.objects.get(project=self.project, contract_id='API-ORDER-201')
            self.assertEqual(obj.requirement_id, self.requirement.id)
            replayed = self.api.post(f'/api/v1/contracts/{obj.id}/replay/', {}, format='json')
            self.assertEqual(replayed.data['verdict'], VERDICT_PASS)
            self.assertEqual(replayed.data['llm_calls'], 0)
            self.assertTrue(replayed.data['steps'][0]['http']['mock'])
            self.assertEqual(replayed.data['steps'][0]['http']['status'], 201)
            self.assertEqual(replayed.data['variables']['order_no'], 'ORD-10001')

            # 非数字 requirement_id -> 400；重导入不带 requirement_id 时保留原 FK
            bad = {**json.loads(yaml_text), 'traceability': {'requirement_id': 'REQ-001'}}
            invalid = self.api.post('/api/v1/contracts/import_yaml/', {
                'project_id': self.project.id, 'yaml_text': json.dumps(bad),
            }, format='json')
            self.assertEqual(invalid.status_code, 400)
            no_trace = {**json.loads(yaml_text), 'traceability': {}}
            self.api.post('/api/v1/contracts/import_yaml/', {
                'project_id': self.project.id, 'yaml_text': json.dumps(no_trace),
            }, format='json')
            obj.refresh_from_db()
            self.assertEqual(obj.requirement_id, self.requirement.id)

