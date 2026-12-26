"""ai_platform 核心行为测试：契约校验、三态证据判定、质量门禁、失败聚类与 MCP 协议。"""
import json
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from .contracts import (
    SCHEMA_VERSION,
    export_contract,
    import_contract,
    replay_contract,
    validate_contract,
)
from .evidence import EvidenceCollector, VERDICT_PASS, VERDICT_FAIL, VERDICT_UNKNOWN
from .gates import evaluate_rules, junit_xml
from .agents import fingerprint_failure, classify_failure
from .mcp_server import handle_request


def sample_contract():
    return {
        'schemaVersion': SCHEMA_VERSION,
        'id': 'TC-AUTH-001',
        'title': '登录成功返回令牌',
        'priority': 'P0',
        'source': 'ai_generated',
        'status': 'draft',
        'traceability': {'requirement_id': 1},
        'steps': [
            {
                'action': 'api_request',
                'method': 'POST',
                'url': '/api/login',
                'body': {'username': 'demo', 'password': 'secret'},
                'expect': {'status_code': 200, 'json_path': 'token'},
            }
        ],
        'assertions': [{'type': 'status_code', 'expected': 200}],
    }


class ContractValidationTests(SimpleTestCase):
    def test_valid_contract_passes(self):
        ok, errors = validate_contract(sample_contract())
        self.assertTrue(ok, errors)
        self.assertEqual(errors, [])

    def test_missing_required_fields_rejected(self):
        ok, errors = validate_contract({'title': '无标识契约'})
        self.assertFalse(ok)
        self.assertIn('schemaVersion', ' '.join(errors))
        self.assertIn('id', ' '.join(errors))
        self.assertIn('steps', ' '.join(errors))

    def test_unknown_action_rejected(self):
        data = sample_contract()
        data['steps'][0]['action'] = 'rm_rf'
        ok, errors = validate_contract(data)
        self.assertFalse(ok)
        self.assertIn('action', ' '.join(errors))

    def test_unsupported_schema_version_rejected(self):
        data = sample_contract()
        data['schemaVersion'] = 'unknown/v99'
        ok, errors = validate_contract(data)
        self.assertFalse(ok)
        self.assertIn('schemaVersion', ' '.join(errors))

    def test_export_import_roundtrip(self):
        text = export_contract(sample_contract())
        restored, errors = import_contract(text)
        self.assertEqual(errors, [])
        self.assertEqual(restored['id'], 'TC-AUTH-001')
        self.assertEqual(restored['steps'], sample_contract()['steps'])


class EvidenceVerdictTests(SimpleTestCase):
    def test_empty_evidence_is_unknown(self):
        verdict, reasons = EvidenceCollector([]).evaluate()
        self.assertEqual(verdict, VERDICT_UNKNOWN)
        self.assertTrue(reasons)

    def test_missing_required_evidence_is_unknown(self):
        steps = [{'name': 'step1', 'status': 'passed', 'screenshot': '', 'http': {}}]
        verdict, reasons = EvidenceCollector(steps, require_evidence=True).evaluate()
        self.assertEqual(verdict, VERDICT_UNKNOWN)
        self.assertIn('证据缺失', ' '.join(reasons))

    def test_failed_step_is_fail(self):
        steps = [{'name': 'step1', 'status': 'failed', 'screenshot': 's.png', 'http': {'status': 500}}]
        verdict, _ = EvidenceCollector(steps, require_evidence=True).evaluate()
        self.assertEqual(verdict, VERDICT_FAIL)

    def test_complete_passed_evidence_is_pass(self):
        steps = [{'name': 'step1', 'status': 'passed', 'screenshot': 's.png', 'http': {'status': 200}}]
        verdict, reasons = EvidenceCollector(steps, require_evidence=True).evaluate()
        self.assertEqual(verdict, VERDICT_PASS)
        self.assertEqual(reasons, [])


