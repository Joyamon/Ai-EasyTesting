import html as _html
import json


def _esc(value):
    return _html.escape('' if value is None else str(value))


def report_result_stats(results):
    """统计测试结果各状态数量及通过率。"""
    stats = {'passed': 0, 'failed': 0, 'error': 0, 'skipped': 0}
    for result in results:
        stats[result.status] = stats.get(result.status, 0) + 1
    total = len(results)
    stats['total'] = total
    stats['pass_rate'] = f"{stats['passed'] / total * 100:.1f}%" if total else '—'
    return stats


def build_run_report_json(test_run, results, stats):
    """构建 JSON 格式报告内容字典。"""
    env = test_run.environment
    payload = {
        'id': str(test_run.id),
        'name': test_run.name,
        'project': {'id': str(test_run.project.id), 'name': test_run.project.name},
        'environment': {
            'id': str(env.id) if env else None,
            'name': env.name if env else None,
            'base_url': env.base_url if env else None,
        },
        'status': test_run.status,
        'start_time': test_run.start_time.isoformat() if test_run.start_time else None,
        'end_time': test_run.end_time.isoformat() if test_run.end_time else None,
        'duration': test_run.duration,
        'statistics': stats,
        'results': [],
    }
    if test_run.test_suite:
        payload['test_suite'] = {
            'id': str(test_run.test_suite.id),
            'name': test_run.test_suite.name,
        }
    for result in results:
        tc = result.test_case
        item = {
            'id': str(result.id),
            'status': result.status,
            'response_status_code': result.response_status_code,
            'response_time': result.response_time,
            'test_case': {
                'id': str(tc.id),
                'name': tc.name,
                'request_method': tc.request_method,
                'request_url': tc.request_url,
            },
        }
        if result.response_headers:
            item['response_headers'] = result.response_headers
        if result.response_body:
            item['response_body'] = result.response_body
        if result.request_headers:
            item['request_headers'] = result.request_headers
        if result.request_body:
            item['request_body'] = result.request_body
        if result.error_message:
            item['error_message'] = result.error_message
        if result.skip_reason:
            item['skip_reason'] = result.skip_reason
        payload['results'].append(item)
    return payload


def _code_block(label, raw_text, block_id):
    """渲染一个带标签、行号、浅色代码风格的折叠区块（防 XSS）。"""
    highlighted = _highlight_json(raw_text)
    return f"""
<div class="code-section" id="cs-{block_id}">
  <div class="code-header">
    <span class="code-label">{_esc(label)}</span>
    <button class="code-toggle" data-target="cb-{block_id}" onclick="_toggle(this)">
      <span class="toggle-icon">▶</span> 展开
    </button>
  </div>
  <div class="code-body" id="cb-{block_id}">
    <div class="code-wrapper">
      <pre class="code-pre"><code class="code-content">{highlighted}</code></pre>
    </div>
  </div>
</div>"""


def _highlight_json(text):
    """
    纯前端简单 JSON 语法高亮（在 srcdoc sandbox 内运行）。
    对 JSON 中的字符串、键名、数字、布尔值、null 做着色，返回含 HTML 标签的安全字符串。
    """
    if not text:
        return '<span class="c-nul">无数据</span>'
    parts = []
    i = 0
    while i < len(text):
        if text[i] in ' \t\n\r':
            parts.append(text[i])
            i += 1
        elif text[i] == '"':
            j = i + 1
            while j < len(text):
                if text[j] == '\\':
                    j += 2
                elif text[j] == '"':
                    j += 1
                    break
                else:
                    j += 1
            s = text[i:j]
            k = j
            while k < len(text) and text[k] in ' \t\n\r':
                k += 1
            is_key = k < len(text) and text[k] == ':'
            cls = 'c-key' if is_key else 'c-str'
            parts.append(f'<span class="{cls}">{_esc(s)}</span>')
            i = j
        elif text[i:i + 4] == 'true':
            parts.append('<span class="c-kw">true</span>')
            i += 4
        elif text[i:i + 5] == 'false':
            parts.append('<span class="c-kw">false</span>')
            i += 5
        elif text[i:i + 4] == 'null':
            parts.append('<span class="c-nul">null</span>')
            i += 4
        elif text[i] in '[]{}:,':
            parts.append(f'<span class="c-punc">{_esc(text[i])}</span>')
            i += 1
        else:
            j = i
            while j < len(text) and text[j] not in ' \t\n\r[]{}:,':
                j += 1
            parts.append(f'<span class="c-num">{_esc(text[i:j])}</span>')
            i = j
    return ''.join(parts)


