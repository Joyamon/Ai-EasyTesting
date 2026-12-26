"""多 Agent 编排层：Generator / Planner / Analyzer / Healer / Optimizer。

设计约束：
- 所有 Agent 输出结构化 JSON，写操作必须由人工审阅或门禁确认；
- 确定性可完成的职责（Planner / Analyzer 聚类 / Optimizer）不调用 LLM；
- 模型不可用时返回 unknown 并说明原因，禁止静默降级为成功。
"""
import hashlib
import json
import logging
import re
from typing import Dict, List, Optional

from django.utils import timezone

from .contracts import SCHEMA_VERSION, validate_contract
from .evidence import VERDICT_PASS, VERDICT_UNKNOWN

logger = logging.getLogger(__name__)


def fingerprint_failure(error_type: str, message: str, endpoint: str = '') -> str:
    """生成稳定的失败签名，用于聚类。"""
    raw = '|'.join([
        (error_type or '').strip().lower(),
        re.sub(r'\d+', '#', (message or '').strip().lower())[:200],
        (endpoint or '').strip().lower(),
    ])
    return hashlib.md5(raw.encode('utf-8')).hexdigest()[:16]


def classify_failure(error_message: str, detail: str = '') -> str:
    """将失败归类为环境故障 / 用例过期 / 不稳定 / 产品缺陷 / 未知。"""
    text = f'{error_message or ""} {detail or ""}'.lower()
    if any(k in text for k in ('connectionerror', 'connection refused', 'timeout', 'dns', '502', '503', '504', 'network unreachable')):
        return 'env_issue'
    if any(k in text for k in ('locatornotfound', 'nosuchelement', 'element detached', 'stale element', 'selector', '元素未找到')):
        return 'stale_case'
    if any(k in text for k in ('flaky', 'intermittent')):
        return 'flaky'
    if any(k in text for k in ('assertionerror', 'status_code', 'expected', '500', '断言')):
        return 'product_bug'
    return 'unknown'


class BaseAgent:
    name = 'base'
    requires_llm = False

    def run(self, context: Dict) -> Dict:
        raise NotImplementedError

    def _call_model(self, prompt: str, model_value: str = '') -> str:
        from generator.llm_service import call_llm  # 延迟导入，复用现有模型配置
        return call_llm(prompt, model_value)

    def execute(self, context: Dict, user=None, model_value: str = '') -> Dict:
        """带执行记录的 Agent 入口。"""
        from .models import AgentRun

        record = AgentRun.objects.create(
            agent_type=self.name,
            project_id=context.get('project_id'),
            trigger_source=context.get('trigger_source', 'manual'),
            input_summary=json.dumps(context, ensure_ascii=False, default=str)[:4000],
            model_value=model_value,
            created_by=user if getattr(user, 'is_authenticated', False) else None,
        )
        try:
            result = self.run(context)
            record.output_json = result
            record.verdict = result.get('verdict', VERDICT_UNKNOWN)
            record.status = 'success' if record.verdict == VERDICT_PASS else 'completed'
            record.error_message = '; '.join(result.get('reasons', []))[:2000]
            record.finished_at = timezone.now()
            record.save(update_fields=['output_json', 'verdict', 'status', 'error_message', 'finished_at'])
            return result
        except Exception as exc:  # aqg: top-level boundary — 记录异常并落库，避免任务静默丢失
            logger.exception('Agent %s 执行失败', self.name)
            record.status = 'failed'
            record.verdict = VERDICT_UNKNOWN
            record.error_message = f'{type(exc).__name__}: {exc}'[:2000]
            record.finished_at = timezone.now()
            record.save(update_fields=['status', 'verdict', 'error_message', 'finished_at'])
            return {'verdict': VERDICT_UNKNOWN, 'reasons': [record.error_message], 'agent': self.name}


class GeneratorAgent(BaseAgent):
    """从需求文本生成待人工审阅的用例契约草案。"""
    name = 'generator'
    requires_llm = True

    PROMPT = """你是资深测试工程师。根据需求生成测试用例契约，只输出 JSON 数组，不要解释。
每个对象字段：schemaVersion(固定 ai-easytesting/v1)、id(TC-开头唯一标识)、title、priority(P0-P4)、
steps(数组，每项含 action=api_request|assert、name、method、url、body、expect)。
覆盖正常流、边界值、异常流。需求：
{requirement}
"""

    def run(self, context: Dict) -> Dict:
        requirement = str(context.get('requirement_text') or '').strip()
        if not requirement:
            return {'verdict': VERDICT_UNKNOWN, 'reasons': ['需求内容为空'], 'contracts': []}

        response = self._call_model(self.PROMPT.format(requirement=requirement[:6000]),
                                    context.get('model_value', ''))
        if not response:
            return {'verdict': VERDICT_UNKNOWN,
                    'reasons': ['未配置可用大模型或模型返回为空，未生成契约'], 'contracts': []}

        try:
            match = re.search(r'(\[[\s\S]*\])', response)
            raw_items = json.loads(match.group(1) if match else response)
        except (ValueError, TypeError) as exc:
            return {'verdict': VERDICT_UNKNOWN, 'reasons': [f'模型响应解析失败: {exc}'], 'contracts': []}

        if not isinstance(raw_items, list):
            return {'verdict': VERDICT_UNKNOWN, 'reasons': ['模型响应不是 JSON 数组'], 'contracts': []}

        drafts: List[Dict] = []
        errors: List[str] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            item.setdefault('schemaVersion', SCHEMA_VERSION)
            item.setdefault('status', 'draft')
            item.setdefault('source', 'ai_generated')
            ok, errs = validate_contract(item)
            if ok:
                drafts.append(item)
            else:
                errors.append(f'{item.get("id", "?")}: ' + '; '.join(errs))
        return {
            'verdict': VERDICT_PASS if drafts else VERDICT_UNKNOWN,
            'reasons': errors,
            'contracts': drafts,
            'review_required': True,
        }


