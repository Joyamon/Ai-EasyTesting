# 左侧菜单优化（方案 A · 分区扁平化）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把左侧菜单从 9 个分组 + 7 条分隔线收敛为 6 个固定分区，API/UI 测试入口并排展示，同时保持收起态、浮动菜单、移动端抽屉与全部路由不变。

**Architecture:** 菜单数据抽到 `test_manager/navigation.py` 的只读配置，`build_sidebar(request)` 负责 `reverse` 与激活判断；`templates/test_manager/partials/sidebar_menu.html` 通过 inclusion tag 渲染，`base.html` 只保留 `<ul>` 挂载点。`sidebars.js` 与收起态 CSS 规则保持不变，只新增两列布局样式。

**Tech Stack:** Django 4.2.11 / Python 3.12.8（`venv/Scripts/python.exe`）/ Bootstrap 5 / Bootstrap Icons / Django TestCase / Playwright

**设计依据:** `docs/superpowers/specs/2026-11-09-sidebar-menu-design.md`

**仓库约定（优先级高于本计划模板）:**
- 未经用户明确授权，**不执行 `git commit`、`git push`**。每个任务末尾的“提交”步骤默认跳过，只做验证；需要提交时先征得用户同意。
- 实施前必须维护 AQG 台账 `.aqg/code-construction/sidebar-menu.md`，实施完成后运行 construction checker。
- 真实浏览器验收使用 `venv` 内已安装的 Playwright。

---

## File Structure

| 动作 | 文件 | 责任 |
|---|---|---|
| Create | `test_manager/navigation.py` | 6 分区只读配置 + `build_sidebar(request)` |
| Create | `test_manager/templatetags/sidebar_tags.py` | `{% sidebar_menu %}` inclusion tag |
| Create | `templates/test_manager/partials/sidebar_menu.html` | 分区/条目/两列渲染 |
| Create | `test_manager/tests/test_sidebar_menu.py` | 配置、激活、渲染、回归锁定 |
| Create | `.aqg/code-construction/sidebar-menu.md` | AQG 证据台账 |
| Modify | `templates/base.html` | 加载 tag、替换内联菜单、菜单样式 |
| Modify | `docs/superpowers/specs/2026-11-09-sidebar-menu-design.md` | 已同步真实前缀（本计划执行时无需再改） |

不改：`static/js/sidebars.js`、`static/css/system-theme.css`、`static/css/sidebars.css`、任何 `urls.py`、视图、模型。

---

### Task 0: 建立 AQG 台账（在任何编辑之前）

**Files:**
- Create: `.aqg/code-construction/sidebar-menu.md`

- [ ] **Step 0.1: 创建台账并写入表头**

执行时把 `created_at` 换成当前 UTC 时间（例如 `date -u +%Y-%m-%dT%H:%M:%SZ`），不得晚于第一次编辑文件的时间。

