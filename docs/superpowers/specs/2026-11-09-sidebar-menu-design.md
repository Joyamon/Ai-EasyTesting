# 左侧菜单优化设计（方案 A · 分区扁平化）

- 日期：2026-11-09
- 状态：待用户复核
- 范围：全局左侧导航菜单（`templates/base.html` 内联菜单及其样式），不改路由、权限、主题与移动端抽屉逻辑

## 1. 背景与目标

当前侧边栏由 9 个可折叠分组与 7 条分隔线组成，存在以下问题：

- 顶层分组过多，菜单在 768–900px 高度下频繁滚动。
- 图标语义重复：总览、工具、用户&设置共用滑块图标；API/UI 测试管理共用日历图标；用例类条目共用公文包图标。
- 分组边界模糊：测试报告位于「项目管理」，测试人员与其他资产分散。
- 「测试执行」信息被拆成 API/UI 两个顶层分组，二者无法并排比较。

目标：在不改变任何页面地址与权限的前提下，把顶层分组从 9 个收敛为 6 个，去除分隔线，统一图标语义，并让 API/UI 测试入口并排呈现。

## 2. 信息架构

固定 6 个分区，顺序如下：

| 分区 | 图标 | 条目（顺序即展示顺序） |
|---|---|---|
| 总览 | `bi-grid-1x2` | 仪表盘、访客记录 |
| 测试资产 | `bi-box-seam` | 项目、环境、用例分组、套件分组、测试人员 |
| 测试执行 | `bi-play-btn` | API：用例、套件、运行；UI：用例、套件、执行 |
| 报告与调度 | `bi-calendar2-check` | 测试报告、定时任务、任务监控、队列管理 |
| AI 与工具 | `bi-stars` | AI 首页、AI 项目、MCP 管理、Mock 数据、辅助工具、数据库 |
| 系统 | `bi-gear` | 账户设置、修改密码、邮件配置、管理后台 |

条目与路由映射：

| 条目 | URL name | 匹配前缀 | 图标 |
|---|---|---|---|
| 仪表盘 | `dashboard` | `/dashboard/` | `bi-speedometer2` |
| 访客记录 | `visitor_log_list` | `/visitor-logs/` | `bi-person-lines-fill` |
| 项目 | `project_list` | `/projects/` | `bi-folder` |
| 环境 | `environment_list` | `/environments/` | `bi-hdd-network` |
| 用例分组 | `test_case_group_list` | `/test-case-groups/` | `bi-collection` |
| 套件分组 | `test_suite_group_list` | `/test-suite-groups/` | `bi-collection-play` |
| 测试人员 | `test_users_list` | `/test-users/` | `bi-people` |
| API 用例 | `test_case_list` | `/test-cases/` | `bi-braces` |
| API 套件 | `test_suite_list` | `/test-suites/` | `bi-collection` |
| API 运行 | `test_run_list` | `/test-runs/` | `bi-play-circle` |
| UI 用例 | `ui_test_case_list` | `/ui-test-cases/` | `bi-browser-chrome` |
| UI 套件 | `ui_suite_list` | `/ui-test-suites/` | `bi-window-stack` |
| UI 执行 | `ui_test_run_list` | `/ui-test-runs/` | `bi-display` |
| 测试报告 | `test_report_list` | `/reports/` | `bi-file-earmark-bar-graph` |
| 定时任务 | `scheduled_task_list` | `/scheduled-tasks/` | `bi-alarm` |
| 任务监控 | `task_monitor` | `/debug/task-monitor/` | `bi-activity` |
| 队列管理 | `queue_monitor` | `/debug/queue-monitor/` | `bi-list-task` |
| AI 首页 | `index` | `/llm/index` | `bi-robot` |
| AI 项目 | `llm_project_list` | `/llm/llm_projects/`、`/llm/projects/`、`/llm/requirements/`、`/llm/cases/` | `bi-folder2-open` |
| MCP 管理 | `mcp_server_list` | `/llm/mcp/` | `bi-plug` |
| Mock 数据 | `mock-data-list` | `/mock-data-list/` | `bi-clipboard-data` |
| 辅助工具 | `tools-list` | `/tools-list/` | `bi-tools` |
| 数据库 | `con-db` | `/con-db/` | `bi-database` |
| 账户设置 | `profile` | `/profile/` | `bi-person-gear` |
| 修改密码 | `password_change` | `/password-change/` | `bi-shield-lock` |
| 邮件配置 | `email_config_list` | `/email-config/` | `bi-envelope-at` |
| 管理后台 | `admin:index` | `/admin/` | `bi-box-arrow-up-right` |