class GateEvaluationTests(SimpleTestCase):
    def test_pass_rate_below_threshold_fails(self):
        metrics = {'total': 10, 'passed': 8, 'failed': 2, 'unknown': 0, 'p0_failed': 0, 'evidence_completeness': 1.0}
        result = evaluate_rules({'min_pass_rate': 0.95, 'max_unknown_rate': 0.1}, metrics)
        self.assertEqual(result['verdict'], VERDICT_FAIL)
        self.assertFalse(result['passed'])

    def test_unknown_rate_above_threshold_is_unknown(self):
        metrics = {'total': 10, 'passed': 9, 'failed': 0, 'unknown': 1, 'p0_failed': 0, 'evidence_completeness': 0.9}
        result = evaluate_rules({'max_unknown_rate': 0.05}, metrics)
        self.assertEqual(result['verdict'], VERDICT_UNKNOWN)
        self.assertFalse(result['passed'])

    def test_p0_failure_blocks_gate(self):
        metrics = {'total': 10, 'passed': 9, 'failed': 1, 'unknown': 0, 'p0_failed': 1, 'evidence_completeness': 1.0}
        result = evaluate_rules({'forbid_p0_failure': True}, metrics)
        self.assertEqual(result['verdict'], VERDICT_FAIL)

    def test_all_rules_satisfied_passes(self):
        metrics = {'total': 10, 'passed': 10, 'failed': 0, 'unknown': 0, 'p0_failed': 0, 'evidence_completeness': 1.0}
        rules = {'min_pass_rate': 0.95, 'max_unknown_rate': 0.05, 'forbid_p0_failure': True, 'require_evidence': True}
        result = evaluate_rules(rules, metrics)
        self.assertEqual(result['verdict'], VERDICT_PASS)
        self.assertTrue(result['passed'])

    def test_junit_xml_renders_results(self):
        results = [{'id': 'TC-1', 'title': '登录', 'verdict': VERDICT_PASS, 'duration': 0.2}]
        xml = junit_xml('ai-gate', results)
        self.assertIn('<testsuite', xml)
        self.assertIn('TC-1', xml)
        self.assertIn('tests="1"', xml)


class FailureDiagnosisTests(SimpleTestCase):
    def test_fingerprint_is_stable(self):
        a = fingerprint_failure('AssertionError', 'expected 200 got 500', '/api/login')
        b = fingerprint_failure('AssertionError', 'expected 200 got 500', '/api/login')
        self.assertEqual(a, b)
        self.assertEqual(len(a), 16)

    def test_classify_environment_issue(self):
        self.assertEqual(classify_failure('ConnectionError: timeout', ''), 'env_issue')

    def test_classify_stale_locator(self):
        self.assertEqual(classify_failure('LocatorNotFound', 'element detached'), 'stale_case')

    def test_classify_unknown_by_default(self):
        self.assertEqual(classify_failure('some odd failure', ''), 'unknown')


class ReplayTests(SimpleTestCase):
    def test_api_replay_never_calls_llm(self):
        data = sample_contract()
        fake_resp = mock.Mock(status_code=200, text='{"token": "abc"}')
        fake_resp.json.return_value = {'token': 'abc'}
        with mock.patch('ai_platform.contracts.requests.request', return_value=fake_resp) as req, \
             mock.patch('generator.llm_service.call_llm', side_effect=AssertionError('CI 禁止调用 LLM')):
            outcome = replay_contract(data, base_url='http://localhost:8000')
        self.assertEqual(outcome['verdict'], VERDICT_PASS)
        self.assertEqual(req.call_count, 1)
        self.assertEqual(outcome['llm_calls'], 0)

    def test_api_replay_failure_is_fail(self):
        data = sample_contract()
        fake_resp = mock.Mock(status_code=500, text='{"error": "boom"}')
        fake_resp.json.return_value = {'error': 'boom'}
        with mock.patch('ai_platform.contracts.requests.request', return_value=fake_resp):
            outcome = replay_contract(data, base_url='http://localhost:8000')
        self.assertEqual(outcome['verdict'], VERDICT_FAIL)


class MCPProtocolTests(SimpleTestCase):
    def test_initialize(self):
        resp = handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}})
        self.assertEqual(resp['id'], 1)
        self.assertEqual(resp['result']['serverInfo']['name'], 'ai-easytesting')

    def test_tools_list_contains_core_tools(self):
        resp = handle_request({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}})
        names = {t['name'] for t in resp['result']['tools']}
        self.assertTrue({'list_contracts', 'evaluate_gate', 'get_evidence', 'diagnose_failures'} <= names)

    def test_invalid_method_returns_jsonrpc_error(self):
        resp = handle_request({'jsonrpc': '2.0', 'id': 3, 'method': 'not/exists', 'params': {}})
        self.assertEqual(resp['error']['code'], -32601)

    def test_unknown_tool_returns_error(self):
        resp = handle_request({
            'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
            'params': {'name': 'nonexistent', 'arguments': {}},
        })
        self.assertTrue(resp['result']['isError'])
        self.assertIn('unknown tool', resp['result']['content'][0]['text'])

    def test_tools_call_returns_json_payload(self):
        resp = handle_request({
            'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call',
            'params': {'name': 'validate_contract', 'arguments': {'contract': sample_contract()}},
        })
        self.assertFalse(resp['result']['isError'])
        payload = json.loads(resp['result']['content'][0]['text'])
        self.assertTrue(payload['valid'])


