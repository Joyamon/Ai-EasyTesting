"""Playwright UI 执行器：真实执行 ui_click/ui_fill/ui_assert/wait 并采集脱敏证据。"""
import re
from pathlib import Path
from typing import Dict, Tuple
from urllib.parse import urlsplit
from uuid import uuid4

from django.conf import settings

from model_gateway.safety import redact_sensitive
from .base import BaseExecutor

UI_ACTIONS = {'ui_click', 'ui_fill', 'ui_assert', 'wait'}
MAX_CONSOLE_ENTRIES = 50
MAX_EVIDENCE_TEXT = 500
_BEARER_RE = re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+')
_QUERY_SECRET_RE = re.compile(r'(?i)([?&](?:token|access_token|api_key|password|secret|auth)=)([^&#]+)')


def _sensitive_keys():
    return tuple(settings.AIQA.get('MODEL_GATEWAY', {}).get('SENSITIVE_KEYS', ()))


def redact_text(value, keys=None) -> str:
    """集中脱敏：复用模型网关脱敏规则，并遮蔽 Bearer / 查询串中的敏感凭据。"""
    text = '' if value is None else str(value)
    text = _BEARER_RE.sub('Bearer <REDACTED>', text)
    text = _QUERY_SECRET_RE.sub(r'\1<REDACTED>', text)
    text = redact_sensitive(text, keys or _sensitive_keys())
    return text[:MAX_EVIDENCE_TEXT]


def redact_mapping(mapping: Dict, keys=None) -> Dict:
    keys = tuple(str(k).lower() for k in (keys or _sensitive_keys()))
    result = {}
    for key, value in (mapping or {}).items():
        name = str(key)
        result[name] = ('<REDACTED>' if any(k in name.lower() for k in keys)
                        else redact_text(value, keys))
    return result


def normalize_selector(locator: str) -> str:
    """把契约定位器规范化为 Playwright 选择器语法。"""
    text = str(locator or '').strip()
    if not text:
        return ''
    for prefix in ('xpath=', 'text=', 'css=', 'role=', 'id=', 'label=', 'placeholder='):
        if text.startswith(prefix):
            return text
    if text.startswith('//') or text.startswith('(//'):
        return f'xpath={text}'
    if text.startswith(('#', '.', '[')):
        return f'css={text}'
    return f'text={text}'


def exact_text_selector(locator: str) -> str:
    """text 策略统一转为精确匹配，避免子串命中错误元素。"""
    selector = normalize_selector(locator)
    if not selector.startswith('text='):
        return selector
    raw = selector[len('text='):].strip()
    if raw.startswith('"') and raw.endswith('"'):
        return selector
    return f'text="{raw.replace(chr(34), "")}"'


