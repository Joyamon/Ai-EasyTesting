# 运行详情页 UI 结果页签 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在测试运行详情页（`/test-runs/<pk>/`）新增「UI 结果」页签，展示通过 `test_run` 外键关联到该运行的 `UITestResult` 统计与列表，并复用现有 `ui_test_run_detail` 详情页。

**Architecture:** 只读展示，无模型与路由变更。`test_run_detail` 视图追加 UI 结果的 aggregate 统计、带 `ui_status` 筛选的分页查询和 `active_tab` 页签状态；模板把右侧结果卡片改为「API 结果 | UI 结果」双页签，UI 页签内为独立表格（状态/步骤/耗时/详情链接），详情跳转到既有 `ui_test_run_detail`。

**Tech Stack:** Django 4.2、Python 3.12、SQLite、Bootstrap 5、Bootstrap Icons、Playwright（浏览器验收）、AQG 构建检查。

设计文档：`docs/superpowers/specs/2026-11-10-run-detail-ui-results-design.md`（已获用户确认）

---

## 全局约束（每个任务都必须遵守）

- **不要执行 `git commit`、`git push`、建分支或任何会改动真实 Git 索引的操作。** 用户会自行提交。任务中的「提交」步骤一律跳过。Task 3 仅为 AQG 检查创建临时 `GIT_INDEX_FILE`，结束后删除，不得触碰真实索引。
- 不要改动与本计划无关的未提交工作。
- 所有命令在仓库根目录 `d:/Joyamon/djangoProject/EasyTesting` 执行，Python 使用 `venv/Scripts/python.exe`。
- 模板改动使用现有 Bootstrap 5 类与 `test_run_detail.html` 既有内联样式（`status-indicator-sm`、`result-row-*`、`empty-state` 等），不新增前端框架、不改 `system-theme.css`。
- 无 UI 结果的运行页签显示空状态；统计概览卡片仍只反映 API 结果（口径不混淆）。
- 页签切换链接必须重置 `page=1` 并保留 `status`/`ui_status`/`per_page`（见设计文档）。

## 文件结构

| 文件 | 动作 | 职责 |
| --- | --- | --- |
| `test_manager/tests/test_run_detail_ui_results.py` | 新建 | 视图层与模板层测试 |
| `test_manager/views/views.py` | 修改 | `test_run_detail` 增加 UI 结果统计、筛选列表、`active_tab`；新增 `UITestResult` 导入 |
| `templates/test_manager/test_run_detail.html` | 修改 | 结果卡片标题区改双页签；新增 UI 结果表格与空状态；API 表格原样保留 |
| `.aqg/code-construction/run-detail-ui-results.md` | 新建 | AQG 证据台账 |

无新 URL、无模型变更、无迁移。

---

### Task 0: 基线验证与 AQG 台账

**Files:**
- Create: `.aqg/code-construction/run-detail-ui-results.md`

