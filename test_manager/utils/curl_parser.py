"""解析浏览器复制得到的 cURL 命令，转换为用例表单字段。"""

import json
import shlex


class CurlParseError(ValueError):
    """cURL 文本无法解析。"""


_VALUE_FLAGS = {
    '-X': 'method',
    '--request': 'method',
    '-H': 'header',
    '--header': 'header',
    '-d': 'data',
    '--data': 'data',
    '--data-raw': 'data',
    '--data-binary': 'data',
    '--data-urlencode': 'data',
    '-F': 'form',
    '--form': 'form',
    '--url': 'url',
    '-A': 'user-agent',
    '--user-agent': 'user-agent',
    '-e': 'referer',
    '--referer': 'referer',
    '-b': 'cookie',
    '--cookie': 'cookie',
    '-u': 'user',
    '--user': 'user',
    '--cert': 'cert',
    '--key': 'key',
    '--cacert': 'cacert',
    '-o': 'output',
    '--output': 'output',
}

_IGNORED_MESSAGES = {
    'cookie': '暂不支持 -b/--cookie，请改用 -H "Cookie: ..."',
    'user': '暂不支持 -u/--user，请改用 -H "Authorization: ..."',
    'cert': '已忽略 --cert（暂不支持客户端证书）',
    'key': '已忽略 --key（暂不支持客户端证书私钥）',
    'cacert': '已忽略 --cacert（暂不支持自定义 CA）',
    'output': '已忽略 -o/--output（导出文件与用例无关）',
}

_FLAGLESS_IGNORED = {
    '-k': '已忽略 -k/--insecure（暂不支持跳过证书校验）',
    '--insecure': '已忽略 -k/--insecure（暂不支持跳过证书校验）',
    '--compressed': '已忽略 --compressed（是否压缩由 requests 自动协商）',
    '-s': '已忽略 -s/--silent',
    '--silent': '已忽略 -s/--silent',
    '-v': '已忽略 -v/--verbose',
    '--verbose': '已忽略 -v/--verbose',
    '-L': '已忽略 -L/--location（默认跟随重定向）',
    '--location': '已忽略 -L/--location（默认跟随重定向）',
}


def _tokenize(command):
    text = command.replace('\\\r\n', ' ').replace('\\\n', ' ')
    try:
        tokens = shlex.split(text, posix=True)
    except ValueError as exc:
        raise CurlParseError(f'cURL 引号或转义不完整：{exc}') from exc
    if not tokens:
        raise CurlParseError('cURL 内容为空')

    if tokens[0].lower().endswith('curl'):
        tokens = tokens[1:]
    warnings = []
    for index, token in enumerate(tokens):
        if index > 0 and token.lower() == 'curl':
            warnings.append('检测到多条命令，仅解析第一条')
            tokens = tokens[:index]
            break
    return tokens, warnings


def _split_flag_with_value(token):
    if token.startswith('--') and '=' in token:
        name, value = token.split('=', 1)
        if name in _VALUE_FLAGS:
            return name, value
    return None, None


def parse_curl(command):
    """把 cURL 命令解析为 {method,url,headers,body,body_format,warnings}。"""
    tokens, warnings = _tokenize(command)

    url = None
    method = None
    headers = {}
    data_parts = []
    form_parts = {}
    has_form = False

    index = 0
    while index < len(tokens):
        token = tokens[index]

        name, inline_value = _split_flag_with_value(token)
        if name:
            kind = _VALUE_FLAGS[name]
            value = inline_value
            index += 1
        elif token in _VALUE_FLAGS:
            kind = _VALUE_FLAGS[token]
            if index + 1 >= len(tokens):
                raise CurlParseError(f'参数 {token} 缺少取值')
            value = tokens[index + 1]
            index += 2
        elif token in ('-I', '--head'):
            method = 'HEAD'
            index += 1
            continue
        elif token in _FLAGLESS_IGNORED:
            warnings.append(_FLAGLESS_IGNORED[token])
            index += 1
            continue
        elif token.startswith('-') and token != '-':
            warnings.append(f'已忽略未识别的参数 {token}')
            index += 1
            continue
        else:
            if url is None:
                url = token
            else:
                warnings.append(f'已忽略多余位置参数 {token}')
            index += 1
            continue

        if kind == 'method':
            method = (value or '').strip().upper() or None
        elif kind == 'header':
            if ':' in value:
                key, header_value = value.split(':', 1)
                key = key.strip()
                if key:
                    headers[key] = header_value.strip()
            else:
                warnings.append(f'已忽略无法解析的请求头 {value}')
        elif kind == 'data':
            if value.startswith('@'):
                warnings.append('暂不支持从文件读取请求体（-d @file）')
            else:
                data_parts.append(value)
        elif kind == 'form':
            has_form = True
            if '=' not in value:
                warnings.append(f'已忽略无法解析的表单字段 {value}')
            else:
                key, form_value = value.split('=', 1)
                if form_value.startswith('@') or form_value.startswith('<'):
                    warnings.append(f'暂不支持文件上传字段 {key.strip()}')
                else:
                    form_parts[key.strip()] = form_value
        elif kind == 'url':
            url = value
        elif kind == 'user-agent':
            headers['User-Agent'] = value
        elif kind == 'referer':
            headers['Referer'] = value
        elif kind in _IGNORED_MESSAGES:
            warnings.append(_IGNORED_MESSAGES[kind])

    if not url:
        raise CurlParseError('未找到 URL，请确认粘贴的是完整 cURL 命令')

    body = None
    body_format = 'json'
    if has_form:
        body_format = 'form-data'
        if form_parts:
            body = form_parts
        elif data_parts:
            body = '&'.join(data_parts)
        if data_parts:
            warnings.append('同时存在 -d 与 -F，已按表单格式处理')
    elif data_parts:
        raw = '&'.join(data_parts)
        body = raw
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            parsed = None
        if isinstance(parsed, (dict, list)):
            body = parsed

    if method is None:
        method = 'POST' if (data_parts or has_form) else 'GET'

    return {
        'method': method,
        'url': url,
        'headers': headers,
        'body': body,
        'body_format': body_format,
        'warnings': warnings,
    }
