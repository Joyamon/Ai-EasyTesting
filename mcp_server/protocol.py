"""MCP Server（JSON-RPC 2.0）：向编码 Agent 暴露平台能力。"""
import json
from typing import Any, Dict, List

from .tools import _result, db_tool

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
]


def call_tool(name: str, arguments: Dict) -> Dict:
    from agents.implementations import AnalyzerAgent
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
    if name in ('list_contracts', 'get_contract', 'get_evidence', 'retrieve_knowledge'):
        return db_tool(name, arguments) or _result({'error': 'tool failed'}, is_error=True)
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
