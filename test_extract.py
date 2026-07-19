import re, html

# 模拟 _build_report_html 的输出结构
esc = html.escape

class MockProject:
    name = "测试项目"

class MockEnv:
    name = "正式环境"

class MockRun:
    name = "Single run: 登录测试"
    status = "passed"
    project = MockProject()
    environment = MockEnv()
    start_time = "2026-07-03 10:00:00"
    end_time = "2026-07-03 10:01:00"
    duration = 60.0

test_run = MockRun()

meta_rows = (
    f'<tr><th>项目</th><td>{esc(test_run.project.name)}</td></tr>'
    f'<tr><th>环境</th><td>{esc(test_run.environment.name)}</td></tr>'
    f'<tr><th>状态</th><td><span class=\'badge s-{esc(test_run.status)}\'>{esc(test_run.status)}</span></td></tr>'
    f'<tr><th>开始时间</th><td>{test_run.start_time}</td></tr>'
    f'<tr><th>结束时间</th><td>{test_run.end_time}</td></tr>'
    f'<tr><th>持续时间</th><td>{test_run.duration:.2f} 秒</td></tr>'
)

content = f'''<div class="treport">
<h1 class="rtitle">{esc(test_run.name)} - 测试运行报告</h1>
<div class="rmeta2"><table class="meta-tbl"><tbody>{meta_rows}</tbody></table></div>
</div>'''

print("=== Content ===")
print(content[:500])
print("=== Extract tests ===")

# 测试 extract_status (来自 custom_filters.py)
m = re.search(r"<span class='badge s-\w+'>(.*?)</span>", content)
print(f'extract_status: {m.group(1) if m else "NOT FOUND"}')

# 测试 extract_environment
m = re.search(r'<th>环境</th><td>(.*?)</td>', content)
print(f'extract_environment: {m.group(1) if m else "NOT FOUND"}')

# 测试 extract_start_time
m = re.search(r'<th>开始时间</th><td>(.*?)</td>', content)
print(f'extract_start_time: {m.group(1).strip() if m else "NOT FOUND"}')

# 测试 extract_end_time
m = re.search(r'<th>结束时间</th><td>(.*?)</td>', content)
print(f'extract_end_time: {m.group(1).strip() if m else "NOT FOUND"}')

# 测试 extract_duration
m = re.search(r'<th>持续时间</th><td>(.*?)</td>', content)
if m:
    val = m.group(1).strip()
    if val and val != '\u2014':
        print(f'extract_duration: {val}')
    else:
        print(f'extract_duration: FOUND but empty/em-dash')
else:
    print('extract_duration: NOT FOUND')

# 测试 extract_test_name (没有 <strong class="rname"> 时走标题回退)
m = re.search(r'<strong class="rname">(.*?)</strong>', content)
if m:
    print(f'extract_test_name (rname): {m.group(1).strip()}')
else:
    m = re.search(r'Single run: (.+?) —', content)
    print(f'extract_test_name (title emdash): {m.group(1).strip() if m else "NOT FOUND"}')
    # 也测试连字符版本
    m = re.search(r'Single run: (.+?) -', content)
    print(f'extract_test_name (title hyphen): {m.group(1).strip() if m else "NOT FOUND"}')

print("=== With result items ===")

# 添加一个模拟的测试结果
result_item = '''
<div class="tresult sborder-passed">
  <div class="rheader">
    <span class="rindex">#1</span>
    <strong class="rname">登录测试</strong>
    <span class="badge s-passed">passed</span>
    <span class="rmethod">GET http://example.com/api/login</span>
  </div>
  <div class="rmeta">响应码 <strong>200</strong>&nbsp;&nbsp;耗时 <strong>150.0 ms</strong></div>
  <div class="code-section" id="cs-1-1-rh">
    <div class="code-header">
      <span class="code-label">请求头</span>
      <button class="code-toggle" data-target="cb-1-1-rh" onclick="_toggle(this)">
        <span class="toggle-icon">▶</span> 展开
      </button>
    </div>
    <div class="code-body" id="cb-1-1-rh">
      <div class="code-wrapper">
        <pre class="code-pre"><code class="code-content">{&quot;Content-Type&quot;: &quot;application/json&quot;}</code></pre>
      </div>
    </div>
  </div>
</div>
'''

content2 = content.replace('</div>', result_item + '</div>')

# 测试 extract_test_name (有 rname)
m = re.search(r'<strong class="rname">(.*?)</strong>', content2)
print(f'extract_test_name (with rname): {m.group(1).strip() if m else "NOT FOUND"}')

# 测试 extract_request_method  
m = re.search(r'<span class="rmethod">(\w+)\s', content2)
print(f'extract_request_method: {m.group(1) if m else "NOT FOUND"}')

# 测试 extract_request_url
m = re.search(r'<span class="rmethod">\w+\s+(.*?)</span>', content2)
print(f'extract_request_url: {m.group(1).strip() if m else "NOT FOUND"}')

# 测试 _extract_code_section
def extract_code_section(content, label):
    pattern = (
        r'<span class="code-label">' + re.escape(label) + r'</span>'
        r'.*?<code class="code-content">(.*?)</code>'
    )
    match = re.search(pattern, content, re.DOTALL)
    if match:
        return match.group(1).strip()
    return ''

headers = extract_code_section(content2, '请求头')
print(f'extract_request_headers: {"FOUND (length " + str(len(headers)) + ")" if headers else "NOT FOUND"}')

# 测试 'Single run:' 是否在 content 中
print(f'\\n"Single run:" in content: {"Single run:" in content}')