class PlaywrightSession:
    """一次回放内复用单个无头浏览器实例，结束时确保释放资源。"""

    def __init__(self, base_url: str = '', timeout: float = 10.0, screenshot_dir: str = ''):
        self.base_url = base_url
        self.timeout = timeout
        self.screenshot_dir = screenshot_dir
        self.console = []
        self.error = ''
        self.available = False
        self._pw = None
        self._browser = None
        self._context = None
        self.page = None

    @staticmethod
    def _validate_base_url(base_url: str):
        parts = urlsplit(str(base_url or ''))
        if parts.scheme in ('http', 'https'):
            return
        if parts.scheme == 'file' and settings.AIQA.get('UI', {}).get('ALLOW_FILE'):
            return
        raise ValueError(f'禁止导航到 {parts.scheme or "空"} 协议地址（仅允许 http/https；file:// 需显式开启 AIQA_UI_ALLOW_FILE）')

    def __enter__(self) -> 'PlaywrightSession':
        try:
            self._validate_base_url(self.base_url)
            from playwright.sync_api import sync_playwright

            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=True)
            self._context = self._browser.new_context()
            self.page = self._context.new_page()
            self.page.on('console', lambda msg: self.console.append(
                redact_text(f'{msg.type}: {msg.text}')[:200]))
            if self.base_url:
                self.page.goto(self.base_url, wait_until='domcontentloaded',
                               timeout=max(1, int(self.timeout * 1000)))
            self.available = True
        except Exception as exc:  # aqg: top-level boundary — 浏览器不可用必须以 unknown 落库
            self.error = redact_text(f'Playwright 不可用: {type(exc).__name__}: {exc}')
            self.close()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def close(self):
        # aqg: SyncPlaywright 必须用 stop() 清理其内部事件循环；调用 close() 会静默失败并残留 running loop。
        for resource, method in ((self._context, 'close'), (self._browser, 'close'), (self._pw, 'stop')):
            if resource is not None:
                try:
                    getattr(resource, method)()
                except Exception:  # aqg: top-level boundary — 清理失败不得掩盖原始异常
                    pass
        self._context = self._browser = self._pw = self.page = None
        self.available = False

    def verify_locator(self, strategy: str, locator: str, expected_tag: str = '') -> Tuple[bool, str]:
        """在实时页面校验候选定位器是否唯一命中可见元素，并可选核对标签身份。"""
        if not self.available:
            return False, redact_text(self.error or '页面会话不可用')
        selector = exact_text_selector(locator) if strategy == 'text' else normalize_selector(locator)
        if not selector:
            return False, '定位器为空'
        try:
            target = self.page.locator(selector)
            target.first.wait_for(state='visible', timeout=min(1500, max(1, int(self.timeout * 1000))))
            count = target.count()
            if count != 1:
                return False, f'定位器命中 {count} 个元素（要求唯一可见）'
            if expected_tag:
                tag = target.first.evaluate('el => el.tagName.toLowerCase()')
                if str(tag).lower() != str(expected_tag).lower():
                    return False, f'元素标签与预期不符: 期望 {expected_tag}，实际 {tag}'
            return True, redact_text(selector)
        except Exception as exc:  # aqg: top-level boundary — 定位失败属正常降级输入
            return False, redact_text(f'{type(exc).__name__}: {str(exc)[:200]}')

    def dom_snapshot(self, locator: str = '', strategy: str = '') -> Dict:
        try:
            snapshot = {
                'url': redact_text(self.page.url if self.page else self.base_url),
                'title': redact_text(self.page.title() if self.page else ''),
                'locator': redact_text(locator), 'strategy': strategy,
                'console_count': len(self.console),
            }
            selector = normalize_selector(locator)
            if self.page and selector:
                target = self.page.locator(selector).first
                tag = target.evaluate('el => el.tagName.toLowerCase()')
                input_type = (target.get_attribute('type') or '').lower() if tag == 'input' else ''
                snapshot['tag'] = tag
                snapshot['text'] = ('<REDACTED>' if input_type in ('password', 'hidden')
                                    else redact_text(target.inner_text() or '')[:200])
                snapshot['visible'] = target.is_visible()
            return snapshot
        except Exception as exc:  # aqg: top-level boundary — 取证失败不得打断回放
            return {'url': redact_text(self.base_url), 'locator': redact_text(locator),
                    'strategy': strategy, 'visible': False,
                    'error': redact_text(f'{type(exc).__name__}: {str(exc)[:200]}')}

    def screenshot(self, name: str, step_index: int = 0) -> str:
        conf = settings.AIQA.get('UI', {})
        if not conf.get('SCREENSHOT') or not self.page:
            return ''
        try:
            directory = Path(self.screenshot_dir or conf.get('SCREENSHOT_DIR')
                             or (settings.BASE_DIR / 'artifacts' / 'screenshots')).resolve()
            safe_name = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(name or 'step'))[:48] or 'step'
            target = (directory / f'{safe_name}-{step_index}-{uuid4().hex[:8]}.png').resolve()
            if target.parent != directory:
                return ''
            directory.mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(target))
            return str(target)
        except Exception:  # aqg: top-level boundary — 截图失败不得影响主判定
            return ''


