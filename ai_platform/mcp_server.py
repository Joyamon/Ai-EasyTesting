"""MCP Server（JSON-RPC 2.0）：向编码 Agent 暴露测试平台能力。

支持 stdio（management command: ai_mcp_server）与 HTTP（/api/ai/mcp/）。
"""
import json
from typing import Any, Dict, List

from .contracts import replay_contract, validate_contract
from .gates import evaluate_rules

TOOLS: List[Dict] = [
    {
        'name': 'validate_contract',
        'description': '校验 YAML 用例契约结构是否合法，返回逐条错误',
        'inputSchema': {'type': 'object', 'required': ['contract'],
                        'properties': {'contract': {'type': 'object'}}},
    },
    {
        'name': 'replay_contract',
        'description': '零 LLM 确定性回放契约，返回 pass/fail/unknown 与步骤证据',
        'inputSchema': {'type': 'object', 'required': ['contract'],
                        'properties': {'contract': {'type': 'object'},
                                       'base_url': {'type': 'string'}}},
    },
    {
        'name': 'evaluate_gate',
        'description': '根据指标评估质量门禁规则，返回 pass/fail/unknown',
        'inputSchema': {'type': 'object', 'required': ['rules', 'metrics'],
                        'properties': {'rules': {'type': 'object'}, 'metrics': {'type': 'object'}}},
    },
    {
        'name': 'list_contracts',
        'description': '列出平台中的用例契约（可按项目 ID 过滤）',
        'inputSchema': {'type': 'object', 'properties': {'project_id': {'type': 'integer'}}},
    },
    {
        'name': 'get_contract',
        'description': '按契约 ID 获取完整 YAML 内容',
        'inputSchema': {'type': 'object', 'required': ['contract_id'],
                        'properties': {'contract_id': {'type': 'string'}}},
    },
    {
        'name': 'get_evidence',
        'description': '获取指定契约或运行记录的证据包与判定',
        'inputSchema': {'type': 'object', 'properties': {
            'contract_id': {'type': 'string'}, 'test_run_id': {'type': 'integer'}}},
    },
    {
        'name': 'diagnose_failures',
        'description': '对失败列表做聚类与根因归类',
        'inputSchema': {'type': 'object', 'required': ['failures'],
                        'properties': {'failures': {'type': 'array'}}},
    },
]


def _tool_result(payload: Any, is_error: bool = False) -> Dict:
    return {
        'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False, default=str)}],
        'isError': is_error,
    }


def _db_tools(name: str, arguments: Dict):
    """数据库相关工具实现（按需延迟导入模型）。"""
    from .models import CaseContract, EvidenceBundle

    if name == 'list_contracts':
        qs = CaseContract.objects.all()
        if arguments.get('project_id'):
            qs = qs.filter(project_id=arguments['project_id'])
        return _tool_result([
            {'id': c.contract_id, 'title': c.title, 'status': c.status, 'priority': c.priority}
            for c in qs.order_by('contract_id')[:100]
        ])

    if name == 'get_contract':
        contract = CaseContract.objects.filter(contract_id=arguments.get('contract_id')).first()
        if contract is None:
            return _tool_result({'error': 'contract not found'}, is_error=True)
        return _tool_result({'id': contract.contract_id, 'yaml': contract.yaml_content})

    if name == 'get_evidence':
        qs = EvidenceBundle.objects.all()
        if arguments.get('contract_id'):
            qs = qs.filter(contract_id=arguments['contract_id'])
        if arguments.get('test_run_id'):
            qs = qs.filter(test_run_id=arguments['test_run_id'])
        return _tool_result([
            {'id': e.id, 'verdict': e.verdict, 'completeness': e.completeness,
             'reasons': e.reasons, 'steps': e.steps}
            for e in qs.order_by('-created_at')[:50]
        ])
    return None


def call_tool(name: str, arguments: Dict) -> Dict:
    if name == 'validate_contract':
        ok, errors = validate_contract(arguments.get('contract') or {})
        return _tool_result({'valid': ok, 'errors': errors}, is_error=not ok)
    if name == 'replay_contract':
        return _tool_result(replay_contract(arguments.get('contract') or {},
                                            base_url=arguments.get('base_url', '')))
    if name == 'evaluate_gate':
        return _tool_result(evaluate_rules(arguments.get('rules') or {}, arguments.get('metrics') or {}))
    if name == 'diagnose_failures':
        from .agents import AnalyzerAgent
        return _tool_result(AnalyzerAgent().run({'failures': arguments.get('failures') or []}))
    if name in ('list_contracts', 'get_contract', 'get_evidence'):
        return _db_tools(name, arguments) or _tool_result({'error': 'tool failed'}, is_error=True)
    return _tool_result({'error': f'unknown tool: {name}'}, is_error=True)


def handle_request(request: Dict) -> Dict:
    """处理单条 JSON-RPC 2.0 请求。"""
    rpc_id = request.get('id')
    method = request.get('method')
    params = request.get('params') or {}

    if method == 'initialize':
        return {
            'jsonrpc': '2.0', 'id': rpc_id,
            'result': {
                'protocolVersion': '2025-06-18',
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': 'ai-easytesting', 'version': '1.0.0'},
            },
        }
    if method == 'tools/list':
        return {'jsonrpc': '2.0', 'id': rpc_id, 'result': {'tools': TOOLS}}
    if method == 'tools/call':
        return {'jsonrpc': '2.0', 'id': rpc_id,
                'result': call_tool(params.get('name', ''), params.get('arguments') or {})}
    return {
        'jsonrpc': '2.0', 'id': rpc_id,
        'error': {'code': -32601, 'message': f'Method not found: {method}'},
    }
