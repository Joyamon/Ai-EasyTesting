"""六类 Agent 实现：Generator / Planner / Runner / Analyzer / Healer / Optimizer。"""
import hashlib
import json
import re
from typing import Dict, List

from .base import BaseAgent

SCHEMA_VERSION = 'ai-easytesting/v1'
PRIORITY_ORDER = {'P0': 0, 'P1': 1, 'P2': 2, 'P3': 3, 'P4': 4}


def _contract_key(contract: Dict):
    """契约编号：仅接受非空字符串 contract_id 或结构化契约的字符串 id，忽略数据库主键。"""
    for key in ('contract_id', 'id'):
        cid = contract.get(key)
        if isinstance(cid, str) and cid.strip():
            return cid
    return None


def fingerprint_failure(error_type: str, message: str, endpoint: str = '') -> str:
    raw = '|'.join([
        (error_type or '').strip().lower(),
        re.sub(r'\d+', '#', (message or '').strip().lower())[:200],
        (endpoint or '').strip().lower(),
    ])
    return hashlib.md5(raw.encode('utf-8')).hexdigest()[:16]


def classify_failure(error_message: str, detail: str = '') -> str:
    """失败归因：先排除网络/传输层异常，再识别定位失效，最后归类业务断言失败。"""
    text = f'{error_message or ""} {detail or ""}'.lower()
    # 传输层错误优先：即使发生在 locator.click 期间也不能误判为用例定位失效。
    if any(k in text for k in ('connectionerror', 'connection refused', 'dns', 'net::err_',
                               '502', '503', '504', 'network unreachable')):
        return 'env_issue'
    # 明确的定位失效信号（不依赖超时措辞）。
    if any(k in text for k in ('locatornotfound', 'nosuchelement', 'element detached',
                               'stale element', 'strict mode violation', '元素未找到')):
        return 'stale_case'
    if any(k in text for k in ('timeout', 'timed out')):
        # Playwright 定位/交互超时属于选择器失效；页面导航或接口超时属于环境问题。
        locator_ops = ('locator.wait_for', 'waiting for locator', 'locator.click',
                       'locator.fill', 'locator.press', 'locator.assert')
        return 'stale_case' if any(k in text for k in locator_ops) else 'env_issue'
    if any(k in text for k in ('selector', '元素未找到')):
        return 'stale_case'
    if any(k in text for k in ('flaky', 'intermittent')):
        return 'flaky'
    if any(k in text for k in ('assertionerror', 'status_code', 'expected', '500', '断言')):
        return 'product_bug'
    return 'unknown'


