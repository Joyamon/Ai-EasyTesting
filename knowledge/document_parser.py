"""需求与知识文档解析（零重依赖，支持常见文本格式）。"""
import csv
import io
import json
from pathlib import Path

import yaml


def parse_document(filename: str, raw) -> str:
    """将上传的文本/结构化文档转为纯文本；不支持的格式明确报错。"""
    if isinstance(raw, bytes):
        text = raw.decode('utf-8-sig', errors='replace')
    else:
        text = str(raw or '')
    suffix = Path(filename or '').suffix.lower()

    if suffix in ('.txt', '.md', '.markdown', '.log', ''):
        return text.strip()
    if suffix == '.json':
        data = json.loads(text)
        return json.dumps(data, ensure_ascii=False, indent=2)
    if suffix in ('.yaml', '.yml'):
        data = yaml.safe_load(text)
        return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    if suffix == '.csv':
        reader = csv.reader(io.StringIO(text))
        return '\n'.join(' | '.join(row) for row in reader if any(cell.strip() for cell in row))
    raise ValueError(f'暂不支持的文档格式: {suffix or "未知"}（支持 txt/md/json/yaml/csv）')