```bash
mkdir -p .aqg/code-construction
cat > .aqg/code-construction/sidebar-menu.md <<'EOF'
---
task_slug: sidebar-menu
path: plan
created_at: REPLACE_WITH_UTC_NOW
session_agent: claude
skipped_checks: []
objections_diff_coverage_exception: null
behavior_contract_exception: null
---

# AQG Code Construction Ledger — sidebar-menu

| step | required | evidence | file:line | command/result |
|---|---|---|---|---|
| 1. Pattern Mining | yes | 复用现有 `.btn-toggle` / `.collapse` / `.nav-link` 结构、`sidebars.js` 浮动菜单约定、`reverse()` 生成 URL、现有测试用 `force_login` | templates/base.html:879-1206; static/js/sidebars.js:20-31; static/js/sidebars.js:104-152; test_manager/tests/test_dashboard.py:11-60 | `grep -n "name='" EasyTesting/urls.py` 与 `test_manager/urls/ui_urls.py` 核对全部 URL name |
| 2. Behavior Lock | yes | 先写 `test_sidebar_menu.py`：分区顺序、URL 可 reverse、前缀不重叠、激活分区、旧标记移除、未登录隐藏系统分区；covers: R1, R2, R3, R4 | test_manager/tests/test_sidebar_menu.py | RED: `manage.py test test_manager.tests.test_sidebar_menu` ImportError；GREEN: 全部 PASS |
| 3. Thin Slice | yes | 只替换菜单结构与样式，不改路由、视图、模型、`sidebars.js` | test_manager/navigation.py; templates/test_manager/partials/sidebar_menu.html | 未做：菜单搜索、收藏、最近访问、权限细分 |
| 4. Construction Rules | yes | 复用现有 Bootstrap 类与本地图标；新增配置模块而不是继续内联；不新增依赖 | test_manager/navigation.py:1-20 | YAGNI：只有两列分区（测试执行）使用 `groups`，其余单 group |
| 5. Local Verification | yes | 聚焦测试 + 全量相关测试 + `manage.py check` + Playwright 双视口 | test_manager/tests/test_sidebar_menu.py | 见 Task 5 命令与结果 |
| 6. Self Review (5 axes) | yes | 正确性（前缀/激活）、可读性（配置结构）、架构（配置与渲染分离）、安全（`rel="noopener"`、无新输入）、性能（每次渲染 27 次 reverse，可接受） | navigation.py / sidebar_menu.html / base.html | 人工复核 + 浏览器截图 |

## Behavior Contract

### R1: 六个固定分区
侧边栏 MUST 按「总览、测试资产、测试执行、报告与调度、AI 与工具、系统」顺序渲染 6 个分区，且不再输出 `.sidebar-divider`。

- Scenario S1.1: 登录后打开仪表盘
  - GIVEN 已登录用户
  - WHEN GET `/dashboard/`
  - THEN 侧边栏有 6 个 `.btn-toggle`，且页面不含 `sidebar-divider`

### R2: 仅当前分区展开
侧边栏 MUST 只展开与当前路径前缀匹配的分区。

- Scenario S2.1: 访问 API 运行列表
  - GIVEN 已登录用户
  - WHEN GET `/test-runs/`
  - THEN `sidebar-section-execution` 带 `show`，`sidebar-section-overview` 不带 `show`

### R3: 测试执行两列
测试执行分区 MUST 并排渲染 API 与 UI 两组，各 3 个条目，且只有命中前缀的条目带 `active`。

- Scenario S3.1: 访问 UI 套件列表
  - GIVEN 已登录用户
  - WHEN GET `/ui-test-suites/`
  - THEN 渲染 `tone-api` 与 `tone-ui` 两个列标题，仅 `ui_suite_list` 条目带 `active`

### R4: 既有交互不变
收起态、浮动菜单、移动端抽屉 MUST 保持改造前行为；未登录 MUST NOT 看到「系统」分区。

- Scenario S4.1: 桌面收起
  - GIVEN 1280px 视口且侧边栏已收起
  - WHEN 点击测试执行分区按钮
  - THEN 出现 `.sidebar-flyout-menu` 且包含 6 个 `.nav-link`
- Scenario S4.2: 未登录渲染
  - GIVEN 匿名请求
  - WHEN 渲染侧边栏局部模板
  - THEN 不出现 `sidebar-section-system`

## Warning Acknowledgements

| condition | ack | reason |
|---|---|---|
| W8: docs/status changed | yes | 新增设计文档与实现计划，供后续执行与复核使用 |

## Predicted Objections

1. **Objection**: 375px 下两列可能横向溢出（templates/base.html:96） — **Mitigation**: `.sidebar-subgroup { min-width: 0 }` + 条目 `white-space: normal`，Task 4 用 Playwright 断言 `scrollWidth <= 376`。
2. **Objection**: 前缀写成旧的 `/task-monitor/` 会让监控页不激活（templates/base.html:1074） — **Mitigation**: 配置使用 `/debug/task-monitor/`，`test_debug_monitors_activate_schedule_section` 覆盖两个 debug 路径。
3. **Objection**: 未登录用户看到「系统」分区，泄漏后台入口（templates/base.html:1150） — **Mitigation**: 局部模板仅对 `login_only` 分区套 `user.is_authenticated`，`test_anonymous_user_sees_no_system_section` 锁定。
4. **Objection**: 浮动菜单克隆时把列标题也带出，破坏收起态（static/js/sidebars.js:104） — **Mitigation**: 列标题用 `div.sidebar-subgroup-label` 而非 `.nav-link`，Task 4 断言浮动菜单正好 6 个 `.nav-link`。
5. **Objection**: 删除内联菜单可能误伤其他模板对 `verview` 的引用（templates/base.html:891） — **Mitigation**: 已 grep 确认仅 `base.html` 引用，`test_legacy_markers_removed` 断言响应不含 `id="verview"`。
EOF
ln -sf "code-construction/sidebar-menu.md" .aqg/current_ledger.md
```

- [ ] **Step 0.2: 确认 `.gitignore` 已忽略 `.aqg/`**

Run: `grep -x '.aqg/' .gitignore`
Expected: 输出 `.aqg/`；若无输出则执行 `echo '.aqg/' >> .gitignore`。

---

### Task 1: 菜单配置与激活计算

**Files:**
- Create: `test_manager/navigation.py`
- Create: `test_manager/tests/test_sidebar_menu.py`

- [ ] **Step 1.1: 写失败测试（配置与激活）**

创建 `test_manager/tests/test_sidebar_menu.py`：

