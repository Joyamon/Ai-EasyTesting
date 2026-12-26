"""MCP 数据库相关工具实现。"""
import json
from typing import Dict


def _result(payload, is_error=False):
    return {'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False, default=str)}],
            'isError': is_error}


def db_tool(name: str, arguments: Dict):
    from evidence.models import EvidenceBundle
    from execution.models import CaseContract
    from knowledge.services import KnowledgeService
    from orchestration.models import Project

    if name == 'list_contracts':
        qs = CaseContract.objects.all()
        if arguments.get('project_id'):
            qs = qs.filter(project_id=arguments['project_id'])
        return _result([
            {'id': c.contract_id, 'title': c.title, 'status': c.status, 'priority': c.priority}
            for c in qs.order_by('contract_id')[:100]
        ])

    if name == 'get_contract':
        contract = CaseContract.objects.filter(contract_id=arguments.get('contract_id')).first()
        if contract is None:
            return _result({'error': 'contract not found'}, is_error=True)
        return _result({'id': contract.contract_id, 'yaml': contract.yaml_content})

    if name == 'get_evidence':
        qs = EvidenceBundle.objects.all()
        if arguments.get('contract_id'):
            qs = qs.filter(contract__contract_id=arguments['contract_id'])
        if arguments.get('project_id'):
            qs = qs.filter(project_id=arguments['project_id'])
        return _result([
            {'id': e.id, 'verdict': e.verdict, 'completeness': e.completeness,
             'reasons': e.reasons, 'steps': e.steps}
            for e in qs.order_by('-created_at')[:50]
        ])

    if name == 'retrieve_knowledge':
        project = Project.objects.filter(id=arguments.get('project_id')).first()
        if project is None:
            return _result({'error': 'project not found'}, is_error=True)
        return _result(KnowledgeService.retrieve(project, arguments.get('query', ''),
                                                 top_k=arguments.get('top_k')))
    return None
