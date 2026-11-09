"""访客浏览器与操作系统识别：从 User-Agent 或 Client Hints 解析规范标签。

该模块是访客记录标签的唯一解析入口，中间件写入与模型属性读取都复用这里，
避免两套解析逻辑产生不一致。
"""

BROWSER_LABELS = ('Chrome', 'Edge', 'Opera', 'Firefox', 'Safari', 'IE', 'Unknown')
PLATFORM_LABELS = ('Windows', 'MacOS', 'Linux', 'Android', 'iOS', 'ChromeOS', 'Unknown')

_BROWSER_BY_LOWER = {label.lower(): label for label in BROWSER_LABELS}
_PLATFORM_BY_LOWER = {label.lower(): label for label in PLATFORM_LABELS}


def _canonical_label(value, mapping):
    if not value:
        return None
    return mapping.get(value.strip().strip('"').lower())


def _lowered(value):
    return (value or '').strip().strip('"').lower()


def detect_browser(user_agent='', client_hints=''):
    """返回规范浏览器名称；Client Hints 优先于 User-Agent。"""
    hints = _lowered(client_hints)
    if hints:
        if 'microsoft edge' in hints or 'edg' in hints:
            return 'Edge'
        if 'opera' in hints or 'opr' in hints:
            return 'Opera'
        if 'firefox' in hints:
            return 'Firefox'
        if 'chrome' in hints or 'chromium' in hints:
            return 'Chrome'
        if 'safari' in hints:
            return 'Safari'

    ua = _lowered(user_agent)
    if 'edg/' in ua or 'edge/' in ua or 'edgios/' in ua or 'edga/' in ua:
        return 'Edge'
    if 'opr/' in ua or 'opera' in ua:
        return 'Opera'
    if 'firefox/' in ua:
        return 'Firefox'
    if 'chrome/' in ua or 'crios/' in ua:
        return 'Chrome'
    if 'safari/' in ua:
        return 'Safari'
    if 'msie' in ua or 'trident' in ua:
        return 'IE'
    return 'Unknown'


def detect_platform(user_agent='', client_hints=''):
    """返回规范操作系统名称；Client Hints 优先于 User-Agent。"""
    hints = _lowered(client_hints)
    if hints:
        if 'chrome os' in hints or 'chromeos' in hints or 'cros' in hints:
            return 'ChromeOS'
        if 'android' in hints:
            return 'Android'
        if 'ios' in hints or 'ipados' in hints:
            return 'iOS'
        if 'mac' in hints:
            return 'MacOS'
        if 'windows' in hints:
            return 'Windows'
        if 'linux' in hints:
            return 'Linux'

    ua = _lowered(user_agent)
    if 'cros' in ua or 'chrome os' in ua:
        return 'ChromeOS'
    if 'android' in ua:
        return 'Android'
    if 'iphone' in ua or 'ipad' in ua or 'ipod' in ua or 'ios' in ua:
        return 'iOS'
    if 'windows' in ua:
        return 'Windows'
    if 'mac os x' in ua or 'macintosh' in ua:
        return 'MacOS'
    if 'linux' in ua:
        return 'Linux'
    return 'Unknown'


def normalize_browser(value):
    """兼容规范标签、原始 User-Agent 与原始 Sec-CH-UA 头的归一化。"""
    value = (value or '').strip()
    canonical = _canonical_label(value, _BROWSER_BY_LOWER)
    if canonical:
        return canonical
    return detect_browser(value, value)


def normalize_platform(value):
    """兼容规范标签、原始 User-Agent 与原始 Sec-CH-UA-Platform 头的归一化。"""
    value = (value or '').strip()
    canonical = _canonical_label(value, _PLATFORM_BY_LOWER)
    if canonical:
        return canonical
    return detect_platform(value, value)
