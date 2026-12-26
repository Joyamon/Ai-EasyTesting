"""MCP 数据库相关工具实现。"""
import json
import re
from typing import Dict

VALID_SEVERITIES = {'P0', 'P1', 'P2', 'P3'}


def _result(payload, is_error=False):
    return {'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False, default=str)}],
            'isError': is_error}


def _project_id(value):
    """严格解析 MCP 数字项目主键；拒绝 bool、浮点、非 ASCII 数字与超长输入。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if 1 <= value <= 10 ** 18 else None
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r'[0-9]{1,18}', text):
            return int(text)
    return None


def db_tool(name: str, arguments: Dict):
    from evidence.models import EvidenceBundle
    from execution.models import CaseContract
    from knowledge.services import KnowledgeService
    from orchestration.models import Project

    if name == 'list_contracts':
        qs = CaseContract.objects.all()
        if arguments.get('project_id') is not None:
            pid = _project_id(arguments['project_id'])
            if pid is None:
                return _result({'error': 'invalid project_id'}, is_error=True)
            qs = qs.filter(project_id=pid)
        return _result([
            {'id': c.contract_id, 'title': c.title, 'status': c.status, 'priority': c.priority}
            for c in qs.order_by('contract_id')[:100]
        ])

    if name == 'get_contract':
        contract = CaseContract.objects.filter(
            contract_id=str(arguments.get('contract_id') or '')[:200]).first()
        if contract is None:
            return _result({'error': 'contract not found'}, is_error=True)
        return _result({'id': contract.contract_id, 'yaml': contract.yaml_content})

    if name == 'get_evidence':
        qs = EvidenceBundle.objects.all()
        if arguments.get('contract_id'):
            qs = qs.filter(contract__contract_id=str(arguments['contract_id'])[:200])
        if arguments.get('project_id') is not None:
            pid = _project_id(arguments['project_id'])
            if pid is None:
                return _result({'error': 'invalid project_id'}, is_error=True)
            qs = qs.filter(project_id=pid)
        return _result([
            {'id': e.id, 'verdict': e.verdict, 'completeness': e.completeness,
             'reasons': e.reasons, 'steps': e.steps}
            for e in qs.order_by('-created_at')[:50]
        ])

    if name == 'retrieve_knowledge':
        pid = _project_id(arguments.get('project_id'))
        project = Project.objects.filter(id=pid).first() if pid else None
        if project is None:
            return _result({'error': 'project not found'}, is_error=True)
        return _result(KnowledgeService.retrieve(project, arguments.get('query', ''),
                                                 top_k=arguments.get('top_k')))

    if name == 'list_defects':
        from defects.models import Defect

        pid = _project_id(arguments.get('project_id'))
        if pid is None:
            return _result({'error': 'project_id is required and must be a positive integer'},
                           is_error=True)
        qs = Defect.objects.filter(project_id=pid)
        if arguments.get('status'):
            qs = qs.filter(status=str(arguments['status'])[:40])
        if arguments.get('category'):
            qs = qs.filter(category=str(arguments['category'])[:40])
        return _result([
            {'id': d.id, 'title': d.title, 'category': d.category, 'severity': d.severity,
             'status': d.status, 'contract_id': d.contract.contract_id if d.contract else '',
             'occurrences': d.occurrences, 'fingerprint': d.fingerprint}
            for d in qs.order_by('-updated_at', '-id')[:100]
        ])

    if name == 'create_defect':
        from defects.service import auto_triage_defect

        pid = _project_id(arguments.get('project_id'))
        project = Project.objects.filter(id=pid).first() if pid else None
        if project is None:
            return _result({'error': 'project not found'}, is_error=True)
        reason = str(arguments.get('reason') or '').strip()[:500]
        if not reason:
            return _result({'error': 'reason is required'}, is_error=True)
        severity = arguments.get('severity', 'P2')
        if severity not in VALID_SEVERITIES:
            return _result({'error': f'severity must be one of {sorted(VALID_SEVERITIES)}'},
                           is_error=True)
        contract = (CaseContract.objects.filter(project=project,
                                                contract_id=str(arguments.get('contract_id') or '')[:200]).first()
                    if arguments.get('contract_id') else None)
        defect, created = auto_triage_defect(
            project, contract, reason, severity=severity, auto_created=False)
        return _result({'id': defect.id, 'fingerprint': defect.fingerprint,
                        'category': defect.category, 'severity': defect.severity,
                        'created': created, 'occurrences': defect.occurrences})
    return None
