"""MCP Server（JSON-RPC 2.0）：向编码 Agent 暴露平台能力。"""
from typing import Dict, List

from .tools import _project_id, _result, db_tool

TOOLS: List[Dict] = [
    {'name': 'validate_contract', 'description': '校验用例契约结构',
     'inputSchema': {'type': 'object', 'required': ['contract'],
                     'properties': {'contract': {'type': 'object'}}}},
    {'name': 'replay_contract', 'description': '零 LLM 确定性回放契约并返回三态判定与证据',
     'inputSchema': {'type': 'object', 'required': ['contract'],
                     'properties': {'contract': {'type': 'object'}, 'base_url': {'type': 'string'}}}},
    {'name': 'evaluate_gate', 'description': '根据规则与指标评估质量门禁',
     'inputSchema': {'type': 'object', 'required': ['rules', 'metrics'],
                     'properties': {'rules': {'type': 'object'}, 'metrics': {'type': 'object'}}}},
    {'name': 'diagnose_failures', 'description': '失败聚类与根因归类',
     'inputSchema': {'type': 'object', 'required': ['failures'],
                     'properties': {'failures': {'type': 'array'}}}},
    {'name': 'list_contracts', 'description': '列出平台用例契约',
     'inputSchema': {'type': 'object', 'properties': {'project_id': {'type': 'integer'}}}},
    {'name': 'get_contract', 'description': '按编号获取 YAML 契约',
     'inputSchema': {'type': 'object', 'required': ['contract_id'],
                     'properties': {'contract_id': {'type': 'string'}}}},
    {'name': 'get_evidence', 'description': '查询证据包与判定',
     'inputSchema': {'type': 'object', 'properties': {
         'contract_id': {'type': 'string'}, 'project_id': {'type': 'integer'}}}},
    {'name': 'retrieve_knowledge', 'description': '从项目知识库按混合检索召回上下文',
     'inputSchema': {'type': 'object', 'required': ['project_id', 'query'],
                     'properties': {'project_id': {'type': 'integer'},
                                    'query': {'type': 'string'}, 'top_k': {'type': 'integer'}}}},
    {'name': 'generate_contract', 'description': '按需求生成待审契约草案并落库（不自动执行）',
     'inputSchema': {'type': 'object', 'required': ['project_id', 'requirement_text'],
                     'properties': {'project_id': {'type': 'integer'},
                                    'requirement_text': {'type': 'string'},
                                    'requirement_id': {'type': 'integer'},
                                    'mode': {'type': 'string', 'enum': ['rule_based', 'llm', 'hybrid']}}}},
    {'name': 'compile_exploration', 'description': '把探索动作序列编译为待审契约草案',
     'inputSchema': {'type': 'object', 'required': ['actions'],
                     'properties': {'goal': {'type': 'string'},
                                    'actions': {'type': 'array', 'items': {'type': 'object'}}}}},
    {'name': 'run_exploration', 'description': '按角色/业务目标执行探索巡检、二次复现确认与自动提单',
     'inputSchema': {'type': 'object', 'required': ['project_id'],
                     'properties': {'project_id': {'type': 'integer'}, 'goal': {'type': 'string'},
                                    'role': {'type': 'string',
                                             'enum': ['qa', 'developer', 'product', 'guest']},
                                    'actions': {'type': 'array', 'items': {'type': 'object'}},
                                    'contract_ids': {'type': 'array', 'items': {'type': 'string'}},
                                    'base_url': {'type': 'string'}}}},
    {'name': 'list_defects', 'description': '查询项目缺陷单（必须指定 project_id）',
     'inputSchema': {'type': 'object', 'required': ['project_id'],
                     'properties': {'project_id': {'type': 'integer'},
                                    'status': {'type': 'string'},
                                    'category': {'type': 'string'}}}},
    {'name': 'create_defect', 'description': '人工上报并按指纹去重创建缺陷单',
     'inputSchema': {'type': 'object', 'required': ['project_id', 'reason'],
                     'properties': {'project_id': {'type': 'integer'},
                                    'contract_id': {'type': 'string'},
                                    'reason': {'type': 'string'},
                                    'severity': {'type': 'string',
                                                 'enum': ['P0', 'P1', 'P2', 'P3']}}}},
    {'name': 'verify_change', 'description': '零 LLM 回放项目契约、评估门禁并返回 JUnit 以自助验证变更',
     'inputSchema': {'type': 'object', 'required': ['project_id'],
                     'properties': {'project_id': {'type': 'integer'},
                                    'contract_ids': {'type': 'array', 'items': {'type': 'string'}},
                                    'gate_id': {'type': 'integer'},
                                    'base_url': {'type': 'string'}}}},
    {'name': 'create_eval_dataset', 'description': '创建 LLM/RAG/Agent 应用评测集',
     'inputSchema': {'type': 'object', 'required': ['project_id', 'name'],
                     'properties': {'project_id': {'type': 'integer'},
                                    'name': {'type': 'string'},
                                    'kind': {'type': 'string',
                                             'enum': ['benchmark', 'redteam', 'trace_regression']},
                                    'description': {'type': 'string'}}}},
    {'name': 'add_eval_case', 'description': '向评测集追加评测用例或红队安全用例',
     'inputSchema': {'type': 'object', 'required': ['project_id', 'dataset_id', 'input_text'],
                     'properties': {'project_id': {'type': 'integer'},
                                    'dataset_id': {'type': 'integer'},
                                    'input_text': {'type': 'string'},
                                    'expected_output': {'type': 'string'},
                                    'case_type': {'type': 'string',
                                                  'enum': ['qa', 'rag', 'agent', 'redteam', 'trace']},
                                    'category': {'type': 'string'},
                                    'rubric': {'type': 'object'},
                                    'forbidden_patterns': {'type': 'array',
                                                           'items': {'type': 'string'}},
                                    'trace_id': {'type': 'string'}}}},
    {'name': 'run_eval', 'description': '执行评测集并返回三态判定、指标与 JUnit（默认零 LLM）',
     'inputSchema': {'type': 'object', 'required': ['project_id', 'dataset_id'],
                     'properties': {'project_id': {'type': 'integer'},
                                    'dataset_id': {'type': 'integer'},
                                    'use_judge': {'type': 'boolean'},
                                    'target': {'type': 'string',
                                               'enum': ['auto', 'rag', 'llm', 'injected']}}}},
    {'name': 'get_eval_result', 'description': '读取项目最近一次评测运行结果',
     'inputSchema': {'type': 'object', 'required': ['project_id'],
                     'properties': {'project_id': {'type': 'integer'},
                                    'dataset_id': {'type': 'integer'}}}},
]