- [ ] **Step 1: 确认当前测试基线**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager -v 1
```

Expected: 全量通过，或仅 `test_captcha_recognizer` 出现既有的 `ModuleNotFoundError: No module named 'pytest'`（上一特性台账已记录的基线噪声）。记录实际测试数与失败详情。

- [ ] **Step 2: 创建 AQG 台账**

创建 `.aqg/code-construction/run-detail-ui-results.md`，内容如下（执行过程中把占位的结果替换为真实输出；台账不得包含密钥）：

````markdown
---
task_slug: run-detail-ui-results
path: full
created_at: 2026-11-10T00:00:00Z
session_agent: claude
skipped_checks: []
objections_diff_coverage_exception: null
behavior_contract_exception: null
---

# Code Construction Ledger

- task_slug: run-detail-ui-results
- path: full
- created_at: 2026-11-10T00:00:00Z
- session_agent: claude

## 6-Step Construction

| step | required | evidence | file:line | command/result |
| --- | --- | --- | --- | --- |
| 1. Pattern Mining | yes | 详情视图现状：`test_run_detail` 用 `TestResult` aggregate + `paginate_queryset`（test_manager/views/views.py:902-919）；`UITestResult.test_run` 外键（test_manager/model/ui_models.py:158）；测试基类写法（test_manager/tests/test_dashboard.py:15）；分页模板已保留全部 GET 参数（templates/pagination.html:19） | `test_manager/views/views.py:890`, `test_manager/model/ui_models.py:136`, `templates/pagination.html:19` | 逐一读取上述位置确认 |
| 2. Behavior Lock | yes | 计划：`test_manager/tests/test_run_detail_ui_results.py` RED（`response.context['ui_stats']` KeyError），GREEN 全部通过；covers: R1, R2, R3。Task 0 现状：测试文件尚未创建，RED/GREEN 证据在 Task 1/2 完成后回填 | `test_manager/tests/test_run_detail_ui_results.py`（计划文件，Task 0 未创建） | Task 0 只建台账；基线实测见下 |
| 3. Thin Slice | yes | 每个任务只交付一个行为面：台账基线 → 视图查询与页签状态 → 模板页签与表格 → 回归/浏览器/AQG | `docs/superpowers/plans/2026-11-10-run-detail-ui-results.md` | Task 0 只交付台账与基线，无实现改动 |
| 4. Construction Rules | yes | 复用 `paginate_queryset`、`Count/Q`（views.py 已有导入）、既有详情页 `ui_test_run_detail` 与既有 CSS 类；不新增依赖、不改模型、不建新 URL | `test_manager/views/common.py:4`, `test_manager/views/views.py:12` | Task 0 未新增依赖，未改模型 |
| 5. Local Verification | yes | 计划：`manage.py test test_manager.tests.test_run_detail_ui_results`；`manage.py check`；Playwright 截图。Task 0 已执行全量基线 | `test_manager/tests/test_dashboard.py` | 基线输出回填于此 |
| 6. Self Review | yes | correctness：统计口径与筛选有测试锁定；readability：视图追加块与 API 块同构；architecture：只读展示层变更，视图薄、无新抽象；security：模板自动转义、登录校验不变；performance：一次 aggregate + select_related + 分页，N+1 无新增 | `templates/test_manager/test_run_detail.html` | 复核通过（Task 0 范围） |

## Baseline Verification (Task 0)

命令：

```bash
venv/Scripts/python.exe manage.py test test_manager -v 1
```

关键输出：（Task 0 回填实测）

观察：

- `database table is locked: auth_user` 后台线程噪声为既有现象，不影响结论。
- 台账链接：Windows 无符号链接特权，`.aqg/current_ledger.md` 用硬链接（os.link）；任何「临时文件 + rename」式编辑会断开硬链接，编辑后重跑：
  `venv/Scripts/python.exe -c "import os,pathlib; p=pathlib.Path('.aqg'); d=p/'current_ledger.md'; d.unlink(missing_ok=True); os.link(p/'code-construction'/'run-detail-ui-results.md', d)"`
- AQG 检查必须显式传 `--ledger .aqg/code-construction/run-detail-ui-results.md`（避免 resolve 判 out-of-bound）。
- 结构自检（可复现命令，仓库根目录执行）：

  ```bash
  export AQG_ROOT="C:/Users/Yafex/.deeppattern/agent-quality-gates"
  export AQG_AGENT=claude
  export AQG_NO_UPDATE_CHECK=1
  venv/Scripts/python.exe "$AQG_ROOT/skills/aqg-code-construction/scripts/aqg_construction_check.py" --mode worktree --ledger .aqg/code-construction/run-detail-ui-results.md
  ```

  预期：结构解析通过；`no objection refs a changed file in diff`（exit 6）在 Task 0 无实现 diff 时属预期，Task 3 自然满足。
- path 档位：声明 `full`（31-300 行）。若 Task 3 检查报 size mismatch（exit 4），按实际 diff 行数把台账 header 的 `path` 改为匹配档位（≤300 行 `full`，>300 行 `plan`，objections 同步补齐到 5 条）后重跑。

## Behavior Contract

### R1: 运行详情页必须展示关联的 UI 用例执行结果
The system MUST 在运行详情页展示通过 test_run 外键关联到该运行的 UITestResult 统计与列表。

- Scenario S1.1: 运行含 UI 结果
  - GIVEN 一个 TestRun 且存在关联的 UITestResult
  - WHEN 用户打开该运行详情页并切换到 UI 结果页签
  - THEN 页面显示 UI 结果统计与结果行（用例名、状态、步骤、耗时、详情链接）

### R2: 页签状态必须在刷新与分页后保持
The system MUST 通过 tab 查询参数保持页签状态，且默认页签由运行内容决定。

- Scenario S2.1: UI 单用例运行默认页签
  - GIVEN 一个只有 UI 结果、没有 API 结果的运行
  - WHEN 用户打开该运行详情页且未携带 tab 参数
  - THEN UI 结果页签为默认激活页签

### R3: 无 UI 结果时必须显示空状态
The system MUST 在 UI 结果页签无数据时显示空状态文案而不是空表格。

- Scenario S3.1: 空 UI 结果
  - GIVEN 一个没有关联 UITestResult 的运行
  - WHEN 用户打开 UI 结果页签
  - THEN 页面显示「该运行没有 UI 用例执行结果」空状态

## Predicted Objections

1. `templates/test_manager/test_run_detail.html` — 页签重构可能破坏既有 API 结果筛选按钮、详情模态框与分页。缓解：Task 2 新增 `test_api_tab_renders_existing_results` 回归断言；Task 3 Playwright 在 API 页签打开详情模态框验证；全量回归兜底。
2. `test_manager/views/views.py` — `paginate_queryset` 对空结果集叠加越界 `page` 参数的行为。缓解：`paginate_queryset` 已捕获 `EmptyPage`/`PageNotAnInteger`（test_manager/views/common.py:10-15）；`test_ui_tab_empty_state` 以 `tab=ui` 覆盖空集渲染。
3. `test_manager/views/views.py` — 新增 `UITestResult` 导入可能引入循环导入。缓解：`ui_models.py` 只从 `models.py` 单向导入（test_manager/model/ui_models.py:5），无环；Task 3 `manage.py check` 验证。
4. `test_manager/tests/test_run_detail_ui_results.py` — `response.context['ui_stats']` 键名与视图不一致导致误报。缓解：Task 1 先写测试看到 KeyError（RED），再实现（GREEN），同任务内完成；Task 2 模板断言再独立 RED 一轮。
5. `templates/test_manager/test_run_detail.html` — href 中的 `&` 未转义可能引发 HTML 问题。缓解：模板显式写 `&amp;`，Django 自动转义兜底；`test_tab_links_reset_page_and_keep_params` 断言链接文本。

## Warning Acknowledgements

| condition | ack | reason |
| --- | --- | --- |
| W8: docs change（本计划/设计文档/台账） | yes | 流程产物，与上一特性（test-report-redesign 台账）一致 |
````

- [ ] **Step 3: 建立台账硬链接**

Run:

```bash
mkdir -p .aqg/code-construction
venv/Scripts/python.exe -c "import os,pathlib; p=pathlib.Path('.aqg'); d=p/'current_ledger.md'; d.unlink(missing_ok=True); os.link(p/'code-construction'/'run-detail-ui-results.md', d)"
```

Expected: 无输出，`.aqg/current_ledger.md` 与台账同一文件。

（跳过提交步骤——用户自行提交。）

---

### Task 1: 视图：UI 结果查询与页签状态（TDD）

**Files:**
- Create: `test_manager/tests/test_run_detail_ui_results.py`
- Modify: `test_manager/views/views.py:22-23`（import 区）、`test_manager/views/views.py:902-931`（`test_run_detail` 上下文）

- [ ] **Step 1: 编写失败测试（视图层）**

创建 `test_manager/tests/test_run_detail_ui_results.py`：

```python
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from test_manager.model.models import Project, TestCase as ApiTestCase, TestResult, TestRun
from test_manager.model.ui_models import UITestResult


class TestRunDetailUIResultsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='run-detail-user', password='pass12345')
        self.project = Project.objects.create(name='运行详情项目', created_by=self.user)
        self.ui_case = ApiTestCase.objects.create(
            name='UI登录用例', project=self.project, test_type='ui', created_by=self.user,
        )

    def make_run(self, name='运行'):
        return TestRun.objects.create(
            name=name, project=self.project, status='completed', created_by=self.user,
        )

    def make_api_result(self, run, status='passed'):
        api_case = ApiTestCase.objects.create(
            name='API用例', project=self.project, request_method='GET',
            request_url='https://example.com/api', created_by=self.user,
        )
        return TestResult.objects.create(test_run=run, test_case=api_case, status=status)

    def make_ui_result(self, run, status='passed'):
        return UITestResult.objects.create(
            test_run=run, test_case=self.ui_case, status=status,
            execution_source='web_single', steps_executed=3, steps_passed=3,
        )

    def test_ui_stats_and_results_in_context(self):
        run = self.make_run()
        ui_result = self.make_ui_result(run, status='failed')
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['ui_stats']['ui_total'], 1)
        self.assertEqual(response.context['ui_stats']['ui_failed'], 1)
        self.assertIn(ui_result, response.context['ui_results'])

    def test_ui_status_filter(self):
        run = self.make_run()
        self.make_ui_result(run, status='passed')
        failed = self.make_ui_result(run, status='failed')
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'ui_status': 'failed'},
        )
        self.assertEqual(response.context['ui_stats']['ui_total'], 2)
        self.assertEqual(len(response.context['ui_results']), 1)
        self.assertIn(failed, response.context['ui_results'])

    def test_default_tab_is_api_when_api_results_exist(self):
        run = self.make_run()
        self.make_api_result(run)
        self.make_ui_result(run)
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertEqual(response.context['active_tab'], 'api')

    def test_default_tab_is_ui_when_only_ui_results(self):
        run = self.make_run()
        self.make_ui_result(run)
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertEqual(response.context['active_tab'], 'ui')

    def test_default_tab_is_api_when_no_results(self):
        run = self.make_run()
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertEqual(response.context['active_tab'], 'api')

    def test_explicit_tab_param(self):
        run = self.make_run()
        self.make_api_result(run)
        self.make_ui_result(run)
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'ui'},
        )
        self.assertEqual(response.context['active_tab'], 'ui')

    def test_invalid_tab_param_falls_back_to_default(self):
        run = self.make_run()
        self.make_api_result(run)
        self.make_ui_result(run)
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'bogus'},
        )
        self.assertEqual(response.context['active_tab'], 'api')
```

- [ ] **Step 2: 运行测试确认 RED**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_run_detail_ui_results -v 2
```

Expected: 全部 ERROR，关键失败信息为 `KeyError: 'ui_stats'`（模板未改时不渲染 `active_tab`，context 断言先失败）。

- [ ] **Step 3: 实现视图层**

a) 在 `test_manager/views/views.py` 的 import 区（第 23 行 `TestSuiteRun` 之后）新增：

```python
from test_manager.model.ui_models import UITestResult
```

b) 在 `test_run_detail` 中，`test_results = paginate_queryset(request, all_test_results, per_page)`（views.py:919）之后、`context = {` 之前，插入：

```python
    # UI 用例执行结果（单用例 UI 执行时通过 test_run 外键关联到本运行）
    ui_stats = UITestResult.objects.filter(test_run=test_run).aggregate(
        ui_total=Count('id'),
        ui_passed=Count('id', filter=Q(status='passed')),
        ui_failed=Count('id', filter=Q(status='failed')),
        ui_error=Count('id', filter=Q(status='error')),
    )

    ui_status = request.GET.get('ui_status', '')
    all_ui_results = UITestResult.objects.filter(test_run=test_run).select_related('test_case')
    if ui_status:
        all_ui_results = all_ui_results.filter(status=ui_status)
    ui_results = paginate_queryset(request, all_ui_results, per_page)

    tab = request.GET.get('tab', '')
    if tab not in ('api', 'ui'):
        tab = 'ui' if (total_tests == 0 and ui_stats['ui_total'] > 0) else 'api'
```