```python
from django.test import RequestFactory, TestCase
from django.urls import reverse

from test_manager.navigation import SIDEBAR_SECTIONS, build_sidebar


def sidebar_for(path):
    return build_sidebar(RequestFactory().get(path))


def section_by_id(sections, section_id):
    return next(section for section in sections if section['id'] == section_id)


def item_by_url_name(sections, url_name):
    for section in sections:
        for group in section['groups']:
            for item in group['items']:
                if item['url_name'] == url_name:
                    return item
    raise AssertionError(f'{url_name} 不在侧边栏配置中')


class SidebarConfigTests(TestCase):
    def test_section_order_and_labels(self):
        labels = [section['label'] for section in sidebar_for('/dashboard/')]
        self.assertEqual(
            labels,
            ['总览', '测试资产', '测试执行', '报告与调度', 'AI 与工具', '系统'],
        )

    def test_all_urls_reverse_and_match_declared_prefixes(self):
        for section in SIDEBAR_SECTIONS:
            for group in section['groups']:
                for item in group['items']:
                    url = reverse(item['url_name'])
                    matched = any(url.startswith(prefix) for prefix in item['prefixes'])
                    self.assertTrue(
                        matched,
                        f"{item['label']} 的前缀 {item['prefixes']} 与 {url} 不匹配",
                    )

    def test_prefixes_do_not_overlap(self):
        entries = [
            (item['label'], item['prefixes'])
            for section in SIDEBAR_SECTIONS
            for group in section['groups']
            for item in group['items']
        ]
        for index, (label, prefixes) in enumerate(entries):
            for other_label, other_prefixes in entries[index + 1:]:
                for prefix in prefixes:
                    for other_prefix in other_prefixes:
                        self.assertFalse(
                            prefix.startswith(other_prefix) or other_prefix.startswith(prefix),
                            f'{label} {prefix} 与 {other_label} {other_prefix} 前缀重叠',
                        )


class SidebarActiveTests(TestCase):
    def test_api_run_page_activates_execution_section(self):
        sections = sidebar_for('/test-runs/123/')
        self.assertTrue(section_by_id(sections, 'execution')['active'])
        self.assertTrue(item_by_url_name(sections, 'test_run_list')['active'])
        self.assertFalse(item_by_url_name(sections, 'ui_test_run_list')['active'])

    def test_ui_suite_page_only_activates_ui_suite(self):
        sections = sidebar_for('/ui-test-suites/')
        self.assertTrue(section_by_id(sections, 'execution')['active'])
        self.assertTrue(item_by_url_name(sections, 'ui_suite_list')['active'])
        for name in ('test_case_list', 'test_suite_list', 'test_run_list'):
            self.assertFalse(item_by_url_name(sections, name)['active'], name)

    def test_email_config_activates_system_section(self):
        sections = sidebar_for('/email-config/')
        self.assertTrue(section_by_id(sections, 'system')['active'])
        self.assertTrue(item_by_url_name(sections, 'email_config_list')['active'])

    def test_debug_monitors_activate_schedule_section(self):
        for path in ('/debug/task-monitor/', '/debug/queue-monitor/'):
            sections = sidebar_for(path)
            self.assertTrue(
                section_by_id(sections, 'reports_schedule')['active'],
                path,
            )

    def test_admin_entry_opens_new_tab(self):
        sections = sidebar_for('/dashboard/')
        item = item_by_url_name(sections, 'admin:index')
        self.assertEqual(item['url'], '/admin/')
        self.assertEqual(item['target'], '_blank')
```

- [ ] **Step 1.2: 运行测试确认 RED**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_sidebar_menu -v 2`
Expected: FAIL / ImportError: cannot import name 'SIDEBAR_SECTIONS' from 'test_manager.navigation'

- [ ] **Step 1.3: 实现 `test_manager/navigation.py`**

```python
from django.urls import reverse