def render_result_item(result, index, uid_prefix):
    tc = result.test_case
    uid = f"{uid_prefix}-{result.id}"
    req_hdrs_raw = json.dumps(result.request_headers, indent=2, ensure_ascii=False) if result.request_headers else ''
    req_body_raw = json.dumps(result.request_body, indent=2, ensure_ascii=False) if result.request_body else ''
    resp_hdrs_raw = json.dumps(result.response_headers, indent=2, ensure_ascii=False) if result.response_headers else ''
    resp_body_raw = json.dumps(result.response_body, indent=2, ensure_ascii=False) if result.response_body else ''
    resp_time_str = f"{result.response_time:.1f} ms" if result.response_time is not None else '—'
    status_cls = _esc(result.status)

    error_sec = (
        f"<div class='code-section error-sec'>"
        f"<div class='code-header err-header'><span class='code-label'>错误信息</span></div>"
        f"<div class='code-body'><div class='code-wrapper'>"
        f"<pre class='code-pre err-pre'><code class='code-content c-err'>{_esc(result.error_message)}</code></pre>"
        f"</div></div></div>"
        if result.error_message else ''
    )
    skip_sec = (
        f"<div class='code-section skip-sec'>"
        f"<div class='code-header skip-header'><span class='code-label'>跳过原因</span></div>"
        f"<div class='code-body'><div class='code-wrapper'>"
        f"<pre class='code-pre skip-pre'><code class='code-content c-skip'>{_esc(result.skip_reason)}</code></pre>"
        f"</div></div></div>"
        if result.skip_reason else ''
    )

    return f"""
<div class="tresult sborder-{status_cls}">
  <div class="rheader">
    <span class="rindex">#{index}</span>
    <strong class="rname">{_esc(tc.name)}</strong>
    <span class="badge s-{status_cls}">{_esc(result.status)}</span>
    <span class="rmethod">{_esc(tc.request_method)} {_esc(tc.request_url)}</span>
  </div>
  <div class="rmeta">响应码 <strong>{result.response_status_code or '—'}</strong>&nbsp;&nbsp;耗时 <strong>{resp_time_str}</strong></div>
  {_code_block('请求头', req_hdrs_raw, f'{uid}-rh')}
  {_code_block('请求体', req_body_raw, f'{uid}-rb')}
  {_code_block('响应头', resp_hdrs_raw, f'{uid}-rsh')}
  {_code_block('响应体', resp_body_raw, f'{uid}-rsb')}
  {error_sec}{skip_sec}
</div>"""