class GeneratorAgent(BaseAgent):
    """需求 + RAG 上下文 -> 待审用例契约草案。"""
    name = 'generator'
    requires_llm = True

    SYSTEM_PROMPT = (
        '你是资深测试架构师。只输出 JSON 数组，每个元素是一个合法的 ai-easytesting/v1 契约对象，'
        '字段含 schemaVersion、id、title、priority、steps。覆盖正常流、边界值与异常流，'
        '每个 step 的 action 只能是 api_request | assert | ui_click | ui_fill | ui_assert | wait | set_var。'
    )

    def run(self, context: Dict) -> Dict:
        text = str(context.get('requirement_text') or '').strip()
        mode = context.get('mode', 'llm')
        if mode == 'explore':
            return self._compile_exploration(context)
        if not text:
            return {'verdict': 'unknown', 'reasons': ['需求内容为空'], 'contracts': []}

        snippets = context.get('knowledge_snippets') or []
        reasons: List[str] = []

        if mode in ('llm', 'hybrid'):
            from model_gateway.gateway import ModelGateway, extract_json_list
            knowledge = '\n'.join(f'[{s.get("title")}] {s.get("text", "")[:500]}' for s in snippets)
            prompt = f'【需求】\n{text[:6000]}\n\n【业务知识】\n{knowledge[:4000]}\n'
            response, usage = ModelGateway(context.get('model_value', '')).call(prompt, self.SYSTEM_PROMPT)
            items = extract_json_list(response) if response else None
            if not items:
                if mode == 'llm':
                    return {'verdict': 'unknown',
                            'reasons': [usage.get('error', '模型未返回合法契约 JSON')],
                            'contracts': []}
                reasons.append('模型不可用，已按 hybrid 策略降级为规则生成')
            else:
                drafts = []
                for index, item in enumerate(items, 1):
                    draft = self._normalize(item, index, 'ai_generated')
                    if draft:
                        drafts.append(draft)
                if drafts:
                    return {'verdict': 'pass', 'reasons': reasons, 'contracts': drafts,
                            'review_required': True, 'usage': usage}
                reasons.append('模型输出未通过契约校验')

        # 规则生成（明确标注 source=rule_based，不冒充 AI）
        drafts = self._rule_based(text, context.get('requirement_id'), snippets)
        return {'verdict': 'pass', 'reasons': reasons, 'contracts': drafts,
                'review_required': True, 'source': 'rule_based'}

    @staticmethod
    def _compile_exploration(context: Dict) -> Dict:
        """把探索步骤编译为待审契约草案，绝不直接执行。"""
        from execution.contracts import validate_contract

        import uuid

        allowed = {'ui_click', 'ui_fill', 'ui_assert', 'wait', 'api_request', 'assert', 'set_var'}
        fields = {'action', 'name', 'locator', 'xpath', 'value', 'text', 'target_text', 'expected',
                  'expect_text', 'attribute', 'match', 'strategy', 'method', 'url', 'body', 'params',
                  'expect', 'ms', 'selector', 'headers'}
        required = {
            'ui_click': ('locator', 'xpath'), 'ui_fill': ('locator', 'xpath'),
            'ui_assert': ('locator', 'xpath'), 'wait': (),
            'api_request': ('url',), 'assert': (), 'set_var': (),
        }
        steps = []
        for index, raw in enumerate(context.get('exploration_steps') or [], 1):
            if not isinstance(raw, dict) or raw.get('action') not in allowed:
                return {'verdict': 'unknown', 'reasons': [f'探索步骤 {index} 动作非法'], 'contracts': []}
            action = raw['action']
            if not any(raw.get(key) for key in required[action]):
                return {'verdict': 'unknown', 'reasons': [f'探索步骤 {index} 缺少必要字段'], 'contracts': []}
            if action == 'ui_assert' and raw.get('expected') is None and raw.get('expect_text') is None:
                return {'verdict': 'unknown', 'reasons': [f'探索步骤 {index} 缺少断言期望值'], 'contracts': []}
            steps.append({k: v for k, v in raw.items() if k in fields})
        if not steps:
            return {'verdict': 'unknown', 'reasons': ['探索步骤为空'], 'contracts': []}
        req_id = context.get('requirement_id')
        draft = {
            'schemaVersion': SCHEMA_VERSION,
            'id': context.get('contract_id') or f'EXPLORE-{uuid.uuid4().hex[:8]}',
            'title': str(context.get('requirement_text') or '探索生成用例')[:120],
            'priority': 'P2', 'source': 'ai_generated', 'status': 'draft',
            'traceability': {'requirement_id': req_id} if req_id else {},
            'steps': steps,
        }
        ok, errors = validate_contract(draft)
        if not ok:
            return {'verdict': 'unknown', 'reasons': errors, 'contracts': []}
        return {'verdict': 'pass', 'contracts': [draft], 'review_required': True,
                'source': 'exploration_compiled', 'reasons': []}

    @staticmethod
    def _normalize(item: Dict, index: int, source: str) -> Dict:
        from execution.contracts import validate_contract

        item.setdefault('schemaVersion', SCHEMA_VERSION)
        item.setdefault('id', f'GEN-{index:03d}')
        item.setdefault('title', f'生成用例 {index}')
        item.setdefault('priority', 'P2')
        item.setdefault('status', 'draft')
        item.setdefault('source', source)
        ok, _ = validate_contract(item)
        return item if ok else None

    @staticmethod
    def _rule_based(text: str, requirement_id, snippets: List[Dict]) -> List[Dict]:
        points = [p.strip() for p in re.split(r'[\n。；;]+', text) if len(p.strip()) >= 4]
        drafts = []
        for index, point in enumerate(points[:8], 1):
            drafts.append({
                'schemaVersion': SCHEMA_VERSION,
                'id': f'RULE-{index:03d}',
                'title': point[:120],
                'priority': 'P0' if index == 1 else 'P2',
                'source': 'rule_based',
                'status': 'draft',
                'traceability': {'requirement_id': requirement_id} if requirement_id else {},
                'knowledge_refs': [s.get('document_id') for s in snippets[:3]],
                'steps': [
                    {'action': 'assert', 'name': '需求验证点', 'description': point,
                     'expected': '符合需求描述且无异常报错'},
                ],
            })
        if not drafts:
            drafts.append({
                'schemaVersion': SCHEMA_VERSION, 'id': 'RULE-001',
                'title': '需求基础校验', 'priority': 'P1', 'source': 'rule_based',
                'status': 'draft',
                'steps': [{'action': 'assert', 'name': '基础校验', 'expected': '功能正常'}],
            })
        return drafts