SIDEBAR_SECTIONS = (
    {
        'id': 'overview',
        'label': '总览',
        'icon': 'bi-grid-1x2',
        'groups': (
            {
                'items': (
                    {'label': '仪表盘', 'icon': 'bi-speedometer2',
                     'url_name': 'dashboard', 'prefixes': ('/dashboard/',)},
                    {'label': '访客记录', 'icon': 'bi-person-lines-fill',
                     'url_name': 'visitor_log_list', 'prefixes': ('/visitor-logs/',)},
                ),
            },
        ),
    },
    {
        'id': 'assets',
        'label': '测试资产',
        'icon': 'bi-box-seam',
        'groups': (
            {
                'items': (
                    {'label': '项目', 'icon': 'bi-folder',
                     'url_name': 'project_list', 'prefixes': ('/projects/',)},
                    {'label': '环境', 'icon': 'bi-hdd-network',
                     'url_name': 'environment_list', 'prefixes': ('/environments/',)},
                    {'label': '用例分组', 'icon': 'bi-collection',
                     'url_name': 'test_case_group_list', 'prefixes': ('/test-case-groups/',)},
                    {'label': '套件分组', 'icon': 'bi-collection-play',
                     'url_name': 'test_suite_group_list', 'prefixes': ('/test-suite-groups/',)},
                    {'label': '测试人员', 'icon': 'bi-people',
                     'url_name': 'test_users_list', 'prefixes': ('/test-users/',)},
                ),
            },
        ),
    },
    {
        'id': 'execution',
        'label': '测试执行',
        'icon': 'bi-play-btn',
        'groups': (
            {
                'label': 'API',
                'tone': 'api',
                'items': (
                    {'label': '用例', 'icon': 'bi-braces',
                     'url_name': 'test_case_list', 'prefixes': ('/test-cases/',)},
                    {'label': '套件', 'icon': 'bi-collection',
                     'url_name': 'test_suite_list', 'prefixes': ('/test-suites/',)},
                    {'label': '运行', 'icon': 'bi-play-circle',
                     'url_name': 'test_run_list', 'prefixes': ('/test-runs/',)},
                ),
            },
            {
                'label': 'UI',
                'tone': 'ui',
                'items': (
                    {'label': '用例', 'icon': 'bi-browser-chrome',
                     'url_name': 'ui_test_case_list', 'prefixes': ('/ui-test-cases/',)},
                    {'label': '套件', 'icon': 'bi-window-stack',
                     'url_name': 'ui_suite_list', 'prefixes': ('/ui-test-suites/',)},
                    {'label': '执行', 'icon': 'bi-display',
                     'url_name': 'ui_test_run_list', 'prefixes': ('/ui-test-runs/',)},
                ),
            },
        ),
    },
    {
        'id': 'reports_schedule',
        'label': '报告与调度',
        'icon': 'bi-calendar2-check',
        'groups': (
            {
                'items': (
                    {'label': '测试报告', 'icon': 'bi-file-earmark-bar-graph',
                     'url_name': 'test_report_list', 'prefixes': ('/reports/',)},
                    {'label': '定时任务', 'icon': 'bi-alarm',
                     'url_name': 'scheduled_task_list', 'prefixes': ('/scheduled-tasks/',)},
                    {'label': '任务监控', 'icon': 'bi-activity',
                     'url_name': 'task_monitor', 'prefixes': ('/debug/task-monitor/',)},
                    {'label': '队列管理', 'icon': 'bi-list-task',
                     'url_name': 'queue_monitor', 'prefixes': ('/debug/queue-monitor/',)},
                ),
            },
        ),
    },
    {
        'id': 'ai_tools',
        'label': 'AI 与工具',
        'icon': 'bi-stars',
        'groups': (
            {
                'items': (
                    {'label': 'AI 首页', 'icon': 'bi-robot',
                     'url_name': 'index', 'prefixes': ('/llm/index',)},
                    {'label': 'AI 项目', 'icon': 'bi-folder2-open',
                     'url_name': 'llm_project_list', 'prefixes': (
                         '/llm/llm_projects/',
                         '/llm/projects/',
                         '/llm/requirements/',
                         '/llm/cases/',
                     )},
                    {'label': 'MCP 管理', 'icon': 'bi-plug',
                     'url_name': 'mcp_server_list', 'prefixes': ('/llm/mcp/',)},
                    {'label': 'Mock 数据', 'icon': 'bi-clipboard-data',
                     'url_name': 'mock-data-list', 'prefixes': ('/mock-data-list/',)},
                    {'label': '辅助工具', 'icon': 'bi-tools',
                     'url_name': 'tools-list', 'prefixes': ('/tools-list/',)},
                    {'label': '数据库', 'icon': 'bi-database',
                     'url_name': 'con-db', 'prefixes': ('/con-db/',)},
                ),
            },
        ),
    },
    {
        'id': 'system',
        'label': '系统',
        'icon': 'bi-gear',
        'login_only': True,
        'groups': (
            {
                'items': (
                    {'label': '账户设置', 'icon': 'bi-person-gear',
                     'url_name': 'profile', 'prefixes': ('/profile/',)},
                    {'label': '修改密码', 'icon': 'bi-shield-lock',
                     'url_name': 'password_change', 'prefixes': ('/password-change/',)},
                    {'label': '邮件配置', 'icon': 'bi-envelope-at',
                     'url_name': 'email_config_list', 'prefixes': ('/email-config/',)},
                    {'label': '管理后台', 'icon': 'bi-box-arrow-up-right',
                     'url_name': 'admin:index', 'prefixes': ('/admin/',),
                     'target': '_blank'},
                ),
            },
        ),
    },
)