def render_report_document(title, meta_rows, stat_cards, results_html):
    return f"""<div class="treport">
<h1 class="rtitle">{_esc(title)}</h1>
<div class="rmeta2"><table class="meta-tbl"><tbody>{meta_rows}</tbody></table></div>
<div class="stat-row">{stat_cards}</div>
<h2 class="rsh2">测试结果</h2>
{results_html}
<style>
  .treport{{font-family:'Segoe UI',Arial,sans-serif;max-width:1200px;margin:0 auto;padding:24px;color:#e8e8e8}}
  .rtitle{{font-size:1.35rem;font-weight:700;margin:0 0 16px;color:#fff}}
  .rmeta2{{background:#1e1e1e;border:1px solid #333;border-radius:8px;padding:14px 16px;margin-bottom:16px}}
  .meta-tbl{{width:100%;border-collapse:collapse}}
  .meta-tbl th{{text-align:left;padding:3px 14px 3px 0;color:#888;font-weight:500;white-space:nowrap;font-size:.82rem;width:80px}}
  .meta-tbl td{{padding:3px 0;font-size:.85rem}}
  .stat-row{{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:24px}}
  .scard{{flex:1;min-width:70px;text-align:center;padding:12px 6px;border-radius:8px;font-size:.8rem;color:#1e1e1e;font-weight:600}}
  .scard.total{{background:#1e4d7b}}.scard.passed{{background:#1d6a42}}.scard.failed{{background:#8b2635}}
  .scard.error{{background:#7a5e00}}.scard.skipped{{background:#3c3c3c;color:#aaa}}.scard.rate{{background:#134b60}}
  .snum{{font-size:1.7rem;font-weight:800;line-height:1.1}}
  .rsh2{{font-size:1.05rem;font-weight:600;margin:0 0 14px;color:#ccc;border-bottom:1px solid #333;padding-bottom:8px}}
  .run-title{{font-size:.95rem;font-weight:600;color:#e6edf3;margin:18px 0 10px;padding-left:8px;border-left:3px solid #2f81f7}}
  .tresult{{background:#1a1a1a;border:1px solid #2a2a2a;border-radius:10px;padding:16px;margin-bottom:14px;border-left:4px solid #555}}
  .sborder-passed{{border-left-color:#2ea043}}.sborder-failed{{border-left-color:#f85149}}.sborder-error{{border-left-color:#d29922}}
  .sborder-skipped{{border-left-color:#6e7681}}
  .rheader{{display:flex;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap}}
  .rindex{{color:#555;font-size:.75rem}}
  .rname{{font-size:.95rem;color:#e6edf3}}
  .rmethod{{margin-left:auto;font-size:.78rem;font-family:'Cascadia Code','Fira Code',monospace;color:#79c0ff;word-break:break-all;max-width:60%}}
  .rmeta{{font-size:.8rem;color:#8b949e;margin-bottom:12px}}
  .code-section{{margin-top:8px;border-radius:6px;overflow:hidden;border:1px solid #333}}
  .code-header{{display:flex;align-items:center;justify-content:space-between;padding:6px 12px;background:#252526;border-bottom:1px solid #333}}
  .code-label{{font-size:.76rem;font-weight:600;color:#ccc}}
  .code-toggle{{background:none;border:none;color:#8b949e;cursor:pointer;font-size:.76rem;padding:2px 6px;border-radius:4px}}
  .code-toggle:hover{{background:#333;color:#ccc}}
  .toggle-icon{{font-size:.65rem;margin-right:3px;transition:transform .15s;display:inline-block}}
  .code-toggle.open .toggle-icon{{transform:rotate(90deg)}}
  .code-body{{display:none;background:#0d1117}}
  .code-body.open{{display:block}}
  .code-wrapper{{overflow-x:auto}}
  .code-pre{{margin:0;padding:12px 14px;font-size:.8rem;line-height:1.6;font-family:'Cascadia Code','Fira Code','Consolas',monospace;white-space:pre}}
  .code-content{{color:#c9d1d9}}
  .c-key{{color:#79c0ff}}.c-str{{color:#a5d6ff}}.c-kw{{color:#ff7b72}}.c-nul{{color:#6e7681;font-style:italic}}
  .c-num{{color:#d2a8ff}}.c-punc{{color:#8b949e}}
  .err-sec{{border-color:#5c1e1e}}.err-header{{background:#2d1515;border-color:#5c1e1e}}.err-pre{{color:#ffa198;background:#160a0a}}
  .skip-sec{{border-color:#2d2d2d}}.skip-header{{background:#1e1e1e;border-color:#2d2d2d}}.skip-pre{{color:#aaa;background:#141414}}
  .badge{{padding:2px 9px;border-radius:12px;font-size:.75rem;font-weight:600}}
  .s-passed{{background:#1d6a42;color:#56d364}}.s-failed{{background:#8b2635;color:#ffa198}}
  .s-error{{background:#7a5e00;color:#e3b341}}.s-skipped{{background:#2d333b;color:#adbac7}}
  .s-completed{{background:#1d6a42;color:#56d364}}
</style>
<script>
  function _toggle(btn){{
    var body=document.getElementById(btn.getAttribute('data-target'));
    var isOpen=body.classList.toggle('open');
    btn.classList.toggle('open',isOpen);
    btn.innerHTML='<span class="toggle-icon">▶</span> '+(isOpen?'收起':'展开');
  }}
</script>
</div>"""


def build_run_report_html(test_run, results, stats):
    """构建 HTML 格式报告内容（对动态数据 HTML 转义，防 XSS）。"""
    env = test_run.environment
    duration_str = f"{test_run.duration:.2f} 秒" if test_run.duration is not None else '—'

    meta_rows = (
        f"<tr><th>项目</th><td>{_esc(test_run.project.name)}</td></tr>"
        f"<tr><th>环境</th><td>{_esc(env.name) if env else '—'}</td></tr>"
        f"<tr><th>状态</th><td><span class='badge s-{_esc(test_run.status)}'>{_esc(test_run.status)}</span></td></tr>"
        f"<tr><th>开始时间</th><td>{test_run.start_time or '—'}</td></tr>"
        f"<tr><th>结束时间</th><td>{test_run.end_time or '—'}</td></tr>"
        f"<tr><th>持续时间</th><td>{duration_str}</td></tr>"
    )
    if test_run.test_suite:
        meta_rows += f"<tr><th>测试套件</th><td>{_esc(test_run.test_suite.name)}</td></tr>"

    stat_cards = (
        f"<div class='scard total'><div class='snum'>{stats['total']}</div><div>总计</div></div>"
        f"<div class='scard passed'><div class='snum'>{stats['passed']}</div><div>通过</div></div>"
        f"<div class='scard failed'><div class='snum'>{stats['failed']}</div><div>失败</div></div>"
        f"<div class='scard error'><div class='snum'>{stats['error']}</div><div>错误</div></div>"
        f"<div class='scard skipped'><div class='snum'>{stats['skipped']}</div><div>跳过</div></div>"
        f"<div class='scard rate'><div class='snum'>{stats['pass_rate']}</div><div>通过率</div></div>"
    )

    result_items = [
        render_result_item(result, index, test_run.id)
        for index, result in enumerate(results, 1)
    ]
    return render_report_document(
        f"{test_run.name} — 测试运行报告", meta_rows, stat_cards, ''.join(result_items),
    )