class PlannerAgent(BaseAgent):
    name = 'planner'

    def run(self, context: Dict) -> Dict:
        contracts = context.get('contracts') or []
        requirement_id = context.get('requirement_id')
        limit = int(context.get('limit') or 100)
        selected, seen, skipped = [], set(), 0
        for contract in contracts:
            if contract.get('status') == 'disabled':
                continue
            if requirement_id is not None and str(contract.get('traceability', {}).get('requirement_id')) != str(requirement_id):
                continue
            cid = _contract_key(contract)
            if cid is None:
                skipped += 1
                continue
            if cid in seen:
                continue
            seen.add(cid)
            selected.append(contract)
        selected.sort(key=lambda c: PRIORITY_ORDER.get(str(c.get('priority')), 9))
        reasons = [f'跳过 {skipped} 条缺少有效契约编号的契约'] if skipped else []
        return {'verdict': 'pass', 'selected_ids': [_contract_key(c) for c in selected[:limit]],
                'count': min(len(selected), limit), 'strategy': 'priority_then_dedup', 'reasons': reasons}


class RunnerAgent(BaseAgent):
    name = 'runner'

    def run(self, context: Dict) -> Dict:
        from execution.replay import replay_contract

        contract = context.get('contract')
        if not isinstance(contract, dict):
            return {'verdict': 'unknown', 'reasons': ['缺少结构化契约'], 'llm_calls': 0}
        outcome = replay_contract(contract, base_url=context.get('base_url', ''))
        return {**outcome, 'agent': self.name, 'llm_calls': 0}


class AnalyzerAgent(BaseAgent):
    name = 'analyzer'

    def run(self, context: Dict) -> Dict:
        clusters: Dict[str, Dict] = {}
        for item in context.get('failures') or []:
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
        return {'verdict': 'pass', 'clusters': list(clusters.values()),
                'total_failures': len(context.get('failures') or []), 'reasons': []}

    @staticmethod
    def _suggestion(category: str) -> str:
        return {
            'env_issue': '检查环境连通性与服务健康，勿修改用例',
            'stale_case': '提交 Healer Agent 生成候选定位器修复并人工审批',
            'flaky': '隔离不稳定用例并重复执行验证',
            'product_bug': '疑似产品缺陷，生成缺陷草稿并关联证据包',
            'unknown': '证据不足，补充截图/响应/日志后再判定',
        }.get(category, '证据不足，补充证据后再判定')