def build_sidebar(request):
    path = request.path
    sections = []
    for section in SIDEBAR_SECTIONS:
        groups = []
        section_active = False
        for group in section['groups']:
            items = []
            for item in group['items']:
                item_active = any(path.startswith(prefix) for prefix in item['prefixes'])
                section_active = section_active or item_active
                items.append({
                    **item,
                    'url': reverse(item['url_name']),
                    'active': item_active,
                    'target': item.get('target', ''),
                })
            groups.append({
                'label': group.get('label', ''),
                'tone': group.get('tone', ''),
                'items': items,
            })
        sections.append({
            **section,
            'groups': groups,
            'active': section_active,
            'collapse_id': f"sidebar-section-{section['id']}",
            'two_column': len(groups) > 1,
        })
    return sections
```

- [ ] **Step 1.4: 运行测试确认 GREEN**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_sidebar_menu -v 2`
Expected: `Ran 8 tests`，`OK`

- [ ] **Step 1.5: 提交（需用户明确授权后执行）**

```bash
git add test_manager/navigation.py test_manager/tests/test_sidebar_menu.py .aqg/code-construction/sidebar-menu.md
git commit -m "feat(sidebar): add navigation config and active-section tests"
```

---

### Task 2: Inclusion Tag 与局部模板

**Files:**
- Create: `test_manager/templatetags/sidebar_tags.py`
- Create: `templates/test_manager/partials/sidebar_menu.html`
- Modify: `test_manager/tests/test_sidebar_menu.py`（追加渲染测试）

- [ ] **Step 2.1: 追加失败测试（未登录分区可见性 + 直接渲染局部模板）**

在 `test_manager/tests/test_sidebar_menu.py` 末尾追加：

```python
from django.contrib.auth.models import AnonymousUser, User
from django.template.loader import render_to_string


class SidebarPartialRenderTests(TestCase):
    def render_partial(self, path, user):
        request = RequestFactory().get(path)
        request.user = user
        return render_to_string(
            'test_manager/partials/sidebar_menu.html',
            {'sidebar_sections': build_sidebar(request)},
            request=request,
        )

    def test_anonymous_user_sees_no_system_section(self):
        html = self.render_partial('/dashboard/', AnonymousUser())
        self.assertNotIn('sidebar-section-system', html)

    def test_logged_in_user_sees_system_section(self):
        user = User.objects.create_user(username='sidebar-partial', password='pass12345')
        html = self.render_partial('/dashboard/', user)
        self.assertIn('sidebar-section-system', html)
```

- [ ] **Step 2.2: 运行确认 RED**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_sidebar_menu.SidebarPartialRenderTests -v 2`
Expected: FAIL — `TemplateDoesNotExist: test_manager/partials/sidebar_menu.html`

- [ ] **Step 2.3: 创建 `test_manager/templatetags/sidebar_tags.py`**

```python
from django import template

from test_manager.navigation import build_sidebar

register = template.Library()


@register.inclusion_tag('test_manager/partials/sidebar_menu.html', takes_context=True)
def sidebar_menu(context):
    return {'sidebar_sections': build_sidebar(context['request'])}
```

- [ ] **Step 2.4: 创建 `templates/test_manager/partials/sidebar_menu.html`**

```html
{% for section in sidebar_sections %}
    {% if not section.login_only or user.is_authenticated %}
    <li class="mb-1">
        <button class="btn btn-toggle d-inline-flex align-items-center rounded border-0{% if not section.active %} collapsed{% endif %}"
                data-bs-target="#{{ section.collapse_id }}"
                aria-expanded="{% if section.active %}true{% else %}false{% endif %}"
                aria-controls="{{ section.collapse_id }}">
            <i class="bi {{ section.icon }} me-lg-2"></i>{{ section.label }}
        </button>
        <div class="collapse{% if section.active %} show{% endif %}" id="{{ section.collapse_id }}">
            {% if section.two_column %}
            <ul class="sidebar-subgroups">
                {% for group in section.groups %}
                <li class="sidebar-subgroup">
                    <div class="sidebar-subgroup-label tone-{{ group.tone }}">{{ group.label }}</div>
                    <ul class="nav flex-column">
                        {% for item in group.items %}
                        <li class="nav-item">
                            <a class="nav-link{% if item.active %} active{% endif %}" href="{{ item.url }}">
                                <i class="bi {{ item.icon }}"></i> {{ item.label }}
                            </a>
                        </li>
                        {% endfor %}
                    </ul>
                </li>
                {% endfor %}
            </ul>
            {% else %}
            <ul class="nav flex-column mb-2">
                {% for group in section.groups %}
                {% for item in group.items %}
                <li class="nav-item">
                    <a class="nav-link{% if item.active %} active{% endif %}" href="{{ item.url }}"{% if item.target == '_blank' %} target="_blank" rel="noopener"{% endif %}>
                        <i class="bi {{ item.icon }}"></i> {{ item.label }}
                    </a>
                </li>
                {% endfor %}
                {% endfor %}
            </ul>
            {% endif %}
        </div>
    </li>
    {% endif %}
{% endfor %}
```

- [ ] **Step 2.5: 运行确认 GREEN**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_sidebar_menu -v 2`
Expected: `Ran 10 tests`，`OK`