顺带修正：现有邮件配置的激活判断写成 `/email_config`，与实际路径 `/email-config/` 不一致，新实现以配置中的前缀为准。

## 3. 交互与状态

- 展开态：分区标题为现有 `.btn-toggle` 按钮，点击折叠/展开该分区；默认只展开当前页面所属分区，与现有行为一致。
- 激活态：条目 `nav-link.active` 沿用现有样式；分区标题在展开时增加淡背景与高亮图标。
- 测试执行分区：展开后内部为两列，列标题分别为蓝色 `API` 与绿色 `UI`，各列三个条目，中间以 1px 分隔线区隔。
- 收起态（桌面 ≥768px）：行为保持现状。分区按钮收为 44×42 图标，点击/悬停通过 `static/js/sidebars.js` 弹出该分区链接的浮动菜单；`collapse` 容器在收起态隐藏，浮动菜单只克隆 `.nav-link`，不含列标题。
- 移动端（<768px）：保持现有抽屉式侧栏与遮罩，不新增交互。
- 无权限变化：登录用户可见全部业务分区；`系统 → 管理后台` 仍以新标签页打开 Django Admin。

## 4. 实现设计

### 4.1 数据与计算

新增 `test_manager/navigation.py`：

- `SIDEBAR_SECTIONS`：只读配置，声明 6 个分区；每个分区包含 `id`、`label`、`icon`、`groups`。
- `groups` 统一为元组；普通分区只有一个无标题的 group；测试执行分区有两个 group（`label` 为 API/UI，`tone` 为 api/ui）。
- 条目声明 `label`、`icon`、`url_name`、`prefixes`（用于激活判断的路径前缀元组）。
- `build_sidebar(request)`：返回可直接渲染的分区列表。对每个条目执行 `reverse(url_name)` 并按 `request.path.startswith(prefix)` 计算 `active`；分区 `active` 为任一条目激活；同时生成稳定的 `collapse_id = f"sidebar-section-{section['id']}"`。
- 匹配规则：条目激活条件为任一前缀 `request.path.startswith(prefix)` 命中；前缀集合无重叠由测试保证，命中多个条目视为配置错误。

### 4.2 渲染

新增 `test_manager/templatetags/sidebar_tags.py`：

```python
@register.inclusion_tag('test_manager/partials/sidebar_menu.html', takes_context=True)
def sidebar_menu(context):
    return {'sidebar_sections': build_sidebar(context['request'])}
```

新增 `templates/test_manager/partials/sidebar_menu.html`：

- 外层为 `<li>` 列表，沿用 `.btn-toggle` / `.collapse` / `.nav-link` 类名，保证 `sidebars.js` 与 `system-theme.css` 的收起态规则无需改动。
- 区块 id 使用 `sidebar-section-<id>`，移除现有拼写错误的 `verview`。
- 普通条目输出 `<li class="nav-item"><a class="nav-link ..."><i class="bi ..."></i> 标签</a></li>`。
- 测试执行分区输出两列：`ul.sidebar-subgroups > li.sidebar-subgroup`，列标题 `div.sidebar-subgroup-label.tone-api|tone-ui`。
- 管理后台链接渲染为 `target="_blank" rel="noopener"`。

### 4.3 接入 `base.html`