def suite_run_stats(runs):
    total = len(runs)
    passed = sum(1 for run in runs if run.status == 'completed')
    failed = sum(1 for run in runs if run.status == 'failed')
    error = sum(
        1 for run in runs
        if run.status not in ('completed', 'failed', 'pending', 'running')
    )
    return {
        'total': total,
        'passed': passed,
        'failed': failed,
        'error': error,
        'success_rate': f"{(passed / total * 100) if total > 0 else 0:.2f}%",
    }


def _run_duration(run):
    if run.start_time and run.end_time:
        return (run.end_time - run.start_time).total_seconds()
    return None


def build_suite_report_json(suite_run, runs):
    test_suite = suite_run.test_suite
    env = suite_run.environment
    content = {
        'id': str(suite_run.id),
        'test_suite': {
            'id': str(suite_run.test_suite_id),
            'name': test_suite.name if test_suite else '未关联测试套件',
        },
        'environment': {
            'id': str(env.id) if env else None,
            'name': env.name if env else None,
            'base_url': env.base_url if env else None,
        },
        'status': suite_run.status,
        'start_time': suite_run.start_time.isoformat() if suite_run.start_time else None,
        'end_time': suite_run.end_time.isoformat() if suite_run.end_time else None,
        'duration': suite_run.duration,
        'test_runs': [],
    }
    for run in runs:
        run_data = {
            'id': str(run.id),
            'name': run.name,
            'status': run.status,
            'start_time': run.start_time.isoformat() if run.start_time else None,
            'end_time': run.end_time.isoformat() if run.end_time else None,
            'duration': _run_duration(run),
            'results': [],
        }
        for result in run.test_results.all():
            item = {
                'id': str(result.id),
                'status': result.status,
                'response_status_code': result.response_status_code,
                'response_time': result.response_time,
                'test_case': {
                    'id': str(result.test_case.id),
                    'name': result.test_case.name,
                    'request_method': result.test_case.request_method,
                    'request_url': result.test_case.request_url,
                },
            }
            if result.error_message:
                item['error_message'] = result.error_message
            if result.skip_reason:
                item['skip_reason'] = result.skip_reason
            run_data['results'].append(item)
        content['test_runs'].append(run_data)
    content['summary'] = suite_run_stats(runs)
    return content


def build_suite_report_html(suite_run, runs):
    test_suite = suite_run.test_suite
    test_suite_name = test_suite.name if test_suite else '未关联测试套件'
    env = suite_run.environment
    stats = suite_run_stats(runs)
    duration = suite_run.duration
    duration_str = f"{duration:.2f} 秒" if duration is not None else '—'

    meta_rows = (
        f"<tr><th>项目</th><td>{_esc(suite_run.project.name)}</td></tr>"
        f"<tr><th>测试套件</th><td>{_esc(test_suite_name)}</td></tr>"
        f"<tr><th>环境</th><td>{_esc(env.name) if env else '—'}</td></tr>"
        f"<tr><th>状态</th><td><span class='badge s-{_esc(suite_run.status)}'>{_esc(suite_run.status)}</span></td></tr>"
        f"<tr><th>开始时间</th><td>{suite_run.start_time or '—'}</td></tr>"
        f"<tr><th>结束时间</th><td>{suite_run.end_time or '—'}</td></tr>"
        f"<tr><th>持续时间</th><td>{duration_str}</td></tr>"
    )
    stat_cards = (
        f"<div class='scard total'><div class='snum'>{stats['total']}</div><div>总计运行</div></div>"
        f"<div class='scard passed'><div class='snum'>{stats['passed']}</div><div>通过</div></div>"
        f"<div class='scard failed'><div class='snum'>{stats['failed']}</div><div>失败</div></div>"
        f"<div class='scard error'><div class='snum'>{stats['error']}</div><div>错误</div></div>"
        f"<div class='scard rate'><div class='snum'>{stats['success_rate']}</div><div>成功率</div></div>"
    )

    result_items = []
    index = 0
    for run in runs:
        result_items.append(
            f"<div class='run-title'>{_esc(run.name)} "
            f"<span class='badge s-{_esc(run.status)}'>{_esc(run.status)}</span></div>"
        )
        results = list(run.test_results.all())
        if not results:
            result_items.append("<div class='rmeta'>该子运行没有测试结果</div>")
            continue
        for result in results:
            index += 1
            result_items.append(render_result_item(result, index, run.id))

    return render_report_document(
        f"{test_suite_name} — 测试套件运行报告", meta_rows, stat_cards, ''.join(result_items),
    )