- [ ] **Step 2.6: 提交（需用户明确授权后执行）**

```bash
git add test_manager/templatetags/sidebar_tags.py templates/test_manager/partials/sidebar_menu.html test_manager/tests/test_sidebar_menu.py
git commit -m "feat(sidebar): render menu from inclusion tag"
```

---

### Task 3: 接入 `base.html` 并新增两列样式

**Files:**
- Modify: `templates/base.html:2`（加载 tag）
- Modify: `templates/base.html:879-1206`（替换内联菜单）
- Modify: `templates/base.html:169-214`（展开背景 + 两列样式，删除分隔线样式）
- Modify: `test_manager/tests/test_sidebar_menu.py`（追加页面级渲染测试）

- [ ] **Step 3.1: 追加页面级失败测试**

在 `test_manager/tests/test_sidebar_menu.py` 末尾追加：

```python
class SidebarPageRenderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='sidebar-page', password='pass12345')
        self.client.force_login(self.user)

    def test_dashboard_only_overview_expanded(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        self.assertIn('class="collapse show" id="sidebar-section-overview"', html)
        self.assertIn('class="collapse" id="sidebar-section-execution"', html)

    def test_test_runs_page_expands_execution_with_two_columns(self):
        html = self.client.get('/test-runs/').content.decode()
        self.assertIn('class="collapse show" id="sidebar-section-execution"', html)
        self.assertIn('class="collapse" id="sidebar-section-overview"', html)
        self.assertIn('sidebar-subgroup-label tone-api', html)
        self.assertIn('sidebar-subgroup-label tone-ui', html)

    def test_legacy_markers_removed(self):
        for url in (reverse('dashboard'), '/test-runs/'):
            html = self.client.get(url).content.decode()
            self.assertNotIn('id="verview"', html)
            self.assertNotIn('sidebar-divider', html)

    def test_six_sections_rendered(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        self.assertEqual(html.count('btn btn-toggle'), 6)
```

- [ ] **Step 3.2: 运行确认 RED**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_sidebar_menu.SidebarPageRenderTests -v 2`
Expected: FAIL — 响应仍包含 `id="verview"` / 旧菜单结构

- [ ] **Step 3.3: 修改 `templates/base.html` 顶部加载**

把第 1 行：

```html
{% load static %}
```

改为：

```html
{% load static sidebar_tags %}
```

- [ ] **Step 3.4: 替换内联菜单（第 879–1206 行）**

把从 `<ul class="list-unstyled ps-0">` 到其闭合 `</ul>` 的整段（含 9 个分组与 7 条分隔线）替换为：

```html
                    <ul class="list-unstyled ps-0">
                        {% sidebar_menu %}
                    </ul>
```

保留其后的侧边栏底部信息 `<div class="sidebar-footer ...">` 不变。

- [ ] **Step 3.5: 修改菜单样式**

把第 169–171 行附近的展开态规则：

```css
        .sidebar .btn-toggle[aria-expanded="true"] {
            color: #fff;
        }
```

改为：

```css
        .sidebar .btn-toggle[aria-expanded="true"] {
            color: #fff;
            background-color: rgba(255, 255, 255, 0.05);
        }
```

把分隔线样式块：

```css
        /* 分隔线 */
        .sidebar .sidebar-divider {
            height: 1px;
            background: rgba(255, 255, 255, 0.06);
            margin: 8px 16px;
        }
```

替换为：

```css
        /* 测试执行两列 */
        .sidebar .sidebar-subgroups {
            list-style: none;
            display: flex;
            gap: 0;
            margin: 0 8px 0.5rem;
            padding: 0;
        }

        .sidebar .sidebar-subgroup {
            flex: 1 1 0;
            min-width: 0;
        }

        .sidebar .sidebar-subgroup + .sidebar-subgroup {
            border-left: 1px solid rgba(255, 255, 255, 0.08);
            padding-left: 0.25rem;
        }

        .sidebar .sidebar-subgroup-label {
            padding: 0.15rem 0.6rem 0.2rem;
            font-size: 0.68rem;
            font-weight: 600;
            letter-spacing: 0.08em;
            text-transform: uppercase;
        }

        .sidebar .sidebar-subgroup-label.tone-api {
            color: #93c5fd;
        }

        .sidebar .sidebar-subgroup-label.tone-ui {
            color: #86efac;
        }

        .sidebar .sidebar-subgroup .nav-link {
            margin: 2px 0;
            padding: 0.35rem 0.5rem;
            font-size: 0.8rem;
            white-space: normal;
        }
