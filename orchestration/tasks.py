"""Celery 异步编排任务：把 AI Agent、知识检索、确定性执行与门禁串成闭环。"""
from celery import shared_task

from .models import TaskRun


@shared_task(bind=True)
def dispatch_generation(self, task_run_id, mode='rule_based', model_value=''):
    """需求 -> RAG 检索 -> Generator Agent -> 待审契约草案。"""
    from agents.registry import get_agent
    from execution.contracts import export_contract
    from execution.models import CaseContract
    from knowledge.services import KnowledgeService
    from orchestration.models import Requirement

    run = TaskRun.objects.get(id=task_run_id)
    run.mark_running(self.request.id or '')
    try:
        req_id = run.input_json.get('requirement_id')
        requirement = Requirement.objects.filter(id=req_id, project=run.project).first() if req_id else None
        text = run.input_json.get('requirement_text') or (requirement.content if requirement else '')
        if not text.strip():
            run.mark_finished(verdict='unknown', error='需求内容为空，无法生成契约')
            return {'verdict': 'unknown', 'reasons': ['需求内容为空']}

        # 知识层：检索同项目业务规则 / 历史缺陷 / 测试规范
        snippets = KnowledgeService.retrieve(run.project, text, top_k=5)
        result = get_agent('generator').run({
            'mode': mode,
            'requirement_text': text,
            'requirement_id': requirement.id if requirement else None,
            'project_id': run.project_id,
            'knowledge_snippets': snippets,
            'model_value': model_value,
        })

        created = []
        for draft in result.get('contracts', []):
            obj, _ = CaseContract.objects.update_or_create(
                project=run.project,
                contract_id=draft['id'],
                defaults={
                    'title': draft['title'],
                    'priority': draft.get('priority', 'P2'),
                    'yaml_content': export_contract(draft),
                    'status': 'draft',
                    'source': draft.get('source', 'ai_generated'),
                    'traceability': draft.get('traceability') or {},
                    'requirement': requirement,
                },
            )
            created.append(obj.contract_id)
        output = {**result, 'created_contracts': created, 'knowledge_hits': len(snippets)}
        run.mark_finished(verdict=result.get('verdict', 'unknown'), output=output)
        return output
    except Exception as exc:  # aqg: top-level boundary — 异步任务必须落库失败原因
        run.mark_finished(verdict='unknown', error=f'{type(exc).__name__}: {exc}')
        return {'verdict': 'unknown', 'reasons': [run.error_message]}


@shared_task(bind=True)
def dispatch_replay(self, task_run_id, contract_id, base_url=''):
    """契约确定性回放 -> 证据包三态判定。"""
    from evidence.models import EvidenceBundle
    from execution.contracts import import_contract
    from execution.models import CaseContract
    from execution.replay import replay_contract

    run = TaskRun.objects.get(id=task_run_id)
    run.mark_running(self.request.id or '')
    try:
        contract = CaseContract.objects.get(id=contract_id, project=run.project)
        data, errors = import_contract(contract.yaml_content)
        if data is None:
            run.mark_finished(verdict='unknown', error='; '.join(errors))
            return {'verdict': 'unknown', 'reasons': errors}
        outcome = replay_contract(data, base_url=base_url)
        EvidenceBundle.objects.create(
            project=run.project, contract=contract, task_run=run,
            verdict=outcome['verdict'], completeness=outcome['completeness'],
            reasons=outcome['reasons'], steps=outcome['steps'],
        )
        run.mark_finished(verdict=outcome['verdict'], output=outcome)
        return outcome
    except CaseContract.DoesNotExist:
        run.mark_finished(verdict='unknown', error='用例契约不存在')
        return {'verdict': 'unknown', 'reasons': ['用例契约不存在']}
    except Exception as exc:  # aqg: top-level boundary — 异步任务必须落库失败原因
        run.mark_finished(verdict='unknown', error=f'{type(exc).__name__}: {exc}')
        return {'verdict': 'unknown', 'reasons': [run.error_message]}


@shared_task(bind=True)
def dispatch_gate(self, task_run_id, gate_id=None, metrics=None):
    """质量门禁评估。"""
    from gates.rules import evaluate_gate

    run = TaskRun.objects.get(id=task_run_id)
    run.mark_running(self.request.id or '')
    try:
        outcome = evaluate_gate(run.project, gate_id=gate_id, metrics=metrics or run.input_json.get('metrics') or {},
                                task_run=run)
        run.mark_finished(verdict=outcome['verdict'], output=outcome)
        return outcome
    except Exception as exc:  # aqg: top-level boundary — 异步任务必须落库失败原因
        run.mark_finished(verdict='unknown', error=f'{type(exc).__name__}: {exc}')
        return {'verdict': 'unknown', 'reasons': [run.error_message]}


@shared_task(bind=True)
def dispatch_analyze(self, task_run_id):
    """失败聚类与根因归类。"""
    from agents.registry import get_agent

    run = TaskRun.objects.get(id=task_run_id)
    run.mark_running(self.request.id or '')
    try:
        result = get_agent('analyzer').run({
            'failures': run.input_json.get('failures') or [],
            'project_id': run.project_id,
        })
        run.mark_finished(verdict=result.get('verdict', 'unknown'), output=result)
        return result
    except Exception as exc:  # aqg: top-level boundary — 异步任务必须落库失败原因
        run.mark_finished(verdict='unknown', error=f'{type(exc).__name__}: {exc}')
        return {'verdict': 'unknown', 'reasons': [run.error_message]}