c) 在 `context` 字典中（`'total_results': total_tests` 之后）追加四个键：

```python
        'ui_stats': ui_stats,
        'ui_results': ui_results,
        'ui_status': ui_status,
        'active_tab': tab,
```

注意：`Q` 与 `Count` 已在 views.py:12 导入，不要重复导入。

- [ ] **Step 4: 运行测试确认 GREEN**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_run_detail_ui_results -v 1
```

Expected: `Ran 7 tests`，`OK`。

（跳过提交步骤——用户自行提交。）

---

### Task 2: 模板：结果页签与 UI 结果表格（TDD）

**Files:**
- Modify: `test_manager/tests/test_run_detail_ui_results.py`（追加模板层测试）
- Modify: `templates/test_manager/test_run_detail.html:392-541`（结果卡片）

- [ ] **Step 1: 追加失败测试（模板层）**

在 `test_run_detail_ui_results.py` 的 `TestRunDetailUIResultsTests` 类中追加：

```python
    def test_ui_tab_renders_result_row(self):
        run = self.make_run()
        ui_result = self.make_ui_result(run, status='failed')
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'ui'},
        )
        self.assertContains(response, 'UI 结果 (1)')
        self.assertContains(response, 'UI登录用例')
        self.assertContains(response, '3/3')
        self.assertContains(
            response,
            reverse('ui_test_run_detail', kwargs={'run_id': ui_result.pk}),
        )

    def test_ui_tab_empty_state(self):
        run = self.make_run()
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'ui'},
        )
        self.assertContains(response, '该运行没有 UI 用例执行结果')

    def test_ui_tab_status_filter_buttons(self):
        run = self.make_run()
        self.make_ui_result(run, status='failed')
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}), {'tab': 'ui'},
        )
        self.assertContains(response, 'ui_status=failed')

    def test_tab_links_reset_page_and_keep_params(self):
        run = self.make_run()
        self.make_ui_result(run)
        response = self.client.get(
            reverse('test_run_detail', kwargs={'pk': run.pk}),
            {'tab': 'ui', 'ui_status': 'passed', 'per_page': '20'},
        )
        self.assertContains(response, '?tab=api&amp;page=1')
        self.assertContains(response, 'ui_status=passed')

    def test_api_tab_renders_existing_results(self):
        run = self.make_run()
        self.make_api_result(run, status='passed')
        response = self.client.get(reverse('test_run_detail', kwargs={'pk': run.pk}))
        self.assertContains(response, 'API 结果 (1)')
        self.assertContains(response, 'API用例')
```

- [ ] **Step 2: 运行测试确认 RED**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_run_detail_ui_results -v 2
```

Expected: 新增 5 个测试 FAIL（`AssertionError: Couldn't find 'UI 结果 (1)'` 等），原 7 个通过。

- [ ] **Step 3: 改造模板**

a) **替换卡片头部**。把 `test_run_detail.html` 中第 392-433 行（`<!-- 测试结果卡片 -->` 的 `<div class="card border-0 shadow-sm">` 起始标签到 card-header 结束 `</div>` 为止）替换为：

