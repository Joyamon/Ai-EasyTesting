"""JUnit XML 输出，供 CI 消费。"""
from typing import List
from xml.sax.saxutils import escape

from evidence.verdict import VERDICT_FAIL, VERDICT_UNKNOWN


def junit_xml(suite_name: str, results: List[dict]) -> str:
    total = len(results)
    failures = sum(1 for item in results if item.get('verdict') == VERDICT_FAIL)
    skipped = sum(1 for item in results if item.get('verdict') == VERDICT_UNKNOWN)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<testsuite name="{escape(suite_name)}" tests="{total}" '
        f'failures="{failures}" skipped="{skipped}">',
    ]
    for item in results:
        case_id = escape(str(item.get('id') or ''))
        title = escape(str(item.get('title') or case_id))
        verdict = item.get('verdict') or VERDICT_UNKNOWN
        duration = item.get('duration') or 0
        lines.append(f'  <testcase classname="aiqa" name="{title} [{case_id}]" time="{float(duration):.3f}">')
        if verdict == VERDICT_FAIL:
            lines.append(f'    <failure message="{escape(str(item.get("reason") or "failed"))}"/>')
        elif verdict == VERDICT_UNKNOWN:
            lines.append(f'    <skipped message="{escape(str(item.get("reason") or "unknown"))}"/>')
        lines.append('  </testcase>')
    lines.append('</testsuite>')
    return '\n'.join(lines)