def call_tool(name: str, arguments: Dict) -> Dict:
    from agents.implementations import AnalyzerAgent
    from evidence.verdict import VERDICT_PASS
    from execution.contracts import validate_contract
    from execution.replay import replay_contract
    from gates.rules import evaluate_rules

    if name == 'validate_contract':
        ok, errors = validate_contract(arguments.get('contract') or {})
        return _result({'valid': ok, 'errors': errors}, is_error=not ok)
    if name == 'replay_contract':
        return _result(replay_contract(arguments.get('contract') or {},
                                       base_url=arguments.get('base_url', '')))
    if name == 'evaluate_gate':
        return _result(evaluate_rules(arguments.get('rules') or {}, arguments.get('metrics') or {}))
    if name == 'diagnose_failures':
        return _result(AnalyzerAgent().run({'failures': arguments.get('failures') or []}))
    if name in ('list_contracts', 'get_contract', 'get_evidence', 'retrieve_knowledge',
                'list_defects', 'create_defect'):
        return db_tool(name, arguments) or _result({'error': 'tool failed'}, is_error=True)
    if name in ('create_eval_dataset', 'add_eval_case', 'run_eval', 'get_eval_result'):
        from evaluation.models import EvalCase, EvalDataset, EvalRun
        from evaluation.service import run_evaluation
        from orchestration.models import Project, TaskRun

        pid = _project_id(arguments.get('project_id'))
        project = Project.objects.filter(id=pid).first() if pid else None
        if project is None:
            return _result({'error': 'project not found'}, is_error=True)
        dsid = _project_id(arguments.get('dataset_id'))
        if name == 'create_eval_dataset':
            eval_name = str(arguments.get('name') or '').strip()[:120]
            kind = arguments.get('kind', 'benchmark')
            if not eval_name or kind not in ('benchmark', 'redteam', 'trace_regression'):
                return _result({'error': 'invalid name or kind'}, is_error=True)
            dataset, created = EvalDataset.objects.get_or_create(
                project=project, name=eval_name, defaults={'kind': kind,
                                                           'description': str(arguments.get('description') or '')[:1000]})
            return _result({'id': dataset.id, 'name': dataset.name, 'kind': dataset.kind,
                            'created': created})
        dataset = (EvalDataset.objects.filter(id=dsid, project=project).first()
                   if name != 'get_eval_result' else None)
        if name == 'get_eval_result':
            qs = EvalRun.objects.filter(project=project)
            if dsid is not None:
                qs = qs.filter(dataset_id=dsid)
            run = qs.order_by('-id').first()
            if run is None:
                return _result({'error': 'eval run not found'}, is_error=True)
            return _result({'run_id': run.id, 'verdict': run.verdict, 'gate_verdict': run.gate_verdict,
                            'metrics': run.metrics, 'results': run.results,
                            'checks': run.checks, 'reasons': run.reasons})
        if dataset is None:
            return _result({'error': 'dataset not found'}, is_error=True)
        if name == 'add_eval_case':
            text = str(arguments.get('input_text') or '').strip()[:4000]
            case_type = arguments.get('case_type',
                                      'redteam' if dataset.kind == 'redteam' else 'qa')
            rubric = arguments.get('rubric') or {}
            patterns = arguments.get('forbidden_patterns') or []
            if not text or not isinstance(rubric, dict) or not isinstance(patterns, list):
                return _result({'error': 'invalid input_text / rubric / forbidden_patterns'},
                               is_error=True)
            case = EvalCase.objects.create(
                dataset=dataset, case_type=case_type,
                category=str(arguments.get('category') or 'general')[:40],
                input_text=text,
                expected_output=str(arguments.get('expected_output') or '')[:4000],
                rubric=rubric, forbidden_patterns=patterns,
                trace_id=str(arguments.get('trace_id') or '')[:120],
            )
            return _result({'id': case.id, 'dataset_id': dataset.id, 'case_type': case.case_type})
        task_run = TaskRun.objects.create(
            project=project, task_type='evaluate',
            input_json={k: v for k, v in arguments.items() if k != 'project_id'},
        )
        outcome = {}
        try:
            outcome = run_evaluation(
                project, dataset,
                use_judge=bool(arguments.get('use_judge', False)),
                target=str(arguments.get('target', 'auto'))[:20],
                task_run=task_run,
            )
            return _result({**outcome, 'task_run_id': task_run.id})
        except (ValueError, TypeError) as exc:
            return _result({'error': str(exc)}, is_error=True)
        finally:
            if task_run.status in ('pending', 'running'):
                task_run.mark_finished(verdict=outcome.get('verdict', 'unknown'), output=outcome)

    if name in ('generate_contract', 'compile_exploration', 'run_exploration', 'verify_change'):
        from agents.registry import get_agent
        from defects.service import generate_contracts, run_exploration, verify_change
        from orchestration.models import Project, TaskRun

        if name == 'compile_exploration':
            actions = arguments.get('actions')
            if not isinstance(actions, list):
                return _result({'error': 'actions 必须是数组'}, is_error=True)
            compiled = get_agent('generator').run({
                'mode': 'explore', 'goal': str(arguments.get('goal') or '')[:300],
                'requirement_text': str(arguments.get('goal') or '')[:300],
                'exploration_steps': actions,
            })
            if compiled.get('verdict') != VERDICT_PASS or not compiled.get('contracts'):
                return _result(compiled, is_error=True)
            return _result({**compiled['contracts'][0], 'review_required': True})
        pid = _project_id(arguments.get('project_id'))
        project = Project.objects.filter(id=pid).first() if pid else None
        if project is None:
            return _result({'error': 'project not found'}, is_error=True)
        if name == 'generate_contract':
            rid = arguments.get('requirement_id')
            return _result(generate_contracts(
                project, arguments.get('requirement_text', ''),
                requirement_id=rid if _project_id(rid) else None,
                mode=arguments.get('mode', 'rule_based')))

        run = TaskRun.objects.create(
            project=project,
            task_type='explore' if name == 'run_exploration' else 'verify',
            input_json={k: v for k, v in arguments.items() if k != 'project_id'},
        )
        outcome = {}
        try:
            if name == 'run_exploration':
                outcome = run_exploration(
                    project, goal=arguments.get('goal', ''), role=arguments.get('role', 'qa'),
                    actions=arguments.get('actions'), contract_ids=arguments.get('contract_ids'),
                    base_url=arguments.get('base_url', ''), task_run=run,
                )
            else:
                outcome = verify_change(
                    project, contract_ids=arguments.get('contract_ids'),
                    gate_id=arguments.get('gate_id'), base_url=arguments.get('base_url', ''),
                    task_run=run,
                )
            return _result({**outcome, 'task_run_id': run.id})
        except (ValueError, TypeError) as exc:
            return _result({'error': str(exc)}, is_error=True)
        finally:
            if run.status in ('pending', 'running'):
                run.mark_finished(verdict=outcome.get('verdict', 'unknown'), output=outcome)
    return _result({'error': f'unknown tool: {name}'}, is_error=True)


def handle_request(request: Dict) -> Dict:
    rpc_id = request.get('id')
    method = request.get('method')
    params = request.get('params') or {}

    if method == 'initialize':
        return {'jsonrpc': '2.0', 'id': rpc_id, 'result': {
            'protocolVersion': '2025-06-18',
            'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': {'name': 'ai-easytesting', 'version': '1.0.0'},
        }}
    if method == 'tools/list':
        return {'jsonrpc': '2.0', 'id': rpc_id, 'result': {'tools': TOOLS}}
    if method == 'tools/call':
        return {'jsonrpc': '2.0', 'id': rpc_id,
                'result': call_tool(params.get('name', ''), params.get('arguments') or {})}
    return {'jsonrpc': '2.0', 'id': rpc_id,
            'error': {'code': -32601, 'message': f'Method not found: {method}'}}