```django
        <!-- 测试结果卡片 -->
        <div class="card border-0 shadow-sm">
            <div class="card-header bg-transparent border-0 pb-0">
                <ul class="nav nav-tabs nav-tabs-custom border-0" id="resultTabs" role="tablist">
                    <li class="nav-item" role="presentation">
                        <a class="nav-link {% if active_tab == 'api' %}active{% endif %}"
                           href="?tab=api&amp;page=1{% if request.GET.status %}&amp;status={{ request.GET.status }}{% endif %}{% if request.GET.ui_status %}&amp;ui_status={{ request.GET.ui_status }}{% endif %}&amp;per_page={{ per_page }}">
                            <i class="bi bi-braces me-1"></i>API 结果 ({{ total_tests }})
                        </a>
                    </li>
                    <li class="nav-item" role="presentation">
                        <a class="nav-link {% if active_tab == 'ui' %}active{% endif %}"
                           href="?tab=ui&amp;page=1{% if request.GET.status %}&amp;status={{ request.GET.status }}{% endif %}{% if request.GET.ui_status %}&amp;ui_status={{ request.GET.ui_status }}{% endif %}&amp;per_page={{ per_page }}">
                            <i class="bi bi-window me-1"></i>UI 结果 ({{ ui_stats.ui_total }})
                        </a>
                    </li>
                </ul>
                <div class="d-flex justify-content-between align-items-center mt-3 mb-3">
                    <h5 class="card-title mb-0">
                        {% if active_tab == 'ui' %}
                        <i class="bi bi-window me-2"></i>UI 用例执行结果
                        {% else %}
                        <i class="bi bi-list-check me-2"></i>测试结果
                        {% endif %}
                    </h5>

                    <div class="d-flex gap-2">
                        {% if active_tab == 'ui' %}
                        <!-- UI 结果状态过滤 -->
                        <div class="btn-group btn-group-sm" role="group">
                            <a href="?tab=ui&amp;page=1&amp;per_page={{ per_page }}"
                               class="btn {% if not ui_status %}btn-primary{% else %}btn-outline-primary{% endif %}">
                                全部 ({{ ui_stats.ui_total }})
                            </a>
                            <a href="?tab=ui&amp;page=1&amp;ui_status=passed&amp;per_page={{ per_page }}"
                               class="btn {% if ui_status == 'passed' %}btn-success{% else %}btn-outline-success{% endif %}">
                                <i class="bi bi-check-circle me-1"></i>通过 ({{ ui_stats.ui_passed }})
                            </a>
                            <a href="?tab=ui&amp;page=1&amp;ui_status=failed&amp;per_page={{ per_page }}"
                               class="btn {% if ui_status == 'failed' %}btn-danger{% else %}btn-outline-danger{% endif %}">
                                <i class="bi bi-x-circle me-1"></i>失败 ({{ ui_stats.ui_failed }})
                            </a>
                            <a href="?tab=ui&amp;page=1&amp;ui_status=error&amp;per_page={{ per_page }}"
                               class="btn {% if ui_status == 'error' %}btn-warning{% else %}btn-outline-warning{% endif %}">
                                <i class="bi bi-exclamation-triangle me-1"></i>错误 ({{ ui_stats.ui_error }})
                            </a>
                        </div>
                        {% else %}
                        <!-- 过滤按钮 -->
                        <div class="btn-group btn-group-sm" role="group">
                            <a href="?tab=api&amp;page=1&amp;per_page={{ per_page }}"
                               class="btn {% if not request.GET.status %}btn-primary{% else %}btn-outline-primary{% endif %}">
                                全部 ({{ total_tests }})
                            </a>
                            <a href="?tab=api&amp;page=1&amp;status=passed&amp;per_page={{ per_page }}"
                               class="btn {% if request.GET.status == 'passed' %}btn-success{% else %}btn-outline-success{% endif %}">
                                <i class="bi bi-check-circle me-1"></i>通过 ({{ passed_tests }})
                            </a>
                            <a href="?tab=api&amp;page=1&amp;status=failed&amp;per_page={{ per_page }}"
                               class="btn {% if request.GET.status == 'failed' %}btn-danger{% else %}btn-outline-danger{% endif %}">
                                <i class="bi bi-x-circle me-1"></i>失败 ({{ failed_tests }})
                            </a>
                            <a href="?tab=api&amp;page=1&amp;status=error&amp;per_page={{ per_page }}"
                               class="btn {% if request.GET.status == 'error' %}btn-warning{% else %}btn-outline-warning{% endif %}">
                                <i class="bi bi-exclamation-triangle me-1"></i>错误 ({{ error_tests }})
                            </a>
                        </div>
                        {% endif %}

                        <!-- 每页显示数量 -->
                        <div class="dropdown">
                            <button class="btn btn-outline-secondary btn-sm dropdown-toggle" type="button"
                                    data-bs-toggle="dropdown">
                                每页 {{ per_page|default:20 }} 条
                            </button>
                            <ul class="dropdown-menu dropdown-menu-end">
                                <li><a class="dropdown-item" href="?tab={{ active_tab }}&amp;page=1&amp;per_page=10{% if request.GET.status %}&amp;status={{ request.GET.status }}{% endif %}{% if request.GET.ui_status %}&amp;ui_status={{ request.GET.ui_status }}{% endif %}">10 条/页</a></li>
                                <li><a class="dropdown-item" href="?tab={{ active_tab }}&amp;page=1&amp;per_page=20{% if request.GET.status %}&amp;status={{ request.GET.status }}{% endif %}{% if request.GET.ui_status %}&amp;ui_status={{ request.GET.ui_status }}{% endif %}">20 条/页</a></li>
                                <li><a class="dropdown-item" href="?tab={{ active_tab }}&amp;page=1&amp;per_page=50{% if request.GET.status %}&amp;status={{ request.GET.status }}{% endif %}{% if request.GET.ui_status %}&amp;ui_status={{ request.GET.ui_status }}{% endif %}">50 条/页</a></li>
                                <li><a class="dropdown-item" href="?tab={{ active_tab }}&amp;page=1&amp;per_page=100{% if request.GET.status %}&amp;status={{ request.GET.status }}{% endif %}{% if request.GET.ui_status %}&amp;ui_status={{ request.GET.ui_status }}{% endif %}">100 条/页</a></li>
                            </ul>
                        </div>
                    </div>
                </div>
            </div>
```

注意：原 API 筛选链接是 `?page=1&status=...`，此处统一加了 `tab=api&amp;` 前缀和 `per_page` 保持——API 页签内筛选不再丢失页签状态（行为改进，属本计划范围）。

b) **包裹卡片主体**。把 `<div class="card-body p-0">`（第 435 行）与其后的 API 表格包进 `{% if active_tab == 'ui' %} ... {% else %}` 分支。即在 `<div class="card-body p-0">` 之后、`{% if active_tab == 'ui' %}` 插入 UI 页签内容，原 API 表格保持不变：

在 `<div class="card-body p-0">` 行之后插入：