@override_settings(MIDDLEWARE=[
    m for m in settings.MIDDLEWARE
    if m != 'test_manager.middleware.VisitorTrackingMiddleware'
])
class APIPipelineTests(TestCase):
    """端到端 API 链路：契约导入 -> 零 LLM 回放 -> 证据落库 -> MCP 查询 / 门禁评估。"""

    def setUp(self):
        self.user = User.objects.create_user('tester', password='TestPass12345!')
        self.api = APIClient()
        self.api.force_authenticate(self.user)
        from test_manager.model.models import Project
        self.project = Project.objects.create(name='AIQA Demo', created_by=self.user)

    def test_import_replay_and_mcp(self):
        from .models import CaseContract, EvidenceBundle

        resp = self.api.post('/api/ai/contracts/import_yaml/', {
            'project_id': self.project.id,
            'yaml_text': export_contract(sample_contract()),
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        contract = CaseContract.objects.get(contract_id='TC-AUTH-001')

        fake_resp = mock.Mock(status_code=200, text='{"token": "abc"}')
        fake_resp.json.return_value = {'token': 'abc'}
        with mock.patch('ai_platform.contracts.requests.request', return_value=fake_resp):
            replay = self.api.post(
                f'/api/ai/contracts/{contract.id}/replay/',
                {'base_url': 'http://localhost:8000'}, format='json',
            )
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(replay.data['verdict'], VERDICT_PASS)
        self.assertEqual(EvidenceBundle.objects.filter(contract=contract).count(), 1)

        mcp = self.api.post('/api/ai/mcp/', {
            'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': 'list_contracts', 'arguments': {'project_id': self.project.id}},
        }, format='json')
        self.assertEqual(mcp.status_code, 200)
        self.assertIn('TC-AUTH-001', mcp.data['result']['content'][0]['text'])

    def test_gate_rejects_missing_evidence_as_unknown(self):
        from .models import GateEvaluation, QualityGate

        gate = QualityGate.objects.create(
            project=self.project, name='PR 门禁',
            rules={'min_pass_rate': 0.95, 'forbid_p0_failure': True, 'require_evidence': True},
        )
        resp = self.api.post(f'/api/ai/gates/{gate.id}/evaluate/', {
            'metrics': {'total': 10, 'passed': 10, 'failed': 0, 'unknown': 0,
                        'p0_failed': 0, 'evidence_completeness': 0.0},
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['verdict'], VERDICT_UNKNOWN)
        self.assertFalse(resp.data['passed'])
        self.assertEqual(GateEvaluation.objects.filter(gate=gate).count(), 1)

    def test_agent_run_and_failure_clustering(self):
        from .models import AgentRun

        resp = self.api.post('/api/ai/agents/run/', {
            'agent_type': 'analyzer',
            'context': {'project_id': self.project.id, 'failures': [
                {'error': 'ConnectionError: timeout', 'endpoint': '/api/orders'},
            ]},
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['clusters'][0]['category'], 'env_issue')
        self.assertEqual(AgentRun.objects.filter(agent_type='analyzer').count(), 1)

    def test_healing_requires_verification(self):
        from .models import HealingSuggestion

        resp = self.api.post('/api/ai/contracts/import_yaml/', {
            'project_id': self.project.id,
            'yaml_text': export_contract(sample_contract()),
        }, format='json')
        contract_id = resp.data['id']
        suggest = self.api.post('/api/ai/healing/suggest/', {
            'contract_id': contract_id,
            'original_locator': '//button[@id="old"]',
            'suggested_locator': 'text=提交',
            'strategy': 'text',
            'verified': False,
        }, format='json')
        self.assertEqual(suggest.status_code, 200, suggest.data)
        self.assertEqual(suggest.data['verdict'], VERDICT_UNKNOWN)
        suggestion_id = suggest.data['suggestion']['id']
        approve = self.api.post(f'/api/ai/healing/{suggestion_id}/approve/', {}, format='json')
        self.assertEqual(approve.status_code, 400)
        self.assertEqual(HealingSuggestion.objects.get(id=suggestion_id).status, 'proposed')