- 在模板顶部加载 `sidebar_tags`。
- 将现有第 879–1206 行的内联菜单块替换为 `{% sidebar_menu %}`；现第 1150–1205 行的 `{% if user.is_authenticated %}` 包裹层移入局部模板，只包裹「系统」分区，未登录时仍不显示该分区。
- 保留 Logo、收缩按钮、底部版本文案。
- 在现有 `<style>` 中新增：
  - `.sidebar .btn-toggle[aria-expanded="true"]` 的淡背景；
  - `.sidebar-subgroups` 两列 flex 布局、列分隔线、列标题颜色；
  - 两列内 `.nav-link` 的内边距与字号微调。
- 删除 `.sidebar-divider` 样式规则；已确认仅 `base.html` 使用该类，新菜单不再输出分隔线。

### 4.4 关键取舍

- 采用 inclusion tag 而不是继续内联：当前菜单约 340 行、9 组重复的路径判断；配置化后激活逻辑只有一份，新增页面只改配置。
- 不引入前端框架、不增加依赖；仍由服务端渲染，`reverse` 保证 URL 不硬编码。
- 不改变 `sidebars.js`：测试执行两列仅在展开态出现，收起态浮动菜单仍取 `.nav-link`。

## 5. 边界与错误处理

- 未匹配任何前缀的页面（如 404、外部跳转中间页）：所有分区折叠，不抛错。
- `reverse` 失败属于配置错误，测试会覆盖全部条目，避免运行期 500。
- 前缀重复会让两个条目同时高亮，`test_prefixes_are_unique` 阻止该情况。
- 长标签在两列布局中可能换行：列内字号降至 0.82rem，配合 `min-width: 0`；移动端抽屉内两列内容宽度各约 110px，标签按 2–3 个汉字换行，不产生横向滚动。

## 6. 测试策略

新增 `test_manager/tests/test_sidebar_menu.py`：

1. 分区顺序与标签严格等于设计表（6 个）。
2. 所有条目的 `url` 可 `reverse`，且前缀集合无重复。
3. `/test-runs/123/` → `测试执行` 分区 `active`，`API 运行` 条目 `active`。
4. `/ui-test-suites/` → `UI 套件` 条目 `active`，同分区 API 条目均不激活。
5. `/email-config/` → `系统` 分区激活（防止旧拼写回归）。
6. 管理后台条目指向 `/admin/`。
7. `/debug/task-monitor/` 与 `/debug/queue-monitor/` → `报告与调度` 分区激活（防止旧前缀回归）。
8. 页面渲染：`/dashboard/` 只让 `sidebar-section-overview` 带 `show`；`/test-runs/` 让 `sidebar-section-execution` 带 `show` 并渲染 API/UI 列标题。
9. 旧标记移除：响应中不再包含 `id="verview"` 与 `sidebar-divider`。
10. 未登录渲染不含「系统」分区，登录后包含，与改造前一致。

回归与验收：

- `manage.py check`。
- 侧边栏测试 + 仪表盘/访客回归测试。
- Playwright 真实浏览器：
  - 1280 宽：默认展开、切换分区、桌面收起为图标栏并弹出浮动菜单；
  - 375 宽：抽屉打开/关闭，两列布局不横向溢出；
  - 控制台无新增错误。

## 7. 非目标

- 不调整任何 URL、视图、权限或数据模型。
- 不重写 `sidebars.js` 的收起/浮动菜单逻辑。
- 不改主题切换、Logo、版本号与底部信息。
- 不为菜单增加搜索、收藏、最近访问等新能力。

## 8. 验收标准

1. 侧边栏顶层仅 6 个分区，顺序与第 2 节一致，无分隔线。
2. 当前页面所属分区默认展开，且仅该分区展开；对应条目高亮。
3. 测试执行分区内 API/UI 两列并排，列标题颜色与条目归属正确。
4. 桌面收起态、浮动菜单、移动端抽屉与主题切换行为与改造前一致。
5. 所有条目指向原路由，管理后台仍新标签页打开。
6. `test_sidebar_menu.py`、仪表盘与访客回归全部通过；Playwright 两种视口验证通过。