```django
                {% if active_tab == 'ui' %}
                <div class="table-responsive">
                    <table class="table table-hover table-borderless mb-0">
                        <thead>
                            <tr class="table-light">
                                <th class="ps-4" style="width: 35%;">测试用例</th>
                                <th style="width: 15%;">状态</th>
                                <th style="width: 15%;">步骤（通过/执行）</th>
                                <th style="width: 10%;">耗时</th>
                                <th style="width: 15%;">执行时间</th>
                                <th class="pe-4 text-end" style="width: 10%;">操作</th>
                            </tr>
                        </thead>
                        <tbody>
                            {% for ui_result in ui_results %}
                            <tr class="result-row result-row-{{ ui_result.status }} border-top">
                                <td class="ps-4">
                                    <div class="d-flex align-items-center">
                                        <div class="status-indicator-sm status-{{ ui_result.status }} me-3">
                                            {% if ui_result.status == 'passed' %}
                                            <i class="bi bi-check-circle"></i>
                                            {% elif ui_result.status == 'failed' %}
                                            <i class="bi bi-x-circle"></i>
                                            {% else %}
                                            <i class="bi bi-exclamation-triangle"></i>
                                            {% endif %}
                                        </div>
                                        <div class="flex-grow-1">
                                            <a href="{% url 'test_case_detail' pk=ui_result.test_case.pk %}"
                                               class="text-decoration-none text-dark fw-medium d-block">
                                                {{ ui_result.test_case.name }}
                                            </a>
                                            <small class="text-muted d-block">UI 用例</small>
                                        </div>
                                    </div>
                                </td>
                                <td>
                                    {% if ui_result.status == 'passed' %}
                                    <span class="badge bg-success-subtle text-success-emphasis rounded-pill px-3">通过</span>
                                    {% elif ui_result.status == 'failed' %}
                                    <span class="badge bg-danger-subtle text-danger-emphasis rounded-pill px-3">失败</span>
                                    {% else %}
                                    <span class="badge bg-warning-subtle text-warning-emphasis rounded-pill px-3">错误</span>
                                    {% endif %}
                                </td>
                                <td>
                                    <span class="text-muted">{{ ui_result.steps_passed }}/{{ ui_result.steps_executed }}</span>
                                </td>
                                <td>
                                    {% if ui_result.duration %}
                                    <span class="text-muted">{{ ui_result.duration|floatformat:2 }}s</span>
                                    {% else %}
                                    <span class="text-muted">-</span>
                                    {% endif %}
                                </td>
                                <td>
                                    <span class="text-muted">{{ ui_result.created_at|date:"Y-m-d H:i" }}</span>
                                </td>
                                <td class="pe-4 text-end">
                                    <a href="{% url 'ui_test_run_detail' run_id=ui_result.pk %}"
                                       class="btn btn-sm btn-outline-primary">
                                        <i class="bi bi-eye me-1"></i>详情
                                    </a>
                                </td>
                            </tr>
                            {% empty %}
                            <tr>
                                <td colspan="6" class="text-center py-5">
                                    <div class="empty-state">
                                        <i class="bi bi-window display-1 text-muted"></i>
                                        <h5 class="mt-3">暂无 UI 用例执行结果</h5>
                                        <p class="text-muted">该运行没有 UI 用例执行结果</p>
                                    </div>
                                </td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
                {% if ui_results.paginator.num_pages > 1 %}
                <div class="card-footer bg-transparent border-0">
                    {% include 'pagination.html' with page_obj=ui_results %}
                </div>
                {% endif %}
                {% else %}
```

然后在 API 结果分页块的结束 `{% endif %}`（原第 540 行，结束 `{% if test_results.paginator.num_pages > 1 %}`）之后、`</div>`（card-body 结束）之前插入：

```django
                {% endif %}
```

即最终结构为：

```django
<div class="card-body p-0">
    {% if active_tab == 'ui' %}
        [UI 表格块]
    {% else %}
        [原 API 表格块原样不动]
    {% endif %}
</div>
```

c) **不动**的部分：`modalsContainer`（API 结果详情模态框循环）、「运行中」自动刷新提示块、左侧两卡片、全部内联 CSS/JS。`modalsContainer` 中的模态框只在 API 页签有触发按钮，保持原位置渲染即可。

- [ ] **Step 4: 运行测试确认 GREEN**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_run_detail_ui_results -v 1
```

Expected: `Ran 12 tests`，`OK`。

（跳过提交步骤——用户自行提交。）

---

### Task 3: 回归、浏览器验收与 AQG 检查

**Files:**
- Modify: `.aqg/code-construction/run-detail-ui-results.md`（补全真实结果）
- Create: `tmp_verify_run_ui_results.py`（临时，用后删除）
- No production code changes

- [ ] **Step 1: 运行本特性全量测试**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_run_detail_ui_results -v 1
```

Expected: `OK`，12 tests 全过。

- [ ] **Step 2: 运行 test_manager 全量回归**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager -v 1
```

Expected: 相对 Task 0 基线无新增 failed/error。

- [ ] **Step 3: Django 系统检查**

Run:

```bash
venv/Scripts/python.exe manage.py check
```

Expected: `System check identified no issues`。

- [ ] **Step 4: 启动开发服务器**

模板改动已全部完成后再启动（`DEBUG=False` 时 Django 用缓存模板加载器，启动后改模板需重启）。

Run（后台）：

```bash
venv/Scripts/python.exe manage.py runserver 127.0.0.1:8020
```

Expected: `Starting development server at http://127.0.0.1:8020/`。