```

- [ ] **Step 3.6: 同步点击后的 `aria-expanded`（新样式依赖该属性）**

`base.html` 底部内联脚本用 `bootstrap.Collapse` 手动切换 `.collapse`，但不更新按钮的 `aria-expanded`；新样式（展开态淡背景、箭头旋转、图标高亮）依赖该属性。把该脚本中的：

```javascript
                    // 切换展开/折叠状态
                    if (collapseElement.classList.contains('show')) {
                        bsCollapse.hide();
                    } else {
                        bsCollapse.show();
                    }
```

改为：

```javascript
                    // 切换展开/折叠状态
                    const isShown = collapseElement.classList.contains('show');
                    if (isShown) {
                        bsCollapse.hide();
                    } else {
                        bsCollapse.show();
                    }
                    this.setAttribute('aria-expanded', isShown ? 'false' : 'true');
```

- [ ] **Step 3.7: 运行菜单测试确认 GREEN**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_sidebar_menu -v 2`
Expected: `Ran 14 tests`，`OK`

- [ ] **Step 3.8: 确认模板无其他引用旧标记**

Run: `grep -rn "verview\|sidebar-divider" templates/ static/`
Expected: 无输出（`base.html` 中的旧 id 与分隔线均已移除）。

- [ ] **Step 3.9: 提交（需用户明确授权后执行）**

```bash
git add templates/base.html test_manager/tests/test_sidebar_menu.py
git commit -m "feat(sidebar): switch base layout to six-section menu"
```

---

### Task 4: 回归、AQG 检查与真实浏览器验收

**Files:**
- Modify: `.aqg/code-construction/sidebar-menu.md`（补全第 2/5/6 行证据）
- Create（临时，已忽略）: `.superpowers/tmp/verify_sidebar_ui.py`

- [ ] **Step 4.1: 运行 Django 系统检查**

Run: `venv/Scripts/python.exe manage.py check`
Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 4.2: 运行菜单与相关回归测试**

Run:
```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_sidebar_menu test_manager.tests.test_dashboard test_manager.tests.test_visitor_module -v 1
```
Expected: 全部 `OK`（菜单 14 个用例 + 仪表盘/访客既有用例）。

- [ ] **Step 4.3: 启动开发服务器**

Run（后台）: `venv/Scripts/python.exe manage.py runserver --noreload 8000`
Expected: `Starting development server at http://127.0.0.1:8000/`

- [ ] **Step 4.4: 创建并运行 Playwright 验收脚本**

创建 `.superpowers/tmp/verify_sidebar_ui.py`：

```python
import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'EasyTesting.settings')
django.setup()

from django.contrib.auth.models import User
from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:8000'
errors = []

user, created = User.objects.get_or_create(username='sidebar-check')
user.set_password('sidebar-check-123')
user.save()

try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 900})
        page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' else None)

        page.goto(f'{BASE}/login/')
        page.fill('#id_username', 'sidebar-check')
        page.fill('#id_password', 'sidebar-check-123')
        page.click('button[type="submit"]')
        page.wait_for_url(f'{BASE}/dashboard/')

        assert page.locator('#sidebarMenu .btn-toggle').count() == 6
        assert page.locator('.sidebar-divider').count() == 0
        assert page.locator('#sidebar-section-overview.show').count() == 1
        assert page.locator('#sidebar-section-execution.show').count() == 0

        page.click('button[data-bs-target="#sidebar-section-execution"]')
        page.wait_for_selector('#sidebar-section-execution.show')
        assert page.locator('.sidebar-subgroup-label.tone-api').count() == 1
        assert page.locator('.sidebar-subgroup-label.tone-ui').count() == 1
        page.screenshot(path='.superpowers/tmp/sidebar-1280.png', full_page=True)

        page.goto(f'{BASE}/test-runs/')
        assert page.locator('#sidebar-section-execution.show').count() == 1
        assert page.locator('#sidebar-section-overview.show').count() == 0
        assert 'active' in (
            page.locator('#sidebar-section-execution a[href="/test-runs/"]').get_attribute('class') or ''
        )

        page.click('#sidebarCollapseToggle')
        page.wait_for_function("document.documentElement.classList.contains('sidebar-collapsed')")
        page.click('button[data-bs-target="#sidebar-section-execution"]')
        page.wait_for_selector('.sidebar-flyout-menu:not([hidden])')
        assert page.locator('.sidebar-flyout-menu .nav-link').count() == 6
        page.screenshot(path='.superpowers/tmp/sidebar-collapsed.png')

        page.click('#sidebarCollapseToggle')
        page.wait_for_function("!document.documentElement.classList.contains('sidebar-collapsed')")

        mobile = browser.new_page(viewport={'width': 375, 'height': 812})
        mobile.goto(f'{BASE}/dashboard/')
        mobile.click('button[data-bs-target="#sidebarMenu"]')
        mobile.wait_for_selector('#sidebarMenu.show')
        assert mobile.evaluate('document.documentElement.scrollWidth') <= 376
        mobile.screenshot(path='.superpowers/tmp/sidebar-375.png', full_page=True)

        browser.close()
finally:
    if created:
        user.delete()

assert not errors, errors
print('sidebar UI checks passed')
```