class PlannerAgent(BaseAgent):
    """确定性用例选择与排序：优先级 + 需求关联 + 去重。"""
    name = 'planner'

    PRIORITY_ORDER = {'P0': 0, 'P1': 1, 'P2': 2, 'P3': 3, 'P4': 4}

    def run(self, context: Dict) -> Dict:
        contracts = context.get('contracts') or []
        requirement_id = context.get('requirement_id')
        limit = int(context.get('limit') or 100)
        seen = set()
        selected = []
        for contract in contracts:
            if contract.get('status') == 'disabled':
                continue
            if requirement_id is not None and str(contract.get('traceability', {}).get('requirement_id')) != str(requirement_id):
                continue
            cid = contract.get('id')
            if cid in seen:
                continue
            seen.add(cid)
            selected.append(contract)
        selected.sort(key=lambda c: self.PRIORITY_ORDER.get(str(c.get('priority')), 9))
        selected = selected[:limit]
        return {
            'verdict': VERDICT_PASS,
            'selected_ids': [c.get('id') for c in selected],
            'count': len(selected),
            'strategy': 'priority_then_dedup',
            'reasons': [],
        }


class AnalyzerAgent(BaseAgent):
    """失败聚类与根因归类（确定性规则，零模型成本）。"""
    name = 'analyzer'

    def run(self, context: Dict) -> Dict:
        failures = context.get('failures') or []
        clusters: Dict[str, Dict] = {}
        for item in failures:
            error = str(item.get('error') or item.get('error_message') or '')
            detail = str(item.get('detail') or '')
            endpoint = str(item.get('endpoint') or '')
            fp = fingerprint_failure(item.get('error_type') or error.split(':')[0], error, endpoint)
            category = classify_failure(error, detail)
            if fp not in clusters:
                clusters[fp] = {
                    'fingerprint': fp, 'category': category, 'count': 0,
                    'sample_error': error[:500], 'endpoint': endpoint,
                    'case_ids': [], 'suggestion': self._suggestion(category),
                }
            clusters[fp]['count'] += 1
            if item.get('case_id'):
                clusters[fp]['case_ids'].append(item['case_id'])
        return {
            'verdict': VERDICT_PASS,
            'clusters': list(clusters.values()),
            'total_failures': len(failures),
            'reasons': [],
        }

    @staticmethod
    def _suggestion(category: str) -> str:
        return {
            'env_issue': '检查测试环境连通性与服务健康状态，重试前不要修改用例',
            'stale_case': '疑似定位器失效，提交 Healer Agent 生成候选修复并人工审批',
            'flaky': '隔离不稳定用例并重复执行验证，避免进入发布门禁',
            'product_bug': '疑似产品缺陷，生成缺陷草稿并关联需求与证据包',
            'unknown': '证据不足，补充截图/响应/日志后再判定',
        }.get(category, '证据不足，补充证据后再判定')


class HealerAgent(BaseAgent):
    """定位器自愈：按分级降级链产出候选修复，必须经实时页面校验。"""
    name = 'healer'
    requires_llm = False

    STRATEGY_LADDER = ('xpath', 'text', 'ocr', 'image', 'llm')

    def run(self, context: Dict) -> Dict:
        original = str(context.get('original_locator') or '').strip()
        if not original:
            return {'verdict': VERDICT_UNKNOWN, 'reasons': ['缺少原定位器'], 'suggestions': []}
        verified = bool(context.get('verified'))
        strategy = str(context.get('strategy') or 'text')
        if strategy not in self.STRATEGY_LADDER:
            return {'verdict': VERDICT_UNKNOWN, 'reasons': [f'未知定位策略: {strategy}'], 'suggestions': []}
        suggestion = {
            'original_locator': original,
            'suggested_locator': context.get('suggested_locator') or original,
            'strategy': strategy,
            'verified': verified,
            'review_required': True,
        }
        return {
            'verdict': VERDICT_PASS if verified else VERDICT_UNKNOWN,
            'suggestions': [suggestion],
            'reasons': [] if verified else ['候选修复尚未在实时页面校验通过，禁止自动应用'],
        }


class OptimizerAgent(BaseAgent):
    """确定性质量洞察：统计证据缺失、重复与不稳定风险。"""
    name = 'optimizer'

    def run(self, context: Dict) -> Dict:
        contracts = context.get('contracts') or []
        ids = [c.get('id') for c in contracts]
        duplicates = sorted({cid for cid in ids if ids.count(cid) > 1})
        missing_evidence = [c.get('id') for c in contracts if not c.get('evidence_complete', True)]
        return {
            'verdict': VERDICT_PASS,
            'total_contracts': len(contracts),
            'duplicate_ids': duplicates,
            'missing_evidence_ids': missing_evidence,
            'recommendations': [
                '合并重复用例契约' if duplicates else None,
                '补齐缺失证据的用例' if missing_evidence else None,
            ],
            'reasons': [],
        }