- [ ] **Step 5: Playwright 验收脚本**

创建临时文件 `tmp_verify_run_ui_results.py`（脚本自建验收数据、用完自删）：

```python
from pathlib import Path

import django
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'EasyTesting.settings')
django.setup()

from django.contrib.auth.models import User
from playwright.sync_api import sync_playwright

from test_manager.model.models import Project, TestCase, TestRun, TestResult
from test_manager.model.ui_models import UITestResult

BASE = 'http://127.0.0.1:8020'
OUTPUT = Path('docs/superpowers/evidence/2026-11-10-run-ui-results')
OUTPUT.mkdir(parents=True, exist_ok=True)


def assert_no_horizontal_overflow(page, label):
    overflow = page.evaluate(
        'document.documentElement.scrollWidth - document.documentElement.clientWidth'
    )
    assert overflow <= 1, f'{label}: 横向溢出 {overflow}px'


user, _ = User.objects.get_or_create(username='runui_verify')
user.set_password('runui-verify-123')
user.is_staff = True
user.save()

project, _ = Project.objects.get_or_create(
    name='UI结果验收项目', defaults={'created_by': user})
ui_case, _ = TestCase.objects.get_or_create(
    name='UI登录验收用例', project=project,
    defaults={'test_type': 'ui', 'created_by': user})
api_case, _ = TestCase.objects.get_or_create(
    name='API验收用例', project=project,
    defaults={'test_type': 'api', 'request_method': 'GET',
              'request_url': 'https://example.com/ping', 'created_by': user})

ui_run = TestRun.objects.create(
    name='UI单用例运行验收', project=project, status='completed', created_by=user)
UITestResult.objects.create(
    test_run=ui_run, test_case=ui_case, status='failed', execution_source='web_single',
    steps_executed=4, steps_passed=2, duration=12.5, error_message='断言失败')

mixed_run = TestRun.objects.create(
    name='APIUI混合运行验收', project=project, status='completed', created_by=user)
TestResult.objects.create(
    test_run=mixed_run, test_case=api_case, status='passed',
    response_time=120, response_status_code=200)
UITestResult.objects.create(
    test_run=mixed_run, test_case=ui_case, status='passed',
    execution_source='web_single', steps_executed=3, steps_passed=3, duration=5.0)

try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        console_errors = []
        page.on(
            'console',
            lambda msg: console_errors.append(msg.text)
            if msg.type == 'error' and 'favicon' not in msg.text.lower()
            else None,
        )

        page.goto(f'{BASE}/login/')
        page.fill('input[name="username"]', 'runui_verify')
        page.fill('input[name="password"]', 'runui-verify-123')
        page.click('button[type="submit"]')
        page.wait_for_url('**/dashboard/**')

        # 1. 纯 UI 运行：默认激活 UI 页签，结果行可见
        page.goto(f'{BASE}/test-runs/{ui_run.pk}/')
        page.wait_for_load_state('load')
        assert page.locator('#resultTabs .nav-link.active').inner_text().strip().startswith('UI 结果')
        assert page.locator('td >> text=UI登录验收用例').count() == 1
        assert_no_horizontal_overflow(page, '纯UI运行 1440')
        page.screenshot(path=str(OUTPUT / 'ui-run-default-ui-tab.png'), full_page=True)

        # 2. 详情链接跳转到既有 UI 结果详情页
        page.locator('td a.btn:has-text("详情")').first.click()
        page.wait_for_load_state('load')
        assert '/ui-test-runs/' in page.url
        page.screenshot(path=str(OUTPUT / 'ui-result-detail.png'), full_page=True)

        # 3. UI 状态筛选：点「通过 (0)」出现空状态
        page.goto(f'{BASE}/test-runs/{ui_run.pk}/?tab=ui')
        page.wait_for_load_state('load')
        page.locator('a:has-text("通过 (0)")').first.click()
        page.wait_for_load_state('load')
        assert 'ui_status=passed' in page.url
        assert page.locator('text=该运行没有 UI 用例执行结果').count() == 1
        page.screenshot(path=str(OUTPUT / 'ui-tab-filter-empty.png'), full_page=True)

        # 4. 混合运行：默认 API 页签且模态框可用
        page.goto(f'{BASE}/test-runs/{mixed_run.pk}/')
        page.wait_for_load_state('load')
        assert page.locator('#resultTabs .nav-link.active').inner_text().strip().startswith('API 结果')
        page.locator('button.details-btn').first.click()
        page.wait_for_timeout(300)
        assert page.locator('.modal.show').count() == 1
        page.screenshot(path=str(OUTPUT / 'mixed-default-api-tab.png'), full_page=True)
        page.locator('.modal.show .btn-close').first.click()
        page.wait_for_timeout(300)

        # 5. 混合运行：切到 UI 页签，URL 带 tab=ui
        page.locator('#resultTabs .nav-link:has-text("UI 结果")').first.click()
        page.wait_for_load_state('load')
        assert 'tab=ui' in page.url
        assert page.locator('td >> text=UI登录验收用例').count() == 1
        page.screenshot(path=str(OUTPUT / 'mixed-ui-tab.png'), full_page=True)

        # 6. 移动端 375px 无横向溢出
        page.set_viewport_size({'width': 375, 'height': 812})
        page.reload()
        page.wait_for_load_state('load')
        assert_no_horizontal_overflow(page, 'UI页签 375')
        page.screenshot(path=str(OUTPUT / 'ui-tab-375.png'), full_page=True)

        assert not console_errors, f'控制台错误: {console_errors}'
        browser.close()

    print('browser verification passed')
finally:
    TestRun.objects.filter(pk__in=[ui_run.pk, mixed_run.pk]).delete()
    Project.objects.filter(pk=project.pk).delete()
    User.objects.filter(username='runui_verify').delete()
```

