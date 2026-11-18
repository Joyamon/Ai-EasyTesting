"""测试运行结果导出（JSON/CSV/HTML）。"""

import csv
import io
import json
from datetime import datetime

from django.http import HttpResponse
from django.utils.html import escape

BASE_COLUMNS = ['用例ID', '用例名称', '请求方法', '请求URL', '状态', '响应时间(ms)', '状态码', '错误信息']
DETAIL_COLUMNS = ['请求头', '请求体', '响应头', '响应体', '提取参数', '验证器', '跳过原因']

CONTENT_TYPES = {
    'json': 'application/json; charset=utf-8',
    'csv': 'text/csv; charset=utf-8',
    'html': 'text/html; charset=utf-8',
}


def _stringify(value):
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        return json.dumps(value, indent=2, ensure_ascii=False)
    return str(value)


def _result_row(result, include_details):
    row = {
        '用例ID': result.test_case_id,
        '用例名称': result.test_case.name,
        '请求方法': result.test_case.request_method,
        '请求URL': result.test_case.request_url,
        '状态': result.status,
        '响应时间(ms)': result.response_time,
        '状态码': result.response_status_code,
        '错误信息': result.error_message,
    }
    if include_details:
        row.update({
            '请求头': result.request_headers,
            '请求体': result.request_body,
            '响应头': result.response_headers,
            '响应体': result.response_body,
            '提取参数': result.extracted_params,
            '验证器': result.validators,
            '跳过原因': result.skip_reason,
        })
    return row


def _build_payload(test_run, results, include_details):
    return {
        'run': {
            'id': test_run.pk,
            'name': test_run.name,
            'project': test_run.project.name,
            'status': test_run.status,
            'created_at': test_run.created_at.isoformat(),
        },
        'results': [_result_row(r, include_details) for r in results],
    }


def _render_json(payload):
    return json.dumps(payload, indent=2, ensure_ascii=False)


def _render_csv(results, include_details):
    columns = BASE_COLUMNS + (DETAIL_COLUMNS if include_details else [])
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in results:
        writer.writerow([_stringify(row.get(col)) for col in columns])
    return '\ufeff' + buffer.getvalue()


def _render_html(test_run, results, include_details):
    columns = BASE_COLUMNS + (DETAIL_COLUMNS if include_details else [])
    parts = [
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">',
        f'<title>{escape(test_run.name)} - 导出结果</title>',
        '<style>body{font-family:sans-serif;margin:24px}table{border-collapse:collapse;width:100%}'
        'th,td{border:1px solid #ccc;padding:6px 8px;text-align:left;vertical-align:top}'
        'th{background:#f5f5f5}td{white-space:pre-wrap;word-break:break-all}</style>',
        '</head><body>',
        f'<h2>{escape(test_run.name)}</h2>',
        f'<p>项目: {escape(test_run.project.name)} | 状态: {escape(test_run.status)} | '
        f'共 {len(results)} 条结果</p>',
        '<table><thead><tr>' + ''.join(f'<th>{escape(col)}</th>' for col in columns) + '</tr></thead><tbody>',
    ]
    for row in results:
        cells = ''.join(f'<td>{escape(_stringify(row.get(col)))}</td>' for col in columns)
        parts.append(f'<tr>{cells}</tr>')
    parts.append('</tbody></table></body></html>')
    return ''.join(parts)


def export_run_results(test_run, results, fmt, include_details):
    results = list(results)
    rows = [_result_row(r, include_details) for r in results]
    if fmt == 'json':
        body = _render_json(_build_payload(test_run, results, include_details))
    elif fmt == 'csv':
        body = _render_csv(rows, include_details)
    else:
        body = _render_html(test_run, rows, include_details)

    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    filename = f'testrun_{test_run.pk}_{timestamp}.{fmt}'
    response = HttpResponse(body.encode('utf-8'), content_type=CONTENT_TYPES[fmt])
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
