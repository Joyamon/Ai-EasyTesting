"""Agent 统一基类与执行记录包装。"""
import json
import logging

from django.utils import timezone

from .models import AgentRun

logger = logging.getLogger(__name__)


class BaseAgent:
    name = 'base'
    requires_llm = False

    def run(self, context: dict) -> dict:
        raise NotImplementedError

    def execute(self, context: dict, user=None, project=None, model_value: str = '') -> dict:
        from orchestration.models import Project

        project_obj = project
        if project_obj is None and isinstance(context.get('project'), Project):
            project_obj = context['project']
        elif project_obj is None and context.get('project_id'):
            project_obj = Project.objects.filter(id=context['project_id']).first()
        record = AgentRun.objects.create(
            agent_type=self.name,
            project=project_obj,
            trigger_source=context.get('trigger_source', 'api'),
            input_summary=json.dumps(context, ensure_ascii=False, default=str)[:4000],
            model_value=model_value,
            created_by=user if getattr(user, 'is_authenticated', False) else None,
        )
        try:
            result = self.run(context)
            record.output_json = result
            record.verdict = result.get('verdict', 'unknown')
            record.status = 'success' if record.verdict == 'pass' else 'completed'
            record.error_message = '; '.join(result.get('reasons', []))[:2000]
            record.finished_at = timezone.now()
            record.save(update_fields=['output_json', 'verdict', 'status', 'error_message', 'finished_at'])
            return result
        except Exception as exc:  # aqg: top-level boundary — 记录异常并落库，禁止静默丢失
            logger.exception('Agent %s 执行失败', self.name)
            record.status = 'failed'
            record.verdict = 'unknown'
            record.error_message = f'{type(exc).__name__}: {exc}'[:2000]
            record.finished_at = timezone.now()
            record.save(update_fields=['status', 'verdict', 'error_message', 'finished_at'])
            return {'verdict': 'unknown', 'reasons': [record.error_message], 'agent': self.name}
