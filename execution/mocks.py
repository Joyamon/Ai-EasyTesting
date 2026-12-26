"""离线 Mock Registry：录制脱敏 HTTP 响应快照，按规范化请求指纹确定性回放。"""
import hashlib
import json
import logging
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit

from django.conf import settings
from requests.structures import CaseInsensitiveDict

from model_gateway.safety import redact_sensitive

logger = logging.getLogger(__name__)
SENSITIVE_HEADERS = {'authorization', 'cookie', 'set-cookie', 'proxy-authorization',
                     'x-api-key', 'x-auth-token'}


def _canonical_body(body) -> str:
    if body is None:
        return ''
    if isinstance(body, (dict, list)):
        return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return str(body)


def fingerprint(method: str, url: str, body=None, params=None) -> str:
    """method + path + 规范化 query/params + 规范化请求体 -> 稳定且环境无关的指纹。"""
    parts = urlsplit(str(url or ''))
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    if params:
        items = params.items() if isinstance(params, dict) else params
        pairs += [(str(k), '' if v is None else str(v)) for k, v in items]
    query = urlencode(sorted(pairs))
    raw = '|'.join([str(method or 'GET').upper(), parts.path, query, _canonical_body(body)])
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


class MockResponse:
    """最小 Response 兼容对象，供现有断言与变量提取逻辑复用。"""

    def __init__(self, status_code=200, text='', headers=None):
        self.status_code = int(status_code)
        self.text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)
        self.headers = CaseInsensitiveDict(headers or {})
        self.content = self.text.encode('utf-8')

    @property
    def ok(self) -> bool:
        return 200 <= self.status_code < 400

    def json(self):
        return json.loads(self.text)

    @classmethod
    def from_snapshot(cls, snapshot: Dict) -> 'MockResponse':
        return cls(snapshot.get('status_code', 200), snapshot.get('body', ''), snapshot.get('headers'))


class MockRegistry:
    def __init__(self, directory=None, auto_record=None):
        conf = settings.AIQA['REPLAY']
        self.directory = Path(directory or conf.get('MOCK_DIR') or (settings.BASE_DIR / 'mocks'))
        self.auto_record = conf.get('AUTO_RECORD', False) if auto_record is None else auto_record
        self._cache: Dict[str, Dict] = {}
        self.load()

    @staticmethod
    def fingerprint(method: str, url: str, body=None, params=None) -> str:
        return fingerprint(method, url, body, params)

    def load(self):
        self._cache = {}
        if not self.directory.exists():
            return
        for path in sorted(self.directory.glob('*.json')):
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError) as exc:
                logger.warning('忽略损坏的离线快照 %s: %s', path, exc)
                continue
            if isinstance(data, dict):
                self._cache[data.get('fingerprint') or path.stem] = data

    def lookup(self, method: str, url: str, body=None, params=None) -> Optional[MockResponse]:
        snapshot = self._cache.get(fingerprint(method, url, body, params))
        return MockResponse.from_snapshot(snapshot) if snapshot else None

    @staticmethod
    def _sanitize(value, keys) -> str:
        return redact_sensitive(str(value), keys)

    def record(self, method: str, url: str, status_code: int, response_body,
               request_body=None, params=None, headers=None) -> str:
        keys = sorted(set(settings.AIQA['MODEL_GATEWAY'].get('SENSITIVE_KEYS') or [])
                      | SENSITIVE_HEADERS)
        safe_headers = {}
        for key, value in (headers or {}).items():
            safe_headers[str(key)] = ('<REDACTED>' if str(key).lower() in SENSITIVE_HEADERS
                                      else self._sanitize(value, keys))
        fp = fingerprint(method, url, request_body, params)
        payload = {
            'fingerprint': fp,
            'method': str(method or 'GET').upper(),
            'url': self._sanitize(url, keys),
            'params': dict(params or {}),
            'status_code': int(status_code),
            'body': self._sanitize(response_body, keys),
            'headers': safe_headers,
        }
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f'{fp}.json'
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        self._cache[fp] = payload
        return str(path)


_REGISTRIES: Dict[tuple, MockRegistry] = {}


def get_registry() -> MockRegistry:
    conf = settings.AIQA['REPLAY']
    key = (str(conf.get('MOCK_DIR') or ''), bool(conf.get('AUTO_RECORD', False)))
    if key not in _REGISTRIES:
        _REGISTRIES[key] = MockRegistry(directory=conf.get('MOCK_DIR'),
                                        auto_record=conf.get('AUTO_RECORD', False))
    return _REGISTRIES[key]
