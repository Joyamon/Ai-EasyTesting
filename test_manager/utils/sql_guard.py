import re

FORBIDDEN_SELECT_PATTERNS = (
    (re.compile(r'\binto\s+(outfile|dumpfile)\b', re.IGNORECASE),
     '不允许使用 INTO OUTFILE / DUMPFILE'),
    (re.compile(r'\bfor\s+(update|share)\b', re.IGNORECASE),
     '不允许使用 FOR UPDATE / FOR SHARE 锁定查询'),
    (re.compile(r'\block\s+in\s+share\s+mode\b', re.IGNORECASE),
     '不允许使用 LOCK IN SHARE MODE 锁定查询'),
)

MUTATING_KEYWORDS = re.compile(
    r'\b(drop|delete|truncate|alter|create|update|insert|replace|'
    r'grant|revoke|merge|call|rename|handler|load_file)\b',
    re.IGNORECASE,
)


def strip_sql_literals_and_comments(sql_text):
    """移除字符串字面量、引号标识符和注释，只保留 SQL 结构供安全判定。

    对 MySQL 可执行注释 /*! ... */ 直接拒绝，避免注释内语句被执行。
    """
    out = []
    i = 0
    n = len(sql_text)
    while i < n:
        ch = sql_text[i]

        if ch in ("'", '"'):
            quote = ch
            out.append(' ')
            i += 1
            while i < n:
                if sql_text[i] == '\\':
                    i += 2
                    continue
                if sql_text[i] == quote:
                    if i + 1 < n and sql_text[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue

        if ch == '`':
            out.append(' ')
            i += 1
            while i < n:
                if sql_text[i] == '`':
                    if i + 1 < n and sql_text[i + 1] == '`':
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue

        if ch == '-' and i + 1 < n and sql_text[i + 1] == '-':
            i += 2
            while i < n and sql_text[i] not in '\r\n':
                i += 1
            out.append(' ')
            continue

        if ch == '#':
            i += 1
            while i < n and sql_text[i] not in '\r\n':
                i += 1
            out.append(' ')
            continue

        if ch == '/' and i + 1 < n and sql_text[i + 1] == '*':
            if i + 2 < n and sql_text[i + 2] == '!':
                raise ValueError('不允许使用可执行注释')
            i += 2
            while i + 1 < n and not (sql_text[i] == '*' and sql_text[i + 1] == '/'):
                i += 1
            i = i + 2 if i + 1 < n else n
            out.append(' ')
            continue

        out.append(ch)
        i += 1
    return ''.join(out)


def validate_readonly_sql(sql_text):
    """校验只读查询：仅放行单条 SELECT，返回错误消息；合法时返回 None。"""
    try:
        cleaned = strip_sql_literals_and_comments(sql_text or '')
    except ValueError as exc:
        return str(exc)

    cleaned = cleaned.strip().rstrip(';').strip()
    if not cleaned:
        return '只允许 SELECT 查询语句'
    if ';' in cleaned:
        return '只允许单条 SELECT 查询语句'
    if not re.match(r'^select\b', cleaned, re.IGNORECASE):
        return '只允许 SELECT 查询语句'
    for pattern, message in FORBIDDEN_SELECT_PATTERNS:
        if pattern.search(cleaned):
            return message
    if MUTATING_KEYWORDS.search(cleaned):
        return '为保证安全，默认只允许 SELECT 查询。如需执行写操作，请勾选"允许写操作"选项。'
    return None