class HealerAgent(BaseAgent):
    name = 'healer'
    STRATEGY_LADDER = ('xpath', 'text', 'ocr', 'image', 'llm')
    UNAVAILABLE_REASONS = {
        'ocr': '未接入 OCR 引擎',
        'image': '未接入视觉识别模型',
        'llm': '模型网关未配置或未提供候选定位器',
    }

    def run(self, context: Dict) -> Dict:
        original = str(context.get('original_locator') or '').strip()
        strategy = str(context.get('strategy') or 'text')
        if not original:
            return {'verdict': 'unknown', 'reasons': ['缺少原定位器'], 'suggestions': []}
        if strategy not in self.STRATEGY_LADDER:
            return {'verdict': 'unknown', 'reasons': [f'未知定位策略: {strategy}'], 'suggestions': []}
        session = context.get('page_session')
        if session is None:
            return self._legacy_suggestion(context, original, strategy)
        return self._verify_ladder(context, original, session)

    @staticmethod
    def _legacy_suggestion(context: Dict, original: str, strategy: str) -> Dict:
        verified = bool(context.get('verified'))
        suggestion = {
            'original_locator': original,
            'suggested_locator': context.get('suggested_locator') or original,
            'strategy': strategy, 'verified': verified, 'review_required': True,
        }
        return {'verdict': 'pass' if verified else 'unknown', 'suggestions': [suggestion],
                'reasons': [] if verified else ['候选修复尚未在实时页面校验通过，禁止自动应用']}

    def _verify_ladder(self, context: Dict, original: str, session) -> Dict:
        target_text = str(context.get('target_text') or '').strip()
        candidate_xpath = str(context.get('candidate_xpath') or '').strip()
        expected_tag = str(context.get('expected_tag') or '').strip()
        # 仅 xpath / text 具备真实实时校验能力；ocr / image / llm 未接入引擎，
        # 即便调用方透传候选选择器也不得冒用这些策略名标记为 verified。
        candidates = {
            'xpath': [candidate_xpath,
                      original if original.startswith(('xpath=', '//', '(//')) else ''],
            'text': [f'text={target_text}' if target_text else '',
                     original if original.startswith('text=') else ''],
        }
        attempts, suggestion = [], None
        for level in self.STRATEGY_LADDER:
            if level not in candidates:
                attempts.append({'strategy': level, 'status': 'unavailable',
                                 'reason': self.UNAVAILABLE_REASONS[level]})
                continue
            provided = [c for c in candidates[level] if c]
            if not provided:
                attempts.append({'strategy': level, 'status': 'unavailable',
                                 'reason': '未提供候选定位器'})
                continue
            for candidate in provided:
                ok, detail = session.verify_locator(level, candidate, expected_tag=expected_tag)
                if ok:
                    attempts.append({'strategy': level, 'status': 'verified', 'locator': candidate})
                    suggestion = {
                        'original_locator': original, 'suggested_locator': candidate,
                        'strategy': level, 'verified': True, 'review_required': True,
                    }
                    break
                attempts.append({'strategy': level, 'status': 'failed',
                                 'locator': candidate, 'reason': detail})
            if suggestion:
                # 审计轨迹保留完整五级降级链：未启用层级明确标注 unavailable，而非静默省略。
                for level in self.STRATEGY_LADDER[self.STRATEGY_LADDER.index(level) + 1:]:
                    attempts.append({'strategy': level, 'status': 'unavailable',
                                     'reason': self.UNAVAILABLE_REASONS.get(level, '未提供候选定位器')})
                break
        return {
            'verdict': 'pass' if suggestion else 'unknown',
            'suggestions': [suggestion] if suggestion else [],
            'attempts': attempts, 'ladder': list(self.STRATEGY_LADDER),
            'reasons': [] if suggestion else ['实时定位降级链均未在页面校验通过，禁止自动应用'],
        }


class OptimizerAgent(BaseAgent):
    name = 'optimizer'

    def run(self, context: Dict) -> Dict:
        contracts = context.get('contracts') or []
        bundles = context.get('evidence') or []
        keys = [(c, _contract_key(c)) for c in contracts]
        ids = [cid for _, cid in keys if cid is not None]
        duplicates = sorted({cid for cid in ids if ids.count(cid) > 1})
        missing_evidence = [cid for c, cid in keys if cid is not None and not c.get('evidence_complete', True)]
        unknown_bundles = sum(1 for b in bundles if b.get('verdict') == 'unknown')
        unkeyed = len(keys) - len(ids)
        reasons = [f'跳过 {unkeyed} 条缺少有效契约编号的契约'] if unkeyed else []
        return {
            'verdict': 'pass',
            'total_contracts': len(contracts),
            'duplicate_ids': duplicates,
            'missing_evidence_ids': missing_evidence,
            'unknown_bundles': unknown_bundles,
            'recommendations': [
                '合并重复用例契约' if duplicates else None,
                '补齐缺失证据的用例' if missing_evidence else None,
                '排查 unknown 判定的证据缺口' if unknown_bundles else None,
            ],
            'reasons': reasons,
        }