class PlaywrightExecutor(BaseExecutor):
    """执行结构化 UI 步骤；无 base_url 或浏览器不可用时返回 unknown，定位失败返回 failed。"""

    def execute(self, step, variables, base_url='', timeout=10.0, headers=None, session=None):
        name = step.get('name') or step.get('action')
        if session is None:
            return {'name': name, 'status': 'unknown',
                    'error': '缺少 base_url，无法执行 UI 步骤（已拒绝在空白页盲目执行）'}
        return self._run(step, variables, session, timeout)

    @classmethod
    def _evidence(cls, step, variables, session, status, error='', state_extra=None) -> Dict:
        name = step.get('name') or step.get('action')
        locator = step.get('locator') or step.get('xpath') or ''
        strategy = step.get('strategy') or ''
        state = {'variables': redact_mapping(variables)}
        if state_extra:
            state.update(state_extra)
        evidence = {
            'name': name, 'status': status,
            'dom': session.dom_snapshot(locator, strategy),
            'screenshot': session.screenshot(name, int(step.get('index') or 0)),
            'console': list(session.console[-MAX_CONSOLE_ENTRIES:]),
            'state': state,
        }
        if error:
            evidence['error'] = redact_text(error)
        return evidence

    @classmethod
    def _run(cls, step, variables, session, timeout) -> Dict:
        action = step.get('action')
        locator = step.get('locator') or step.get('xpath') or ''
        strategy = step.get('strategy') or ''
        if not session.available:
            return cls._evidence(step, variables, session, 'unknown',
                                 error=session.error or 'Playwright 不可用')
        try:
            if action == 'wait':
                if step.get('selector'):
                    session.page.locator(normalize_selector(step['selector'])).first.wait_for(
                        state='visible', timeout=max(1, int(timeout * 1000)))
                else:
                    ms = step.get('ms')
                    if ms is not None:
                        ms = int(ms)
                        if ms < 0 or ms > timeout * 1000:
                            return cls._evidence(step, variables, session, 'unknown',
                                                 error=f'wait 时长 {ms}ms 超出允许范围 [0, {int(timeout * 1000)}]')
                        session.page.wait_for_timeout(ms)
                    else:
                        session.page.wait_for_timeout(500)
            else:
                selector = normalize_selector(locator)
                if not selector:
                    return cls._evidence(step, variables, session, 'unknown', error='缺少 locator 定位器')
                target = session.page.locator(selector).first
                target.wait_for(state='visible', timeout=max(1, int(timeout * 1000)))
                if action == 'ui_fill':
                    if step.get('value') is None and step.get('text') is None:
                        return cls._evidence(step, variables, session, 'unknown', error='ui_fill 缺少 value 值')
                    target.fill(str(step.get('value') if step.get('value') is not None
                                    else step.get('text') or ''))
                elif action == 'ui_click':
                    target.click()
                elif action == 'ui_assert':
                    expected = step.get('expected') if step.get('expected') is not None else step.get('expect_text')
                    if expected is None or str(expected) == '':
                        return cls._evidence(step, variables, session, 'unknown',
                                             error='ui_assert 缺少 expected 断言值，禁止静默判通过')
                    actual = (target.get_attribute(step['attribute']) if step.get('attribute')
                              else target.inner_text())
                    if step.get('attribute') and actual is None:
                        return cls._evidence(step, variables, session, 'failed',
                                             error=f'属性 {step["attribute"]} 不存在',
                                             state_extra={'expected': redact_text(expected), 'actual': None})
                    matched = (str(expected) == str(actual) if step.get('match') == 'exact'
                               else str(expected) in str(actual or ''))
                    if not matched:
                        return cls._evidence(step, variables, session, 'failed',
                                             error=f'UI 断言失败: 期望包含 {expected}，实际 {actual}',
                                             state_extra={'expected': redact_text(expected),
                                                          'actual': redact_text(actual)})
        except Exception as exc:  # aqg: top-level boundary — 定位/交互失败必须落库为 failed
            return cls._evidence(step, variables, session, 'failed',
                                 error=f'{type(exc).__name__}: {str(exc)[:300]}')
        return cls._evidence(step, variables, session, 'passed')