Run:

```bash
venv/Scripts/python.exe tmp_verify_run_ui_results.py
```

Expected: 输出 `browser verification passed`，`docs/superpowers/evidence/2026-11-10-run-ui-results/` 下生成 6 张截图。

- [ ] **Step 6: 删除临时脚本并停掉开发服务器**

```bash
rm -f tmp_verify_run_ui_results.py
```

停掉 8020 端口的 runserver（Ctrl+C 或杀掉对应进程）。

Expected: 脚本不存在；端口释放。验收数据已由脚本 `finally` 自清。

- [ ] **Step 7: 运行 AQG 构建检查**

使用临时索引，避免影响工作区中用户未提交的改动：

```bash
export AQG_ROOT="C:/Users/Yafex/.deeppattern/agent-quality-gates"
export AQG_AGENT=claude
export AQG_NO_UPDATE_CHECK=1
export GIT_INDEX_FILE="$(pwd)/.aqg/tmp-runui-index"
rm -f "$GIT_INDEX_FILE"
git read-tree HEAD
git add test_manager/views/views.py \
  test_manager/tests/test_run_detail_ui_results.py \
  templates/test_manager/test_run_detail.html
venv/Scripts/python.exe "$AQG_ROOT/skills/aqg-code-construction/scripts/aqg_construction_check.py" --mode staged --ledger .aqg/code-construction/run-detail-ui-results.md
```

Expected: `decision: PASS`。若报 size mismatch（exit 4），按 Task 0 台账注记调整 `path` 档位并重跑。

清理临时索引：

```bash
unset GIT_INDEX_FILE
rm -f .aqg/tmp-runui-index
```

- [ ] **Step 8: 补全台账并复核**

把 `.aqg/code-construction/run-detail-ui-results.md` 中占位内容替换为真实结果：

- Baseline Verification：Task 0 实测测试数与结果。
- Step 2：Task 1 的 RED（KeyError）与 GREEN（7 tests OK）、Task 2 的 RED（assertContains 失败）与 GREEN（12 tests OK）；标注 `covers: R1, R2, R3`。
- Step 5：测试命令、`manage.py check` 输出、Playwright 截图路径。
- Step 6：自审结论与遗留风险（如有）。

编辑台账后重建硬链接再复检：

```bash
venv/Scripts/python.exe -c "import os,pathlib; p=pathlib.Path('.aqg'); d=p/'current_ledger.md'; d.unlink(missing_ok=True); os.link(p/'code-construction'/'run-detail-ui-results.md', d)"
```

重跑 Step 7 检查命令，Expected: `PASS`。

- [ ] **Step 9: 最终核对（不提交）**

Run:

```bash
git status --short
```

Expected: 只出现本计划涉及的文件变更（`test_manager/views/views.py`、`test_manager/tests/test_run_detail_ui_results.py`、`templates/test_manager/test_run_detail.html`、`docs/superpowers/` 新增文档）和用户原有未提交工作；**不要执行 `git add`（真实索引）/`git commit`/`git push`**。

---

## 计划自检

**Spec 覆盖核对**（对照 `docs/superpowers/specs/2026-11-10-run-detail-ui-results-design.md`）：

- 视图统计/筛选/分页/active_tab → Task 1（测试 1-7）
- 页签导航 + 计数 + page=1 重置 + 参数保持 → Task 2 头部替换（测试 10、12）
- API 页签原样保留 → Task 2 else 分支不动（测试 12 + Playwright 步骤 4）
- UI 页签表格（用例/状态/步骤/耗时/时间/详情链接）→ Task 2（测试 8）
- 空状态文案 → Task 2（测试 9 + Playwright 步骤 3）
- 默认页签规则（有 API → api；仅 UI → ui）→ Task 1 测试 4-6 + Playwright 步骤 1/4
- 左侧卡片与统计口径不动 → 计划明确列为「不动」+ Playwright 截图人工核对
- 无 URL/模型变更 → 文件结构表已声明
- 验收标准（测试、check、浏览器、AQG）→ Task 3

**占位符扫描**：无 TBD/TODO；所有代码步骤含完整代码；命令含预期输出。

**一致性核对**：上下文键 `ui_stats`/`ui_results`/`ui_status`/`active_tab` 在 Task 1 视图与 Task 2 模板、测试中拼写一致；URL name `test_run_detail`（EasyTesting/urls.py:69）、`ui_test_run_detail`（test_manager/urls/ui_urls.py:49）、`test_case_detail` 均与现有路由一致；`paginate_queryset` 签名（test_manager/views/common.py:4）一致；测试计数 7 → 12。