Run:
```bash
mkdir -p .superpowers/tmp
venv/Scripts/python.exe .superpowers/tmp/verify_sidebar_ui.py
```
Expected: `sidebar UI checks passed`，三张截图生成于 `.superpowers/tmp/`。

- [ ] **Step 4.5: 人工查看三张截图**

打开 `.superpowers/tmp/sidebar-1280.png`、`sidebar-collapsed.png`、`sidebar-375.png`，确认：
- 1280px：6 个分区、无分隔线；测试执行两列各有蓝/绿列标题。
- 收起态：图标栏 + 浮动菜单只含条目，不含列标题。
- 375px：抽屉内两列不横向溢出。

- [ ] **Step 4.6: 更新 AQG 台账证据**

把 `.aqg/code-construction/sidebar-menu.md` 第 2/5/6 行替换为实际结果，例如：

```markdown
| 2. Behavior Lock | yes | `test_sidebar_menu.py` 先 RED（ImportError/TemplateDoesNotExist）后 GREEN；covers: R1, R2, R3, R4 | test_manager/tests/test_sidebar_menu.py:22 | RED 10→14 用例逐步通过 |
| 5. Local Verification | yes | `manage.py check` + 菜单/仪表盘/访客测试 + Playwright 1280/375 | test_manager/tests/test_sidebar_menu.py | check 0 issues；测试全部 OK；浏览器断言通过 |
| 6. Self Review (5 axes) | yes | 正确性/可读性/架构/安全/性能复核 | test_manager/navigation.py; templates/test_manager/partials/sidebar_menu.html; templates/base.html | 27 条目 reverse 一次/渲染，可接受；后台链接带 noopener |
```

- [ ] **Step 4.7: 运行 AQG construction checker**

Run:
```bash
AQG_ROOT="C:/Users/Yafex/.deeppattern/agent-quality-gates" AQG_AGENT=claude AQG_NO_UPDATE_CHECK=1 \
  python "$AQG_ROOT/skills/aqg-code-construction/scripts/aqg_construction_check.py" \
  --mode worktree --ledger .aqg/code-construction/sidebar-menu.md
```
Expected: 退出码 `0`，输出 PASS。若报 objection/BC 结构问题，按提示补齐台账后重跑。

- [ ] **Step 4.8: 停止开发服务器**

停止 Step 4.3 启动的后台进程。

- [ ] **Step 4.9: 提交（需用户明确授权后执行）**

```bash
git add .aqg/code-construction/sidebar-menu.md
git commit -m "chore(aqt): record sidebar menu verification evidence"
```

---

## Self-Review

**Spec coverage:**
- 6 分区与顺序 → Task 1 配置 + `test_section_order_and_labels`。
- 条目/URL/前缀 → Task 1 全量配置 + `test_all_urls_reverse_and_match_declared_prefixes`。
- 激活规则 → Task 1 `SidebarActiveTests`（含 `/debug/*` 前缀）。
- 邮件配置旧拼写 → Task 1 `test_email_config_activates_system_section`。
- 两列渲染与列标题 → Task 2 模板 + Task 3 `test_test_runs_page_expands_execution_with_two_columns`。
- 未登录隐藏系统分区 → Task 2 `SidebarPartialRenderTests`。
- 移除 `verview` / `sidebar-divider` → Task 3 `test_legacy_markers_removed`。
- 收起态/浮动菜单/移动端不变 → Task 4 Playwright（6 个按钮、6 个浮动链接、`scrollWidth`）。
- 不提交 Git → 所有 commit 步骤标注“需授权”，默认跳过。

**Placeholder scan:** 无 TBD/TODO；所有代码、命令、断言均为可执行内容。

**Type consistency:**
- 配置字段 `id/label/icon/groups/login_only` 与 `build_sidebar` 输出 `collapse_id/two_column/active` 在模板中同名使用。
- 条目字段 `label/icon/url_name/prefixes/target` 与模板 `item.url/item.active/item.target/item.icon` 一致。
- 测试引用 `SIDEBAR_SECTIONS`、`build_sidebar`、`section_by_id`、`item_by_url_name` 均在本计划内定义。
