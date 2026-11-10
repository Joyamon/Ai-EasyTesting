# 测试报告优化 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将测试报告列表页与详情页重做为与仪表盘一致的设计语言，并基于关联测试运行提供单报告深度分析、列表汇总筛选排序和真实下载。

**Architecture:** 新增只读分析模块 `test_manager/utils/report_analysis.py`，用数据库聚合与查询注解计算报告指标；视图重写后由两个新模板消费；不新增模型字段、不做数据库迁移；原始 HTML/JSON/PDF 内容继续保留用于保真查看。

**Tech Stack:** Django 4.2、Python 3.12、SQLite、Bootstrap 5、Bootstrap Icons、Chart.js 3.7.1（全局已加载）、openpyxl 3.1.5。

---

## 全局约束（每个任务都必须遵守）

- **不要执行 `git commit`、`git push`、建分支或任何会改动真实 Git 索引的操作。** 用户会自行提交。任务中的「提交」步骤一律跳过。Task 8 仅为 AQG 检查创建临时 `GIT_INDEX_FILE`，结束后删除，不得触碰真实索引。
- 不要改动与本计划无关的未提交工作（左侧菜单、README、截图、仪表盘等）。
- 所有命令在仓库根目录 `d:/Joyamon/djangoProject/EasyTesting` 执行，Python 使用 `venv/Scripts/python.exe`。
- 新模板必须使用现有 `static/css/system-theme.css` 的 `--et-*` 变量与 Bootstrap 5 类，不新增前端框架。
- 图表使用 `static/js/chart.min.js`（`base.html` 已全局加载）。不要重复引入 CDN。
- 所有用户数据输出到模板时使用 Django 自动转义；图表数据用 `json_script`，禁止把数据拼进 JS 字符串。
- 详情页的 HTML 原始内容必须继续使用 `iframe srcdoc` + `sandbox="allow-scripts"`，不得改为 `|safe` 直接渲染。

## 文件结构

| 文件 | 动作 | 职责 |
| --- | --- | --- |
| `test_manager/utils/report_analysis.py` | 新建 | 结果集构造、单报告汇总、列表指标注解、列表汇总 |
| `test_manager/tests/test_report_analysis.py` | 新建 | 分析模块单元测试 |
| `test_manager/tests/test_report_views.py` | 新建 | 列表/详情/下载视图测试 |
| `test_manager/views/views.py` | 修改 | 重写 `test_report_list`、`test_report_detail`；新增 `test_report_download`；生成视图去掉 `is_public` |
| `EasyTesting/urls.py` | 修改 | 新增下载路由 |
| `templates/test_manager/test_report_list.html` | 重写 | 汇总指标 + 筛选/排序 + 表格 |
| `templates/test_manager/test_report_detail.html` | 重写 | KPI + 概览/明细/原始内容三页签 + 图表 |
| `templates/test_manager/generate_test_report.html` | 修改 | 移除「公开报告」勾选 |
| `test_manager/forms.py` | 修改 | `GenerateReportForm` 移除 `is_public` |
| `static/css/system-theme.css` | 修改 | 新增报告页共享样式 |
| `templates/test_manager/partials/report_nav_item.html` | 删除 | 无引用 |
| `templates/test_manager/partials/report_dashboard_card.html` | 删除 | 无引用 |
| `templates/test_manager/partials/project_reports_tab.html` | 删除 | 无引用且参数错误 |
| `.aqg/code-construction/test-report-redesign.md` | 新建 | AQG 证据台账 |

---

### Task 0: 基线验证与 AQG 台账

**Files:**
- Create: `.aqg/code-construction/test-report-redesign.md`

- [ ] **Step 1: 确认当前测试基线**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_dashboard test_manager.tests.test_pagination -v 1
```

Expected: `Ran N tests`，`OK`（允许 skipped，不允许 failed/error）。

- [ ] **Step 2: 创建 AQG 台账**

创建 `.aqg/code-construction/test-report-redesign.md`，内容如下（执行过程中把占位的结果替换为真实输出；台账不得包含密钥）：

> 说明：以下块与磁盘上的 `.aqg/code-construction/test-report-redesign.md` 保持一致；若两者有差异，**以磁盘台账为准**（磁盘版本含 Task 0 实测输出与维护注记）。

````markdown
---
task_slug: test-report-redesign
path: plan
created_at: 2026-11-10T00:00:00Z
session_agent: claude
skipped_checks: []
objections_diff_coverage_exception: null
behavior_contract_exception: null
---

# Code Construction Ledger

- task_slug: test-report-redesign
- path: plan
- created_at: 2026-11-10T00:00:00Z
- session_agent: claude

## 6-Step Construction

| step | required | evidence | file:line | command/result |
| --- | --- | --- | --- | --- |
| 1. Pattern Mining | yes | 现有列表筛选与分页（project/q 过滤 + `Paginator(reports, 10)`）；现有详情上下文（按 `report_format` 组装 `report_content` / `pdf_url`）；内容渲染分支；测试基类写法 | `test_manager/views/views.py:1228`, `test_manager/views/views.py:1263`, `templates/test_manager/test_report_detail.html:264`, `test_manager/tests/test_dashboard.py:15` | 逐一读取上述位置确认；注：模板实际位于 `templates/test_manager/` 而非 `test_manager/templates/`，台账已按真实路径记录 |
| 2. Behavior Lock | yes | 计划：`test_manager/tests/test_report_analysis.py` RED `ModuleNotFoundError: test_manager.utils.report_analysis`，GREEN 全部通过；covers: R1, R2, R3, R4。Task 0 现状：该测试文件尚未创建，RED/GREEN 证据在 Task 1 完成后回填 | `test_manager/tests/test_report_analysis.py`（计划文件，Task 0 未创建） | 基线（Task 0 实测）：`manage.py test test_manager.tests.test_dashboard test_manager.tests.test_pagination -v 1` → Ran 26 tests, OK |
| 3. Thin Slice | yes | 每个任务只交付一个行为面：分析模块 → 列表视图 → 列表模板 → 详情视图 → 详情模板 → 下载 → 表单清理 | `docs/superpowers/plans/2026-11-10-test-report-redesign.md` | Task 0 只交付台账与基线，无实现改动 |
| 4. Construction Rules | yes | 复用 `Paginator`、`Count/Subquery/Case`、openpyxl、全局 Chart.js；不新增依赖、不改模型字段 | `test_manager/views/views.py:1245` | Task 0 未新增依赖，未改模型 |
| 5. Local Verification | yes | 计划：`manage.py test test_manager.tests.test_report_analysis test_manager.tests.test_report_views`；`manage.py check`；Playwright 1280/375 截图。Task 0 已执行基线回归 | `test_manager/tests/test_dashboard.py`, `test_manager/tests/test_pagination.py` | `venv/Scripts/python.exe manage.py test test_manager.tests.test_dashboard test_manager.tests.test_pagination -v 1` → Ran 26 tests in 13.536s, OK（0 failed / 0 error）；`System check identified no issues (248 silenced)` |
| 6. Self Review | yes | correctness：口径测试覆盖；readability：分析逻辑集中在单模块；architecture：视图薄、模块纯函数；security：模板转义 + iframe sandbox + 登录校验；performance：聚合 + LIMIT + 分页 | `templates/test_manager/test_report_detail.html:537` | 复核通过（Task 0 范围） |

## Baseline Verification (Task 0)

命令：

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_dashboard test_manager.tests.test_pagination -v 1
```

关键输出：

```
Found 26 test(s).
Creating test database for alias 'default'...
System check identified no issues (248 silenced).
...
Ran 26 tests in 13.536s

OK
Destroying test database for alias 'default'...
```

观察（不影响结论，记录以备后续任务留意）：

- 运行期间约 8-9 次出现 `[ERROR] 后台线程记录访问信息失败: database table is locked: auth_user`，来自访问记录后台线程在测试数据库下的锁竞争；次数与耗时随运行波动（本机单次观测约 12-14s），26 个测试仍全部通过，属既有噪声，Task 0 未处理。
- 台账链接：本机 Windows 未授予创建文件符号链接的特权（`ln -sf` 退化为复制，`os.symlink` 报 `WinError 1314`），改用硬链接，`.aqg/current_ledger.md` 与台账共享同一文件（nlink=2）。注意：工具以「临时文件 + rename」方式重写台账时会断开该硬链接，改动台账后需重跑 `venv/Scripts/python.exe -c "import os,pathlib; p=pathlib.Path('.aqg'); d=p/'current_ledger.md'; d.unlink(missing_ok=True); os.link(p/'code-construction'/'test-report-redesign.md', d)"` 重新链接。
- 检查器路径：AQG 检查器按默认 `.aqg/current_ledger.md` 读取时，`Path.resolve()` 会把硬链接解析为其自身路径，从而判 out-of-bound；检查时显式传 `--ledger .aqg/code-construction/test-report-redesign.md`。
- 结构自检（可复现命令，仓库根目录执行）：

  ```bash
  export AQG_ROOT="C:/Users/Yafex/.deeppattern/agent-quality-gates"
  export AQG_AGENT=claude
  export AQG_NO_UPDATE_CHECK=1
  venv/Scripts/python.exe "$AQG_ROOT/skills/aqg-code-construction/scripts/aqg_construction_check.py" --mode worktree --ledger .aqg/code-construction/test-report-redesign.md
  ```

  结果：表头、6 步表、5 条 objection 解析通过；唯一 blocker 为 `no objection refs a changed file in diff`（exit 6）——Task 0 尚无实现 diff（`.aqg/` 已被 gitignore），后续任务产生 views/模板 diff 后自然满足。Behavior Contract 告警只在 PASS 路径输出，本次未打印；BC0–BC4 的最终取证在 Task 8 的 staged PASS 运行中完成。
- 维护注记：数值型输出（耗时、锁错误次数）均为本机单次观测，随运行波动。任何台账编辑后若硬链接断开，重跑上面的 os.link 命令；AQG 检查必须显式传 `--ledger`。

## Behavior Contract

### R1: 列表汇总与筛选
The report list MUST reflect the active filters in its summary metrics, rows, and sorting.

- Scenario S1.1: filtered summary
  - GIVEN reports across projects and formats
  - WHEN the user filters by project and date range
  - THEN the four summary metrics and table rows only include matching reports

- Scenario S1.2: sorted rows
  - GIVEN reports with different pass rates, including one without results
  - WHEN the user sorts by pass rate ascending or descending
  - THEN rows follow the selected order and the no-data report is last

### R2: 单报告分析
The report detail MUST compute its analysis from the report's linked test run results.

- Scenario S2.1: status counts
  - GIVEN a report linked to a run with passed, failed, error, and skipped results
  - WHEN the detail page is opened
  - THEN the KPI values and the chart JSON data source equal the linked results

### R3: 孤儿报告降级
A report whose linked run was deleted MUST render without a server error.

- Scenario S3.1: orphan detail
  - GIVEN a report with no test_run and no test_suite_run
  - WHEN the detail page is opened
  - THEN the page returns 200 and the analysis area shows an empty state

### R4: 真实下载
The download endpoints MUST return a real file for the requested format or 404.

- Scenario S4.1: xlsx export
  - GIVEN a report linked to a run with results
  - WHEN the user requests the xlsx download
  - THEN the response is an attachment with the xlsx content type

- Scenario S4.2: raw downloads
  - GIVEN html and json reports
  - WHEN the user requests the matching download
  - THEN the response is an attachment with the original content

> 清理项（不在 R1–R4 分析契约内）：Task 7 移除 `GenerateReportForm.is_public` 与生成页「公开报告」勾选，由 `GenerateReportFormTests` 验证。

## Predicted Objections

1. **Objection**: `test_manager/views/views.py:1245` 分页作用在带注解的查询集上，注解可能影响 SQL 性能或分页稳定性。
   **Mitigation**: 列表测试覆盖通过率排序与第 2 页数据；查询只取 10 条（`Paginator(reports, 10)`）。

2. **Objection**: `test_manager/model/models.py:324` / `:326` `test_run` 与 `test_suite_run` 均使用 `SET_NULL`，运行删除后报告仍存在。
   **Mitigation**: `report_results_queryset` 对两种关联都返回 `none()`，并新增 `test_detail_orphan_report_degrades` 断言 200 与空状态。

3. **Objection**: `templates/test_manager/test_report_detail.html:539` 原始 HTML 通过 iframe 渲染，存在脚本执行风险。
   **Mitigation**: 保留 Django 自动转义 `srcdoc="{{ report_content }}"` + `sandbox="allow-scripts"`，不改为 `|safe`；改模板时用 grep 校验 `srcdoc="{{ report_content }}"` 与 `sandbox="allow-scripts"` 仍在。

4. **Objection**: `test_manager/views/views.py:1303` PDF 生成依赖 Playwright，下载端点不能阻塞。
   **Mitigation**: PDF 下载只读取已存在的 `pdf_file`，缺失返回 404，不现场生成；对应测试断言 404 分支。

5. **Objection**: `EasyTesting/urls.py:139` 新增下载路由可能与 `reports/<pk>/` 冲突。
   **Mitigation**: 下载路由包含额外路径段，测试使用 `reverse` 覆盖；`manage.py check` 与 URL 解析测试同时校验。

## Warning Acknowledgements

| condition | ack | reason |
| --- | --- | --- |
| W7: large diff | yes | 报告列表与详情模板重写属于已批准的信息架构调整，diff 主要来自删除旧内嵌 CSS/JS |
| W8: docs change | yes | 仅计划/设计/台账文档更新，不参与 staged 实现 diff；若纳入 staged，确认为设计文档同步 |
````

- [ ] **Step 3: 确认台账路径**

Run:

```bash
ln -sf code-construction/test-report-redesign.md .aqg/current_ledger.md \
  || venv/Scripts/python.exe -c "import os,pathlib; p=pathlib.Path('.aqg'); d=p/'current_ledger.md'; d.unlink(missing_ok=True); os.link(p/'code-construction'/'test-report-redesign.md', d)"
ls .aqg/code-construction/test-report-redesign.md
```

Expected: 文件存在，`.aqg/current_ledger.md` 指向该文件（Windows 下无符号链接权限时退化为硬链接，`ls -l` 可见 nlink=2）。

---

### Task 1: 分析模块（TDD）

**Files:**
- Create: `test_manager/utils/report_analysis.py`
- Test: `test_manager/tests/test_report_analysis.py`

- [ ] **Step 1: 写失败测试**

创建 `test_manager/tests/test_report_analysis.py`：

```python
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from test_manager.model.models import (
    Environment,
    Project,
    TestCase as ApiTestCase,
    TestReport,
    TestResult,
    TestRun,
    TestSuite,
    TestSuiteRun,
)
from test_manager.utils.report_analysis import (
    annotate_report_metrics,
    report_list_summary,
    report_results_queryset,
    report_summary,
)


class ReportAnalysisTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='report-user', password='pass12345')
        self.project = Project.objects.create(name='报告项目', created_by=self.user)
        self.environment = Environment.objects.create(
            name='测试环境', project=self.project, base_url='https://example.com',
        )
        self.test_case = ApiTestCase.objects.create(
            name='登录接口', project=self.project, request_method='POST',
            request_url='https://example.com/login', created_by=self.user,
        )

    def make_run(self, name='运行A'):
        return TestRun.objects.create(
            name=name, project=self.project, environment=self.environment,
            status='completed', created_by=self.user,
        )

    def make_result(self, run, status='passed', status_code=200, response_time=10.0, error=''):
        return TestResult.objects.create(
            test_run=run, test_case=self.test_case, status=status,
            response_status_code=status_code, response_time=response_time,
            error_message=error,
        )

    def make_report(self, run=None, name='报告A', report_format='html'):
        return TestReport.objects.create(
            name=name, project=self.project, report_type='test_run',
            report_format=report_format, content='<html></html>',
            test_run=run, created_by=self.user,
        )


class ReportSummaryTests(ReportAnalysisTestBase):
    def test_counts_and_pass_rate_include_skipped_in_total(self):
        run = self.make_run()
        for status in ['passed', 'passed', 'failed', 'error', 'skipped']:
            self.make_result(run, status=status)
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))

        self.assertTrue(summary['analysis_available'])
        self.assertEqual(summary['total'], 5)
        self.assertEqual(summary['passed'], 2)
        self.assertEqual(summary['failed'], 1)
        self.assertEqual(summary['error'], 1)
        self.assertEqual(summary['skipped'], 1)
        self.assertAlmostEqual(summary['pass_rate'], 0.4)
        self.assertEqual(summary['pass_rate_display'], '40.0%')

    def test_empty_results_return_none_pass_rate(self):
        run = self.make_run()
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))

        self.assertEqual(summary['total'], 0)
        self.assertIsNone(summary['pass_rate'])
        self.assertEqual(summary['pass_rate_display'], '—')

    def test_status_codes_keep_top_eight_then_no_response(self):
        run = self.make_run()
        for code in [200, 200, 201, 202, 203, 204, 301, 400, 404, 500]:
            self.make_result(run, status_code=code)
        self.make_result(run, status_code=None)
        self.make_result(run, status_code=None)
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))
        labels = [item['label'] for item in summary['status_codes']]

        self.assertEqual(len(labels), 9)
        self.assertEqual(labels[0], '200')
        self.assertNotIn('500', labels)
        self.assertEqual(labels[-1], '无响应')
        self.assertEqual(summary['status_codes'][-1]['count'], 2)

    def test_slowest_excludes_null_and_orders_desc(self):
        run = self.make_run()
        self.make_result(run, response_time=5.0)
        self.make_result(run, response_time=100.0)
        self.make_result(run, response_time=50.0)
        self.make_result(run, response_time=None)
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))
        times = [result.response_time for result in summary['slowest']]

        self.assertEqual(times, [100.0, 50.0, 5.0])

    def test_failures_include_failed_and_error_only_limited_to_ten(self):
        run = self.make_run()
        for index in range(12):
            self.make_result(run, status='failed', response_time=float(index + 1))
        self.make_result(run, status='error', response_time=99.0)
        self.make_result(run, status='passed', response_time=200.0)
        report = self.make_report(run)

        summary = report_summary(report, report_results_queryset(report))

        self.assertEqual(len(summary['failures']), 10)
        self.assertEqual(summary['failures'][0].response_time, 99.0)
        self.assertTrue(all(item.status in ('failed', 'error') for item in summary['failures']))

    def test_suite_report_aggregates_child_runs(self):
        suite = TestSuite.objects.create(name='回归套件', project=self.project, created_by=self.user)
        suite_run = TestSuiteRun.objects.create(
            name='套件运行', project=self.project, test_suite=suite,
            environment=self.environment, status='completed', created_by=self.user,
        )
        run_one = TestRun.objects.create(
            name='子运行1', project=self.project, environment=self.environment,
            test_suite_run=suite_run, status='completed', created_by=self.user,
        )
        run_two = TestRun.objects.create(
            name='子运行2', project=self.project, environment=self.environment,
            test_suite_run=suite_run, status='completed', created_by=self.user,
        )
        self.make_result(run_one, status='passed')
        self.make_result(run_two, status='failed')
        self.make_result(run_two, status='error')
        report = TestReport.objects.create(
            name='套件报告', project=self.project, report_type='test_suite_run',
            report_format='html', content='<html></html>',
            test_suite_run=suite_run, created_by=self.user,
        )

        summary = report_summary(report, report_results_queryset(report))

        self.assertEqual(summary['total'], 3)
        self.assertEqual(summary['passed'], 1)
        self.assertEqual(summary['failed'], 1)
        self.assertEqual(summary['error'], 1)

    def test_orphan_report_degrades(self):
        report = self.make_report(run=None)

        results = report_results_queryset(report)
        summary = report_summary(report, results)

        self.assertFalse(summary['analysis_available'])
        self.assertEqual(results.count(), 0)
        self.assertEqual(summary['total'], 0)
        self.assertEqual(summary['failures'], [])
        self.assertEqual(summary['slowest'], [])


class ReportListMetricsTests(ReportAnalysisTestBase):
    def test_annotation_and_summary_match_per_report_values(self):
        run_one = self.make_run('运行1')
        self.make_result(run_one, status='passed')
        self.make_result(run_one, status='failed')
        run_two = self.make_run('运行2')
        self.make_result(run_two, status='passed')
        self.make_result(run_two, status='passed')
        report_one = self.make_report(run_one, name='报告1')
        report_two = self.make_report(run_two, name='报告2')

        reports = annotate_report_metrics(TestReport.objects.all())
        by_id = {report.pk: report for report in reports}
        summary = report_list_summary(reports)

        self.assertEqual(by_id[report_one.pk].total_results, 2)
        self.assertEqual(by_id[report_one.pk].passed_results, 1)
        self.assertEqual(by_id[report_one.pk].failed_results, 1)
        self.assertAlmostEqual(by_id[report_one.pk].pass_rate, 0.5)
        self.assertAlmostEqual(by_id[report_two.pk].pass_rate, 1.0)
        self.assertEqual(summary['total_reports'], 2)
        self.assertAlmostEqual(summary['average_pass_rate'], 0.75)
        self.assertEqual(summary['average_pass_rate_display'], '75.0%')
        self.assertEqual(summary['covered_projects'], 1)
        self.assertEqual(summary['recent_failed_reports'], 1)

    def test_annotation_handles_suite_reports(self):
        suite = TestSuite.objects.create(name='回归套件', project=self.project, created_by=self.user)
        suite_run = TestSuiteRun.objects.create(
            name='套件运行', project=self.project, test_suite=suite,
            environment=self.environment, status='completed', created_by=self.user,
        )
        child = TestRun.objects.create(
            name='子运行', project=self.project, environment=self.environment,
            test_suite_run=suite_run, status='completed', created_by=self.user,
        )
        self.make_result(child, status='passed')
        self.make_result(child, status='error')
        report = TestReport.objects.create(
            name='套件报告', project=self.project, report_type='test_suite_run',
            report_format='html', content='<html></html>',
            test_suite_run=suite_run, created_by=self.user,
        )

        annotated = annotate_report_metrics(TestReport.objects.filter(pk=report.pk)).get()

        self.assertEqual(annotated.total_results, 2)
        self.assertEqual(annotated.passed_results, 1)
        self.assertEqual(annotated.failed_results, 1)
        self.assertAlmostEqual(annotated.pass_rate, 0.5)

    def test_summary_average_ignores_reports_without_results(self):
        run = self.make_run()
        self.make_result(run, status='passed')
        self.make_report(run, name='有结果')
        self.make_report(None, name='无结果')

        summary = report_list_summary(annotate_report_metrics(TestReport.objects.all()))

        self.assertEqual(summary['total_reports'], 2)
        self.assertAlmostEqual(summary['average_pass_rate'], 1.0)
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_analysis -v 1
```

Expected: FAIL / ERROR，信息包含 `ModuleNotFoundError: No module named 'test_manager.utils.report_analysis'`。

- [ ] **Step 3: 实现分析模块**

创建 `test_manager/utils/report_analysis.py`：

```python
"""测试报告的只读分析：结果集、单报告汇总、列表指标与汇总。"""
from datetime import timedelta

from django.db.models import (
    Case,
    Count,
    ExpressionWrapper,
    F,
    FloatField,
    IntegerField,
    OuterRef,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from test_manager.model.models import TestResult


FAILED_STATUSES = ('failed', 'error')
STATUS_ORDER = ('passed', 'failed', 'error', 'skipped')
STATUS_LABELS = {
    'passed': '通过',
    'failed': '失败',
    'error': '错误',
    'skipped': '跳过',
}


def report_results_queryset(report):
    """返回报告关联的 TestResult 查询集；无关联运行时返回空集。"""
    queryset = TestResult.objects.select_related('test_case', 'test_run')
    if report.test_run_id:
        return queryset.filter(test_run_id=report.test_run_id)
    if report.test_suite_run_id:
        return queryset.filter(test_run__test_suite_run_id=report.test_suite_run_id)
    return queryset.none()


def _report_duration(report):
    if report.test_run_id:
        run = report.test_run
        return run.duration if run else None
    if report.test_suite_run_id:
        suite_run = report.test_suite_run
        return suite_run.duration if suite_run else None
    return None


def report_summary(report, results_qs):
    """计算单报告 KPI、图表数据、失败与最慢用例。"""
    counts = {
        row['status']: row['count']
        for row in results_qs.values('status').annotate(count=Count('id'))
    }
    status_counts = {status: counts.get(status, 0) for status in STATUS_ORDER}
    total = sum(status_counts.values())
    passed = status_counts['passed']
    pass_rate = passed / total if total else None

    code_rows = list(
        results_qs.exclude(response_status_code__isnull=True)
        .values('response_status_code')
        .annotate(count=Count('id'))
        .order_by('-count', 'response_status_code')[:8]
    )
    status_codes = [
        {'label': str(row['response_status_code']), 'count': row['count']}
        for row in code_rows
    ]
    no_response = results_qs.filter(response_status_code__isnull=True).count()
    if no_response:
        status_codes.append({'label': '无响应', 'count': no_response})

    failures = list(
        results_qs.filter(status__in=FAILED_STATUSES)
        .order_by(F('response_time').desc(nulls_last=True), 'id')[:10]
    )
    slowest = list(
        results_qs.exclude(response_time__isnull=True)
        .order_by('-response_time')[:10]
    )

    duration = _report_duration(report)

    return {
        'analysis_available': bool(report.test_run_id or report.test_suite_run_id),
        'total': total,
        'passed': passed,
        'failed': status_counts['failed'],
        'error': status_counts['error'],
        'skipped': status_counts['skipped'],
        'status_counts': status_counts,
        'pass_rate': pass_rate,
        'pass_rate_display': f'{pass_rate * 100:.1f}%' if pass_rate is not None else '—',
        'duration': duration,
        'duration_display': f'{duration:.2f} 秒' if duration is not None else '—',
        'status_codes': status_codes,
        'status_labels': STATUS_LABELS,
        'status_chart': {
            'labels': [STATUS_LABELS[status] for status in STATUS_ORDER],
            'values': [status_counts[status] for status in STATUS_ORDER],
        },
        'code_chart': {
            'labels': [item['label'] for item in status_codes],
            'values': [item['count'] for item in status_codes],
        },
        'failures': failures,
        'slowest': slowest,
    }


def annotate_report_metrics(queryset):
    """为报告查询集注解 total_results、passed_results、failed_results、pass_rate。"""
    run_total = (
        TestResult.objects.filter(test_run=OuterRef('test_run'))
        .order_by().values('test_run').annotate(c=Count('id')).values('c')
    )
    run_passed = (
        TestResult.objects.filter(test_run=OuterRef('test_run'), status='passed')
        .order_by().values('test_run').annotate(c=Count('id')).values('c')
    )
    run_failed = (
        TestResult.objects.filter(test_run=OuterRef('test_run'), status__in=FAILED_STATUSES)
        .order_by().values('test_run').annotate(c=Count('id')).values('c')
    )
    suite_total = (
        TestResult.objects.filter(test_run__test_suite_run=OuterRef('test_suite_run'))
        .order_by().values('test_run__test_suite_run').annotate(c=Count('id')).values('c')
    )
    suite_passed = (
        TestResult.objects.filter(
            test_run__test_suite_run=OuterRef('test_suite_run'), status='passed',
        )
        .order_by().values('test_run__test_suite_run').annotate(c=Count('id')).values('c')
    )
    suite_failed = (
        TestResult.objects.filter(
            test_run__test_suite_run=OuterRef('test_suite_run'), status__in=FAILED_STATUSES,
        )
        .order_by().values('test_run__test_suite_run').annotate(c=Count('id')).values('c')
    )

    def pick(run_subquery, suite_subquery):
        return Coalesce(
            Case(
                When(report_type='test_run', then=Subquery(run_subquery, output_field=IntegerField())),
                When(report_type='test_suite_run', then=Subquery(suite_subquery, output_field=IntegerField())),
                default=Value(0),
                output_field=IntegerField(),
            ),
            Value(0),
            output_field=IntegerField(),
        )

    annotated = queryset.annotate(
        total_results=pick(run_total, suite_total),
        passed_results=pick(run_passed, suite_passed),
        failed_results=pick(run_failed, suite_failed),
    )
    return annotated.annotate(
        pass_rate=Case(
            When(total_results=0, then=Value(None, output_field=FloatField())),
            default=ExpressionWrapper(
                F('passed_results') * 1.0 / F('total_results'),
                output_field=FloatField(),
            ),
            output_field=FloatField(),
        )
    )


def report_list_summary(queryset):
    """计算列表页 4 项汇总指标。"""
    rates = list(
        queryset.exclude(total_results=0).values_list('pass_rate', flat=True)
    )
    average = sum(rates) / len(rates) if rates else None
    covered_projects = (
        queryset.order_by()
        .values_list('project_id', flat=True)
        .distinct()
        .count()
    )
    recent_failed = queryset.filter(
        created_at__gte=timezone.now() - timedelta(days=7),
        failed_results__gt=0,
    ).count()
    return {
        'total_reports': queryset.count(),
        'average_pass_rate': average,
        'average_pass_rate_display': f'{average * 100:.1f}%' if average is not None else '—',
        'recent_failed_reports': recent_failed,
        'covered_projects': covered_projects,
    }
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_analysis -v 1
```

Expected: `OK`，所有测试通过。

---
### Task 2: 列表视图（TDD）

**Files:**
- Modify: `test_manager/views/views.py:1227-1259`
- Test: `test_manager/tests/test_report_views.py`

- [ ] **Step 1: 写失败测试**

创建 `test_manager/tests/test_report_views.py`：

```python
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from test_manager.model.models import (
    Environment,
    Project,
    TestCase as ApiTestCase,
    TestReport,
    TestResult,
    TestRun,
)


class ReportViewTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='report-viewer', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='报告项目', created_by=self.user)
        self.other_project = Project.objects.create(name='其他项目', created_by=self.user)
        self.environment = Environment.objects.create(
            name='测试环境', project=self.project, base_url='https://example.com',
        )
        self.api_case = ApiTestCase.objects.create(
            name='登录接口', project=self.project, request_method='POST',
            request_url='https://example.com/login', created_by=self.user,
        )
        self.run = self.make_run()
        self.report = self.make_report(self.run, name='登录回归报告')
        self.make_result(self.run, status='passed')
        self.make_result(self.run, status='failed', status_code=500, response_time=30.0, error='断言失败')

    def make_run(self, name='运行A', project=None):
        return TestRun.objects.create(
            name=name, project=project or self.project, environment=self.environment,
            status='completed', created_by=self.user,
        )

    def make_result(self, run, status='passed', status_code=200, response_time=10.0,
                    error='', test_case=None):
        return TestResult.objects.create(
            test_run=run, test_case=test_case or self.api_case, status=status,
            response_status_code=status_code, response_time=response_time,
            error_message=error,
        )

    def make_report(self, run, name='报告', report_type='test_run', report_format='html',
                    project=None):
        return TestReport.objects.create(
            name=name, project=project or self.project, report_type=report_type,
            report_format=report_format, content='<html></html>',
            test_run=run if report_type == 'test_run' else None,
            created_by=self.user,
        )


class ReportListTests(ReportViewTestBase):
    def test_login_required(self):
        self.client.logout()

        response = self.client.get(reverse('test_report_list'))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)

    def test_filters_by_project_type_format_date_and_keyword(self):
        other_run = self.make_run(name='其他运行', project=self.other_project)
        TestReport.objects.create(
            name='其他报告', description='不应出现', project=self.other_project,
            report_type='test_run', report_format='json', content='{}',
            test_run=other_run, created_by=self.user,
        )
        old_report = self.make_report(self.run, name='旧报告', report_format='pdf')
        TestReport.objects.filter(pk=old_report.pk).update(
            created_at=timezone.now() - timedelta(days=30)
        )

        response = self.client.get(reverse('test_report_list'), {'project': self.project.pk})
        self.assertContains(response, '登录回归报告')
        self.assertNotContains(response, '其他报告')

        response = self.client.get(reverse('test_report_list'), {'report_format': 'json'})
        self.assertContains(response, '其他报告')
        self.assertNotContains(response, '登录回归报告')

        response = self.client.get(reverse('test_report_list'), {'report_type': 'test_suite_run'})
        self.assertEqual(response.context['summary']['total_reports'], 0)

        recent = (timezone.now() - timedelta(days=7)).date().isoformat()
        response = self.client.get(reverse('test_report_list'), {'date_from': recent})
        self.assertContains(response, '登录回归报告')
        self.assertNotContains(response, '旧报告')

        response = self.client.get(reverse('test_report_list'), {'q': '回归'})
        self.assertContains(response, '登录回归报告')
        self.assertNotContains(response, '其他报告')

        response = self.client.get(reverse('test_report_list'), {
            'project': self.project.pk,
            'report_type': 'test_run',
            'report_format': 'html',
            'q': '回归',
        })
        self.assertContains(response, '登录回归报告')
        self.assertNotContains(response, '其他报告')
        self.assertNotContains(response, '旧报告')

    def test_list_summary_metrics_follow_filters(self):
        passed_run = self.make_run(name='全通过运行')
        self.make_result(passed_run, status='passed')
        self.make_report(passed_run, name='全通过报告')

        response = self.client.get(reverse('test_report_list'))
        summary = response.context['summary']
        self.assertEqual(summary['total_reports'], 2)
        self.assertAlmostEqual(summary['average_pass_rate'], 0.75)
        self.assertEqual(summary['average_pass_rate_display'], '75.0%')
        self.assertEqual(summary['recent_failed_reports'], 1)
        self.assertEqual(summary['covered_projects'], 1)

        response = self.client.get(reverse('test_report_list'), {'project': self.other_project.pk})
        self.assertEqual(response.context['summary']['total_reports'], 0)
        self.assertEqual(response.context['summary']['average_pass_rate_display'], '—')

    def test_pass_rate_sort_puts_empty_last(self):
        passed_run = self.make_run(name='全通过运行')
        self.make_result(passed_run, status='passed')
        passed_report = self.make_report(passed_run, name='全通过报告')
        orphan = TestReport.objects.create(
            name='孤儿报告', project=self.project, report_type='test_run',
            report_format='html', content='<html></html>', created_by=self.user,
        )

        response = self.client.get(reverse('test_report_list'), {'sort': 'pass_rate'})
        ids = [report.pk for report in response.context['page_obj'].object_list]
        self.assertEqual(ids, [self.report.pk, passed_report.pk, orphan.pk])

        response = self.client.get(reverse('test_report_list'), {'sort': '-pass_rate'})
        ids = [report.pk for report in response.context['page_obj'].object_list]
        self.assertEqual(ids, [passed_report.pk, self.report.pk, orphan.pk])

    def test_pagination_preserves_filters(self):
        for index in range(11):
            self.make_report(self.run, name=f'批量报告{index}')

        response = self.client.get(reverse('test_report_list'), {
            'project': self.project.pk, 'sort': 'pass_rate', 'page': 2,
        })

        self.assertEqual(response.context['page_obj'].number, 2)
        body = response.content.decode()
        self.assertIn('sort=pass_rate', body)
        self.assertIn(f'project={self.project.pk}', body)

    def test_list_renders_summary_and_status_badges(self):
        response = self.client.get(reverse('test_report_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '平均通过率')
        self.assertContains(response, '有失败')
        self.assertContains(response, '50.0%')
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.ReportListTests -v 1
```

Expected: FAIL。列表页尚未显示汇总指标，`response.context['summary']` 不存在。

- [ ] **Step 3: 重写列表视图**

在 `test_manager/views/views.py` 顶部导入区补充：

```python
import io

from django.db.models import F
from django.http import FileResponse, Http404

from test_manager.utils.report_analysis import (
    annotate_report_metrics,
    report_list_summary,
    report_results_queryset,
    report_summary,
)
```

（`io`、`FileResponse`、`Http404`、`report_results_queryset`、`report_summary` 供 Task 4/6 使用，可先一并加入。）

在 `test_report_list` 之前加入：

```python
REPORT_SORT_OPTIONS = [
    ('-created_at', '生成时间（新→旧）'),
    ('created_at', '生成时间（旧→新）'),
    ('name', '名称（A→Z）'),
    ('-pass_rate', '通过率（高→低）'),
    ('pass_rate', '通过率（低→高）'),
]


def _parse_date(value):
    try:
        return datetime.datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None
```

用以下实现替换现有 `test_report_list`：

```python
@login_required
def test_report_list(request):
    """测试报告列表页面"""
    project_id = request.GET.get('project', '')
    report_type = request.GET.get('report_type', '')
    report_format = request.GET.get('report_format', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    search_query = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', '-created_at')

    reports = TestReport.objects.select_related(
        'project', 'test_run', 'test_suite_run', 'created_by'
    )

    if project_id.isdigit():
        reports = reports.filter(project_id=project_id)
    if report_type in dict(TestReport.REPORT_TYPE_CHOICES):
        reports = reports.filter(report_type=report_type)
    if report_format in dict(TestReport.REPORT_FORMAT_CHOICES):
        reports = reports.filter(report_format=report_format)

    parsed_from = _parse_date(date_from)
    if parsed_from:
        reports = reports.filter(created_at__date__gte=parsed_from)
    parsed_to = _parse_date(date_to)
    if parsed_to:
        reports = reports.filter(created_at__date__lte=parsed_to)

    if search_query:
        reports = reports.filter(
            Q(name__icontains=search_query) | Q(description__icontains=search_query)
        )

    reports = annotate_report_metrics(reports)
    summary = report_list_summary(reports)

    sort_map = {
        '-created_at': F('created_at').desc(),
        'created_at': F('created_at').asc(),
        'name': F('name').asc(),
        '-pass_rate': F('pass_rate').desc(nulls_last=True),
        'pass_rate': F('pass_rate').asc(nulls_last=True),
    }
    valid_sort = sort if sort in sort_map else '-created_at'
    reports = reports.order_by(sort_map[valid_sort], 'pk')

    page_obj = Paginator(reports, 10).get_page(request.GET.get('page'))
    for report in page_obj.object_list:
        report.pass_rate_percent = (
            round(report.pass_rate * 100, 1) if report.pass_rate is not None else None
        )
        duration = None
        if report.test_run_id and report.test_run:
            duration = report.test_run.duration
        elif report.test_suite_run_id and report.test_suite_run:
            duration = report.test_suite_run.duration
        report.duration_display = f'{duration:.2f} 秒' if duration is not None else '—'

    context = {
        'page_obj': page_obj,
        'projects': Project.objects.all(),
        'summary': summary,
        'selected_project': project_id,
        'report_type': report_type,
        'report_format': report_format,
        'date_from': date_from,
        'date_to': date_to,
        'search_query': search_query,
        'sort': valid_sort,
        'sort_options': REPORT_SORT_OPTIONS,
    }

    return render(request, 'test_manager/test_report_list.html', context)
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.ReportListTests -v 1
```

Expected: `OK`。如果模板尚未重写导致 `assertContains` 失败，先完成 Task 3，再回到本步骤验证。

---

### Task 3: 列表模板与共享样式

**Files:**
- Rewrite: `templates/test_manager/test_report_list.html`
- Modify: `static/css/system-theme.css`（文件末尾追加）

- [ ] **Step 1: 重写列表模板**

将 `templates/test_manager/test_report_list.html` 完整替换为：

```html
{% extends 'base.html' %}

{% block title %}测试报告{% endblock %}
{% block header %}测试报告{% endblock %}

{% block content %}
    <div class="report-page">
        <p class="text-muted report-page-intro">按项目、类型、格式与日期筛选报告，并通过率快速定位失败运行。</p>

        <div class="row g-3 report-kpi-grid mb-3">
            <div class="col-6 col-lg-3">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">报告总数</div>
                    <div class="report-kpi-value">{{ summary.total_reports }}</div>
                    <div class="report-kpi-sub">当前筛选结果</div>
                </div>
            </div>
            <div class="col-6 col-lg-3">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">平均通过率</div>
                    <div class="report-kpi-value">{{ summary.average_pass_rate_display }}</div>
                    <div class="report-kpi-sub">有结果的报告等权平均</div>
                </div>
            </div>
            <div class="col-6 col-lg-3">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">近 7 天有失败</div>
                    <div class="report-kpi-value">{{ summary.recent_failed_reports }}</div>
                    <div class="report-kpi-sub">存在失败或错误的报告</div>
                </div>
            </div>
            <div class="col-6 col-lg-3">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">覆盖项目</div>
                    <div class="report-kpi-value">{{ summary.covered_projects }}</div>
                    <div class="report-kpi-sub">当前筛选涉及的项目数</div>
                </div>
            </div>
        </div>

        <div class="card border-0 report-filter-card mb-3">
            <div class="card-body">
                <form method="get" class="row g-2 align-items-end">
                    <div class="col-12 col-md-6 col-xl-2">
                        <label class="form-label small text-muted" for="report-project">项目</label>
                        <select name="project" id="report-project" class="form-select form-select-sm">
                            <option value="">全部项目</option>
                            {% for project in projects %}
                                <option value="{{ project.id }}"
                                        {% if selected_project == project.id|stringformat:"s" %}selected{% endif %}>{{ project.name }}</option>
                            {% endfor %}
                        </select>
                    </div>
                    <div class="col-6 col-md-3 col-xl-2">
                        <label class="form-label small text-muted" for="report-type">报告类型</label>
                        <select name="report_type" id="report-type" class="form-select form-select-sm">
                            <option value="">全部类型</option>
                            <option value="test_run" {% if report_type == 'test_run' %}selected{% endif %}>单个测试运行</option>
                            <option value="test_suite_run" {% if report_type == 'test_suite_run' %}selected{% endif %}>测试套件运行</option>
                            <option value="custom" {% if report_type == 'custom' %}selected{% endif %}>自定义</option>
                        </select>
                    </div>
                    <div class="col-6 col-md-3 col-xl-2">
                        <label class="form-label small text-muted" for="report-format">报告格式</label>
                        <select name="report_format" id="report-format" class="form-select form-select-sm">
                            <option value="">全部格式</option>
                            <option value="html" {% if report_format == 'html' %}selected{% endif %}>HTML</option>
                            <option value="pdf" {% if report_format == 'pdf' %}selected{% endif %}>PDF</option>
                            <option value="json" {% if report_format == 'json' %}selected{% endif %}>JSON</option>
                        </select>
                    </div>
                    <div class="col-6 col-md-3 col-xl-2">
                        <label class="form-label small text-muted" for="report-date-from">开始日期</label>
                        <input type="date" name="date_from" id="report-date-from" class="form-control form-control-sm"
                               value="{{ date_from }}">
                    </div>
                    <div class="col-6 col-md-3 col-xl-2">
                        <label class="form-label small text-muted" for="report-date-to">结束日期</label>
                        <input type="date" name="date_to" id="report-date-to" class="form-control form-control-sm"
                               value="{{ date_to }}">
                    </div>
                    <div class="col-12 col-md-6 col-xl-2">
                        <label class="form-label small text-muted" for="report-q">关键词</label>
                        <input type="text" name="q" id="report-q" class="form-control form-control-sm"
                               placeholder="名称或描述" value="{{ search_query }}">
                    </div>
                    <div class="col-12 col-xl-auto d-flex gap-2">
                        <button type="submit" class="btn btn-sm btn-primary">
                            <i class="bi bi-funnel"></i> 筛选
                        </button>
                        <a href="{% url 'test_report_list' %}" class="btn btn-sm btn-outline-secondary">重置</a>
                    </div>
                </form>
            </div>
        </div>

        <div class="card border-0 report-table-card">
            <div class="card-header bg-transparent d-flex flex-wrap justify-content-between align-items-center gap-2">
                <div class="fw-semibold">报告列表</div>
                <form method="get" class="d-flex align-items-center gap-2">
                    {% for key, value in request.GET.items %}
                        {% if key != 'sort' and key != 'page' %}
                            <input type="hidden" name="{{ key }}" value="{{ value }}">
                        {% endif %}
                    {% endfor %}
                    <label for="report-sort" class="small text-muted mb-0">排序</label>
                    <select name="sort" id="report-sort" class="form-select form-select-sm report-sort-select"
                            onchange="this.form.submit()">
                        {% for value, label in sort_options %}
                            <option value="{{ value }}" {% if sort == value %}selected{% endif %}>{{ label }}</option>
                        {% endfor %}
                    </select>
                </form>
            </div>
            <div class="card-body p-0">
                {% if page_obj.object_list %}
                    <div class="table-responsive">
                        <table class="table table-hover align-middle mb-0 report-table">
                            <thead>
                            <tr>
                                <th>报告</th>
                                <th>项目</th>
                                <th>类型</th>
                                <th>通过率</th>
                                <th class="text-end">用例数</th>
                                <th class="text-end">耗时</th>
                                <th>格式</th>
                                <th>生成时间</th>
                                <th class="text-end">操作</th>
                            </tr>
                            </thead>
                            <tbody>
                            {% for report in page_obj %}
                                <tr>
                                    <td>
                                        <a class="fw-semibold text-decoration-none"
                                           href="{% url 'test_report_detail' report.pk %}">{{ report.name }}</a>
                                        {% if report.description %}
                                            <div class="small text-muted text-truncate report-description">{{ report.description }}</div>
                                        {% endif %}
                                    </td>
                                    <td>{{ report.project.name }}</td>
                                    <td>
                                        {% if report.report_type == 'test_run' %}
                                            <span class="badge bg-primary-subtle text-primary-emphasis">单个测试运行</span>
                                        {% elif report.report_type == 'test_suite_run' %}
                                            <span class="badge bg-info-subtle text-info-emphasis">测试套件运行</span>
                                        {% else %}
                                            <span class="badge bg-secondary-subtle text-secondary-emphasis">自定义</span>
                                        {% endif %}
                                    </td>
                                    <td>
                                        <div class="d-flex align-items-center gap-2">
                                            {% if report.pass_rate is not None %}
                                                <span class="report-pass-value">{{ report.pass_rate_percent }}%</span>
                                                {% if not report.total_results %}
                                                    <span class="badge bg-secondary-subtle text-secondary-emphasis">无数据</span>
                                                {% elif report.failed_results %}
                                                    <span class="badge bg-danger-subtle text-danger-emphasis">有失败</span>
                                                {% else %}
                                                    <span class="badge bg-success-subtle text-success-emphasis">全部通过</span>
                                                {% endif %}
                                            {% else %}
                                                <span class="report-pass-value text-muted">—</span>
                                                <span class="badge bg-secondary-subtle text-secondary-emphasis">无数据</span>
                                            {% endif %}
                                        </div>
                                        {% if report.total_results %}
                                            <div class="progress report-pass-bar mt-1" role="progressbar"
                                                 aria-valuenow="{{ report.pass_rate_percent }}" aria-valuemin="0"
                                                 aria-valuemax="100" aria-label="{{ report.name }} 通过率">
                                                <div class="progress-bar bg-success"
                                                     style="width: {% widthratio report.pass_rate 1 100 %}%"></div>
                                            </div>
                                        {% endif %}
                                    </td>
                                    <td class="text-end">{{ report.total_results }}</td>
                                    <td class="text-end">{{ report.duration_display }}</td>
                                    <td><span class="badge bg-light text-dark border">{{ report.get_report_format_display }}</span></td>
                                    <td class="text-nowrap">{{ report.created_at|date:"Y-m-d H:i" }}</td>
                                    <td class="text-end">
                                        <div class="btn-group btn-group-sm">
                                            <a href="{% url 'test_report_detail' report.pk %}"
                                               class="btn btn-outline-primary">查看</a>
                                            <a href="{% url 'test_report_delete' report.pk %}"
                                               class="btn btn-outline-danger">删除</a>
                                        </div>
                                    </td>
                                </tr>
                            {% empty %}
                                <tr>
                                    <td colspan="9" class="text-center text-muted py-4">没有符合条件的测试报告</td>
                                </tr>
                            {% endfor %}
                            </tbody>
                        </table>
                    </div>
                    {% include 'pagination.html' with page_obj=page_obj %}
                {% else %}
                    <div class="text-center py-5">
                        <i class="bi bi-file-earmark-bar-graph display-6 text-muted"></i>
                        <h5 class="mt-3">没有符合条件的测试报告</h5>
                        <p class="text-muted mb-3">调整筛选条件，或先到测试运行列表生成报告。</p>
                        <a class="btn btn-sm btn-primary" href="{% url 'test_run_list' %}">前往测试运行</a>
                    </div>
                {% endif %}
            </div>
        </div>
    </div>
{% endblock %}
```

- [ ] **Step 2: 追加共享样式**

在 `static/css/system-theme.css` 末尾追加：

```css
/* ---------- Report pages ---------- */
.report-page-intro {
  margin-bottom: 1rem;
}

.report-kpi-card {
  height: 100%;
  padding: 0.9rem 1rem;
  border: 1px solid var(--et-border);
  border-radius: var(--et-radius);
  background: var(--et-surface);
  box-shadow: var(--et-shadow-sm);
}

.report-kpi-label {
  font-size: 0.75rem;
  color: var(--et-muted);
}

.report-kpi-value {
  font-size: 1.5rem;
  font-weight: 600;
  line-height: 1.3;
  color: var(--et-heading);
  font-variant-numeric: tabular-nums;
}

.report-kpi-sub {
  font-size: 0.72rem;
  color: var(--et-muted);
}

.report-filter-card,
.report-table-card {
  border: 1px solid var(--et-border) !important;
  border-radius: var(--et-radius);
  background: var(--et-surface);
  box-shadow: var(--et-shadow-sm);
}

.report-table {
  --bs-table-color: var(--et-text);
  --bs-table-bg: transparent;
  --bs-table-hover-bg: var(--et-surface-soft);
}

.report-table thead th {
  font-size: 0.72rem;
  font-weight: 600;
  letter-spacing: 0.03em;
  text-transform: uppercase;
  color: var(--et-muted);
  border-bottom: 1px solid var(--et-border);
  white-space: nowrap;
}

.report-table td {
  border-color: var(--et-border-soft);
}

.report-description {
  max-width: 280px;
}

.report-pass-value {
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}

.report-pass-bar {
  height: 4px;
  min-width: 72px;
  background: var(--et-border-soft);
}

.report-sort-select {
  width: auto;
  min-width: 170px;
}

.report-chart {
  position: relative;
  height: 260px;
}

.report-chart-empty {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--et-muted);
  font-size: 0.85rem;
}

.report-meta {
  color: var(--et-muted);
}

.report-tabs {
  flex-wrap: nowrap;
  overflow-x: auto;
}

.report-tabs .nav-link {
  white-space: nowrap;
}

.report-status-badge {
  font-weight: 500;
}

.report-status-passed {
  background: var(--et-success-soft);
  color: var(--et-success);
}

.report-status-failed {
  background: var(--et-danger-soft);
  color: var(--et-danger);
}

.report-status-error {
  background: var(--et-warning-soft);
  color: var(--et-warning);
}

.report-status-skipped {
  background: var(--et-surface-soft);
  color: var(--et-muted);
}

.report-raw-frame {
  width: 100%;
  min-height: 70vh;
  border: 1px solid var(--et-border);
  border-radius: var(--et-radius);
  background: #fff;
}

.report-code {
  max-height: 70vh;
  overflow: auto;
  margin: 0;
  padding: 1rem;
  border: 1px solid var(--et-border);
  border-radius: var(--et-radius);
  background: var(--et-surface-soft);
  font-size: 0.8rem;
  white-space: pre-wrap;
  word-break: break-word;
}

.report-cell-name {
  max-width: 220px;
}

.report-cell-url {
  max-width: 260px;
}

.report-cell-error {
  max-width: 220px;
}

html[data-theme="dark"] .report-code,
html[data-theme="dark"] .report-raw-frame {
  color-scheme: dark;
}

@media (max-width: 768px) {
  .report-kpi-value {
    font-size: 1.25rem;
  }

  .report-description {
    max-width: 180px;
  }

  .report-chart {
    height: 220px;
  }

  .report-cell-name,
  .report-cell-url,
  .report-cell-error {
    max-width: 160px;
  }
}

@media print {
  .report-tabs,
  .report-page-intro,
  .btn-toolbar {
    display: none !important;
  }

  .report-table-card,
  .report-kpi-card {
    box-shadow: none !important;
    break-inside: avoid;
  }
}
```

- [ ] **Step 3: 运行列表测试**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.ReportListTests -v 1
```

Expected: `OK`，6 个测试全部通过。

---

### Task 4: 详情视图（TDD）

**Files:**
- Modify: `test_manager/views/views.py:1262-1286`
- Modify: `test_manager/tests/test_report_views.py`（追加测试类）

- [ ] **Step 1: 追加失败测试**

在 `test_manager/tests/test_report_views.py` 末尾追加：

```python
class ReportDetailTests(ReportViewTestBase):
    def test_login_required(self):
        self.client.logout()

        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)

    def test_detail_renders_kpis_and_tabs(self):
        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]))

        self.assertEqual(response.status_code, 200)
        summary = response.context['summary']
        self.assertEqual(summary['total'], 2)
        self.assertEqual(summary['passed'], 1)
        self.assertEqual(summary['failed'], 1)
        self.assertAlmostEqual(summary['pass_rate'], 0.5)
        self.assertEqual(summary['pass_rate_display'], '50.0%')
        self.assertTrue(summary['analysis_available'])
        self.assertContains(response, '概览')
        self.assertContains(response, '用例明细')
        self.assertContains(response, '原始内容')
        self.assertContains(response, '50.0%')
        self.assertContains(response, '失败用例')
        self.assertContains(response, '最慢用例')
        self.assertContains(response, '断言失败')

    def test_result_tab_filters_by_status_and_keyword(self):
        payment_case = ApiTestCase.objects.create(
            name='支付接口', project=self.project, request_method='GET',
            request_url='https://example.com/pay', created_by=self.user,
        )
        self.make_result(self.run, status='passed', test_case=payment_case)

        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]), {
            'tab': 'results', 'result_status': 'failed',
        })
        self.assertEqual(response.context['result_page'].paginator.count, 1)
        self.assertContains(response, '登录接口')
        self.assertNotContains(response, '支付接口')

        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]), {
            'tab': 'results', 'result_q': '支付',
        })
        self.assertEqual(response.context['result_page'].paginator.count, 1)
        self.assertContains(response, '支付接口')
        self.assertNotContains(response, '登录接口')

    def test_result_tab_paginates_twenty_per_page(self):
        for _ in range(25):
            self.make_result(self.run, status='passed')

        response = self.client.get(reverse('test_report_detail', args=[self.report.pk]), {
            'tab': 'results', 'page': 2,
        })

        self.assertEqual(response.context['result_page'].paginator.count, 27)
        self.assertEqual(len(response.context['result_page'].object_list), 7)

    def test_detail_orphan_report_degrades(self):
        orphan = TestReport.objects.create(
            name='孤儿报告', project=self.project, report_type='test_run',
            report_format='html', content='<html>原始内容</html>', created_by=self.user,
        )

        response = self.client.get(reverse('test_report_detail', args=[orphan.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['summary']['analysis_available'])
        self.assertContains(response, '关联的测试运行已不存在')
        self.assertContains(response, '原始内容')

    def test_suite_report_aggregates_child_runs(self):
        suite = TestSuite.objects.create(name='回归套件', project=self.project, created_by=self.user)
        suite_run = TestSuiteRun.objects.create(
            name='套件运行', project=self.project, test_suite=suite,
            environment=self.environment, status='completed', created_by=self.user,
        )
        child = TestRun.objects.create(
            name='子运行', project=self.project, environment=self.environment,
            test_suite_run=suite_run, status='completed', created_by=self.user,
        )
        self.make_result(child, status='passed')
        self.make_result(child, status='error', status_code=500)
        report = TestReport.objects.create(
            name='套件报告', project=self.project, report_type='test_suite_run',
            report_format='html', content='<html></html>',
            test_suite_run=suite_run, created_by=self.user,
        )

        response = self.client.get(reverse('test_report_detail', args=[report.pk]), {
            'tab': 'results',
        })

        summary = response.context['summary']
        self.assertEqual(summary['total'], 2)
        self.assertEqual(summary['error'], 1)
        self.assertContains(response, '子运行')
```

在文件顶部导入列表补充：

```python
from test_manager.model.models import TestSuite, TestSuiteRun
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.ReportDetailTests -v 1
```

Expected: FAIL，详情视图尚未提供 `summary`、`result_page`、`active_tab`。

- [ ] **Step 3: 重写详情视图**

用以下实现替换现有 `test_report_detail`：

```python
@login_required
def test_report_detail(request, pk):
    """测试报告详情页面"""
    report = get_object_or_404(
        TestReport.objects.select_related(
            'project', 'test_run', 'test_run__environment',
            'test_suite_run', 'test_suite_run__environment', 'created_by',
        ),
        pk=pk,
    )
    results_qs = report_results_queryset(report)
    summary = report_summary(report, results_qs)

    result_status = request.GET.get('result_status', '')
    result_q = request.GET.get('result_q', '').strip()
    detail_results = results_qs
    if result_status in ('passed', 'failed', 'error', 'skipped'):
        detail_results = detail_results.filter(status=result_status)
    if result_q:
        detail_results = detail_results.filter(test_case__name__icontains=result_q)
    detail_results = detail_results.order_by('id')
    result_page = Paginator(detail_results, 20).get_page(request.GET.get('page'))

    active_tab = request.GET.get('tab', 'overview')
    if active_tab not in ('overview', 'results', 'raw'):
        active_tab = 'overview'

    report_content = None
    pdf_url = None
    if report.report_format == 'html':
        report_content = report.content
    elif report.report_format == 'json':
        try:
            report_content = json.dumps(
                json.loads(report.content), indent=2, ensure_ascii=False, default=str
            )
        except (TypeError, ValueError):
            report_content = report.content
    elif report.report_format == 'pdf':
        pdf_url = report.pdf_file.url if report.pdf_file else None
    else:
        report_content = report.content

    context = {
        'report': report,
        'summary': summary,
        'result_page': result_page,
        'result_status': result_status,
        'result_q': result_q,
        'status_options': [
            ('', '全部状态'),
            ('passed', '通过'),
            ('failed', '失败'),
            ('error', '错误'),
            ('skipped', '跳过'),
        ],
        'active_tab': active_tab,
        'report_content': report_content,
        'pdf_url': pdf_url,
        'content_length': len(report.content or ''),
    }

    return render(request, 'test_manager/test_report_detail.html', context)
```

- [ ] **Step 4: 运行测试确认通过**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.ReportDetailTests -v 1
```

Expected: `OK`。如果模板尚未重写导致内容断言失败，先完成 Task 5，再回到本步骤验证。

---

### Task 5: 详情模板（三页签 + 图表）

**Files:**
- Rewrite: `templates/test_manager/test_report_detail.html`

- [ ] **Step 1: 完整替换详情模板**

将 `templates/test_manager/test_report_detail.html` 完整替换为：

```html
{% extends 'base.html' %}
{% load custom_filters %}

{% block title %}{{ report.name }} - 测试报告{% endblock %}
{% block header %}{{ report.name }}{% endblock %}

{% block header_buttons %}
    <a href="{% url 'test_report_list' %}" class="btn btn-sm btn-outline-secondary">
        <i class="bi bi-arrow-left"></i> 返回列表
    </a>
    <div class="btn-group">
        <button type="button" class="btn btn-sm btn-primary dropdown-toggle" data-bs-toggle="dropdown"
                aria-expanded="false">
            <i class="bi bi-download"></i> 下载
        </button>
        <ul class="dropdown-menu dropdown-menu-end">
            {% if report.report_format == 'html' %}
                <li><a class="dropdown-item" href="{% url 'test_report_download' report.pk 'html' %}">下载 HTML</a></li>
            {% elif report.report_format == 'json' %}
                <li><a class="dropdown-item" href="{% url 'test_report_download' report.pk 'json' %}">下载 JSON</a></li>
            {% endif %}
            {% if report.pdf_file %}
                <li><a class="dropdown-item" href="{% url 'test_report_download' report.pk 'pdf' %}">下载 PDF</a></li>
            {% endif %}
            {% if summary.analysis_available %}
                <li><a class="dropdown-item" href="{% url 'test_report_download' report.pk 'xlsx' %}">导出用例明细 Excel</a></li>
            {% endif %}
            {% if report.report_format == 'pdf' and not report.pdf_file %}
                <li><span class="dropdown-item-text text-muted small">PDF 文件缺失</span></li>
            {% endif %}
        </ul>
    </div>
    <button type="button" class="btn btn-sm btn-outline-secondary" onclick="window.print()">
        <i class="bi bi-printer"></i> 打印
    </button>
    <a href="{% url 'test_report_delete' report.pk %}" class="btn btn-sm btn-outline-danger">
        <i class="bi bi-trash"></i> 删除
    </a>
{% endblock %}

{% block content %}
    <div class="report-page">
        <div class="report-meta small mb-3 d-flex flex-wrap align-items-center gap-2">
            <span><i class="bi bi-folder2"></i> {{ report.project.name }}</span>
            <span>·</span>
            <span>
                {% if report.report_type == 'test_run' %}单个测试运行
                {% elif report.report_type == 'test_suite_run' %}测试套件运行
                {% else %}自定义{% endif %}
            </span>
            <span>·</span>
            <span>{{ report.get_report_format_display }}</span>
            <span>·</span>
            <span>{{ report.created_by.username|default:'—' }}</span>
            <span>·</span>
            <span>{{ report.created_at|date:"Y-m-d H:i" }}</span>
        </div>

        <div class="row g-3 report-kpi-grid mb-3">
            <div class="col-6 col-md-4 col-xl">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">通过率</div>
                    <div class="report-kpi-value">{{ summary.pass_rate_display }}</div>
                    <div class="report-kpi-sub">通过 / 总用例</div>
                </div>
            </div>
            <div class="col-6 col-md-4 col-xl">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">总用例</div>
                    <div class="report-kpi-value">{{ summary.total }}</div>
                    <div class="report-kpi-sub">关联运行结果数</div>
                </div>
            </div>
            <div class="col-6 col-md-4 col-xl">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">通过</div>
                    <div class="report-kpi-value text-success">{{ summary.passed }}</div>
                    <div class="report-kpi-sub">passed</div>
                </div>
            </div>
            <div class="col-6 col-md-4 col-xl">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">失败</div>
                    <div class="report-kpi-value text-danger">{{ summary.failed }}</div>
                    <div class="report-kpi-sub">failed</div>
                </div>
            </div>
            <div class="col-6 col-md-4 col-xl">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">错误</div>
                    <div class="report-kpi-value text-warning">{{ summary.error }}</div>
                    <div class="report-kpi-sub">error</div>
                </div>
            </div>
            <div class="col-6 col-md-4 col-xl">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">跳过</div>
                    <div class="report-kpi-value text-muted">{{ summary.skipped }}</div>
                    <div class="report-kpi-sub">skipped</div>
                </div>
            </div>
            <div class="col-6 col-md-4 col-xl">
                <div class="report-kpi-card">
                    <div class="report-kpi-label">耗时</div>
                    <div class="report-kpi-value">{{ summary.duration_display }}</div>
                    <div class="report-kpi-sub">运行总时长</div>
                </div>
            </div>
        </div>

        <ul class="nav nav-tabs report-tabs mb-3" id="reportTabs" role="tablist">
            <li class="nav-item" role="presentation">
                <button class="nav-link {% if active_tab == 'overview' %}active{% endif %}" id="overview-tab"
                        data-bs-toggle="tab" data-bs-target="#tab-overview" type="button" role="tab"
                        aria-controls="tab-overview"
                        aria-selected="{% if active_tab == 'overview' %}true{% else %}false{% endif %}">概览
                </button>
            </li>
            <li class="nav-item" role="presentation">
                <button class="nav-link {% if active_tab == 'results' %}active{% endif %}" id="results-tab"
                        data-bs-toggle="tab" data-bs-target="#tab-results" type="button" role="tab"
                        aria-controls="tab-results"
                        aria-selected="{% if active_tab == 'results' %}true{% else %}false{% endif %}">用例明细
                </button>
            </li>
            <li class="nav-item" role="presentation">
                <button class="nav-link {% if active_tab == 'raw' %}active{% endif %}" id="raw-tab"
                        data-bs-toggle="tab" data-bs-target="#tab-raw" type="button" role="tab"
                        aria-controls="tab-raw"
                        aria-selected="{% if active_tab == 'raw' %}true{% else %}false{% endif %}">原始内容
                </button>
            </li>
        </ul>

        <div class="tab-content report-tab-content">
            <div class="tab-pane fade {% if active_tab == 'overview' %}show active{% endif %}" id="tab-overview"
                 role="tabpanel" aria-labelledby="overview-tab" tabindex="0">
                {% if summary.analysis_available %}
                    <div class="row g-3 mb-3">
                        <div class="col-lg-5">
                            <div class="report-kpi-card h-100">
                                <div class="fw-semibold mb-2">状态分布</div>
                                <div class="report-chart">
                                    {% if summary.total %}
                                        <canvas id="report-status-chart" role="img" aria-label="测试状态分布"></canvas>
                                    {% else %}
                                        <div class="report-chart-empty">暂无结果数据</div>
                                    {% endif %}
                                </div>
                            </div>
                        </div>
                        <div class="col-lg-7">
                            <div class="report-kpi-card h-100">
                                <div class="fw-semibold mb-2">状态码分布</div>
                                <div class="report-chart">
                                    {% if summary.status_codes %}
                                        <canvas id="report-code-chart" role="img" aria-label="响应状态码分布"></canvas>
                                    {% else %}
                                        <div class="report-chart-empty">暂无状态码数据</div>
                                    {% endif %}
                                </div>
                            </div>
                        </div>
                    </div>

                    <div class="row g-3">
                        <div class="col-lg-6">
                            <div class="card border-0 report-table-card h-100">
                                <div class="card-header bg-transparent d-flex justify-content-between align-items-center">
                                    <span class="fw-semibold">失败用例</span>
                                    <span class="badge bg-danger-subtle text-danger-emphasis">{{ summary.failed|add:summary.error }}</span>
                                </div>
                                <div class="card-body p-0">
                                    {% if summary.failures %}
                                        <div class="table-responsive">
                                            <table class="table table-sm table-hover mb-0 report-table">
                                                <thead>
                                                <tr>
                                                    <th>用例名称</th>
                                                    <th>状态</th>
                                                    <th>状态码</th>
                                                    <th class="text-end">耗时</th>
                                                    <th>错误摘要</th>
                                                </tr>
                                                </thead>
                                                <tbody>
                                                {% for result in summary.failures %}
                                                    <tr>
                                                        <td class="text-truncate report-cell-name"
                                                            title="{{ result.test_case.name }}">{{ result.test_case.name }}</td>
                                                        <td>
                                                            <span class="badge report-status-badge report-status-{{ result.status }}">{{ summary.status_labels|get_item:result.status }}</span>
                                                        </td>
                                                        <td>{{ result.response_status_code|default:'—' }}</td>
                                                        <td class="text-end text-nowrap">
                                                            {% if result.response_time is not None %}{{ result.response_time|floatformat:2 }} ms{% else %}—{% endif %}
                                                        </td>
                                                        <td class="text-truncate report-cell-error"
                                                            title="{{ result.error_message }}">{{ result.error_message|default:'—'|truncatechars:80 }}</td>
                                                    </tr>
                                                {% endfor %}
                                                </tbody>
                                            </table>
                                        </div>
                                    {% else %}
                                        <p class="text-muted small p-3 mb-0">没有失败或错误用例。</p>
                                    {% endif %}
                                </div>
                            </div>
                        </div>
                        <div class="col-lg-6">
                            <div class="card border-0 report-table-card h-100">
                                <div class="card-header bg-transparent d-flex justify-content-between align-items-center">
                                    <span class="fw-semibold">最慢用例</span>
                                    <span class="badge bg-secondary-subtle text-secondary-emphasis">Top 10</span>
                                </div>
                                <div class="card-body p-0">
                                    {% if summary.slowest %}
                                        <div class="table-responsive">
                                            <table class="table table-sm table-hover mb-0 report-table">
                                                <thead>
                                                <tr>
                                                    <th>用例名称</th>
                                                    <th>状态</th>
                                                    <th>状态码</th>
                                                    <th class="text-end">耗时</th>
                                                </tr>
                                                </thead>
                                                <tbody>
                                                {% for result in summary.slowest %}
                                                    <tr>
                                                        <td class="text-truncate report-cell-name"
                                                            title="{{ result.test_case.name }}">{{ result.test_case.name }}</td>
                                                        <td>
                                                            <span class="badge report-status-badge report-status-{{ result.status }}">{{ summary.status_labels|get_item:result.status }}</span>
                                                        </td>
                                                        <td>{{ result.response_status_code|default:'—' }}</td>
                                                        <td class="text-end text-nowrap">{{ result.response_time|floatformat:2 }} ms</td>
                                                    </tr>
                                                {% endfor %}
                                                </tbody>
                                            </table>
                                        </div>
                                    {% else %}
                                        <p class="text-muted small p-3 mb-0">没有可用的响应时间数据。</p>
                                    {% endif %}
                                </div>
                            </div>
                        </div>
                    </div>
                {% else %}
                    <div class="alert alert-warning d-flex flex-wrap justify-content-between align-items-center gap-2">
                        <span>关联的测试运行已不存在，无法生成分析。</span>
                        <button type="button" class="btn btn-sm btn-outline-secondary" data-bs-toggle="tab"
                                data-bs-target="#tab-raw">查看原始内容
                        </button>
                    </div>
                {% endif %}
            </div>

            <div class="tab-pane fade {% if active_tab == 'results' %}show active{% endif %}" id="tab-results"
                 role="tabpanel" aria-labelledby="results-tab" tabindex="0">
                {% if summary.analysis_available %}
                    <form method="get" class="row g-2 align-items-end mb-3">
                        <input type="hidden" name="tab" value="results">
                        <div class="col-6 col-md-3">
                            <label class="form-label small text-muted" for="result-status">状态</label>
                            <select name="result_status" id="result-status" class="form-select form-select-sm">
                                {% for value, label in status_options %}
                                    <option value="{{ value }}" {% if result_status == value %}selected{% endif %}>{{ label }}</option>
                                {% endfor %}
                            </select>
                        </div>
                        <div class="col-6 col-md-4">
                            <label class="form-label small text-muted" for="result-q">用例名称</label>
                            <input type="text" name="result_q" id="result-q" class="form-control form-control-sm"
                                   placeholder="按用例名称搜索" value="{{ result_q }}">
                        </div>
                        <div class="col-12 col-md-auto d-flex gap-2">
                            <button type="submit" class="btn btn-sm btn-primary">筛选</button>
                            <a href="{% url 'test_report_detail' report.pk %}?tab=results"
                               class="btn btn-sm btn-outline-secondary">重置</a>
                        </div>
                    </form>

                    {% if result_page.object_list %}
                        <div class="card border-0 report-table-card">
                            <div class="card-body p-0">
                                <div class="table-responsive">
                                    <table class="table table-hover align-middle mb-0 report-table">
                                        <thead>
                                        <tr>
                                            <th>#</th>
                                            <th>用例名称</th>
                                            <th>方法</th>
                                            <th>URL</th>
                                            {% if report.report_type == 'test_suite_run' %}
                                                <th>所属运行</th>
                                            {% endif %}
                                            <th>状态</th>
                                            <th>状态码</th>
                                            <th class="text-end">耗时</th>
                                            <th>错误摘要</th>
                                        </tr>
                                        </thead>
                                        <tbody>
                                        {% for result in result_page %}
                                            <tr>
                                                <td class="text-muted">{{ result_page.start_index|add:forloop.counter0 }}</td>
                                                <td class="text-truncate report-cell-name"
                                                    title="{{ result.test_case.name }}">{{ result.test_case.name }}</td>
                                                <td><span class="badge bg-light text-dark border">{{ result.test_case.request_method }}</span></td>
                                                <td class="text-truncate report-cell-url"
                                                    title="{{ result.test_case.request_url }}">{{ result.test_case.request_url }}</td>
                                                {% if report.report_type == 'test_suite_run' %}
                                                    <td class="text-truncate report-cell-name"
                                                        title="{{ result.test_run.name }}">{{ result.test_run.name }}</td>
                                                {% endif %}
                                                <td>
                                                    <span class="badge report-status-badge report-status-{{ result.status }}">{{ summary.status_labels|get_item:result.status }}</span>
                                                </td>
                                                <td>{{ result.response_status_code|default:'—' }}</td>
                                                <td class="text-end text-nowrap">
                                                    {% if result.response_time is not None %}{{ result.response_time|floatformat:2 }} ms{% else %}—{% endif %}
                                                </td>
                                                <td class="text-truncate report-cell-error"
                                                    title="{{ result.error_message }}">{{ result.error_message|default:'—'|truncatechars:60 }}</td>
                                            </tr>
                                        {% endfor %}
                                        </tbody>
                                    </table>
                                </div>
                                {% if result_page.has_other_pages %}
                                    <nav class="d-flex flex-wrap justify-content-between align-items-center gap-2 p-3"
                                         aria-label="用例明细分页">
                                        <span class="text-muted small">显示 {{ result_page.start_index }}–{{ result_page.end_index }}，共 {{ result_page.paginator.count }} 条</span>
                                        <ul class="pagination pagination-sm mb-0">
                                            <li class="page-item {% if not result_page.has_previous %}disabled{% endif %}">
                                                <a class="page-link"
                                                   href="{% if result_page.has_previous %}?{% for key, value in request.GET.items %}{% if key != 'page' %}{{ key }}={{ value|urlencode }}&{% endif %}{% endfor %}page={{ result_page.previous_page_number }}{% else %}#{% endif %}">上一页</a>
                                            </li>
                                            <li class="page-item disabled">
                                                <span class="page-link">{{ result_page.number }} / {{ result_page.paginator.num_pages }}</span>
                                            </li>
                                            <li class="page-item {% if not result_page.has_next %}disabled{% endif %}">
                                                <a class="page-link"
                                                   href="{% if result_page.has_next %}?{% for key, value in request.GET.items %}{% if key != 'page' %}{{ key }}={{ value|urlencode }}&{% endif %}{% endfor %}page={{ result_page.next_page_number }}{% else %}#{% endif %}">下一页</a>
                                            </li>
                                        </ul>
                                    </nav>
                                {% endif %}
                            </div>
                        </div>
                    {% else %}
                        <div class="text-center py-5 text-muted">
                            <i class="bi bi-inbox display-6"></i>
                            <p class="mt-3 mb-0">没有符合筛选条件的用例结果。</p>
                        </div>
                    {% endif %}
                {% else %}
                    <div class="alert alert-warning mb-0">关联的测试运行已不存在，无法展示用例明细。</div>
                {% endif %}
            </div>

            <div class="tab-pane fade {% if active_tab == 'raw' %}show active{% endif %}" id="tab-raw"
                 role="tabpanel" aria-labelledby="raw-tab" tabindex="0">
                <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
                    <div class="text-muted small">
                        格式：{{ report.get_report_format_display }} · 内容长度：{{ content_length }} 字符
                    </div>
                    {% if report.report_format == 'json' %}
                        <button type="button" class="btn btn-sm btn-outline-secondary" id="copy-raw-btn">复制内容</button>
                    {% endif %}
                </div>

                {% if report.report_format == 'html' and report_content %}
                    <iframe class="report-raw-frame" title="原始 HTML 报告" sandbox="allow-scripts"
                            srcdoc="{{ report_content }}"></iframe>
                {% elif report.report_format == 'pdf' %}
                    {% if pdf_url %}
                        <iframe class="report-raw-frame" title="PDF 报告" src="{{ pdf_url }}"></iframe>
                    {% else %}
                        <div class="alert alert-warning mb-0">PDF 文件缺失，无法预览或下载。</div>
                    {% endif %}
                {% else %}
                    <pre class="report-code" id="report-raw-content">{{ report_content|default:'' }}</pre>
                {% endif %}
            </div>
        </div>
    </div>

    {{ summary.status_chart|json_script:"report-status-chart-data" }}
    {{ summary.code_chart|json_script:"report-code-chart-data" }}
{% endblock %}

{% block extra_js %}
    <script>
        (function () {
            function readChartData(id) {
                var node = document.getElementById(id);
                if (!node) return null;
                try {
                    return JSON.parse(node.textContent);
                } catch (e) {
                    return null;
                }
            }

            function showChartFallback() {
                document.querySelectorAll('.report-chart canvas').forEach(function (canvas) {
                    var wrapper = canvas.parentElement;
                    if (!wrapper) return;
                    canvas.remove();
                    var hint = document.createElement('div');
                    hint.className = 'report-chart-empty';
                    hint.textContent = '图表库加载失败，请刷新页面';
                    wrapper.appendChild(hint);
                });
            }

            function initReportPage() {
                if (typeof Chart === 'undefined') {
                    showChartFallback();
                    return;
                }

                var statusData = readChartData('report-status-chart-data');
                var codeData = readChartData('report-code-chart-data');
                var statusCanvas = document.getElementById('report-status-chart');
                if (statusCanvas && statusData && statusData.values.some(function (value) { return value > 0; })) {
                    new Chart(statusCanvas, {
                        type: 'doughnut',
                        data: {
                            labels: statusData.labels,
                            datasets: [{
                                data: statusData.values,
                                backgroundColor: ['#198754', '#dc3545', '#fd7e14', '#6c757d'],
                                borderWidth: 0
                            }]
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: {legend: {position: 'bottom'}}
                        }
                    });
                }

                var codeCanvas = document.getElementById('report-code-chart');
                if (codeCanvas && codeData && codeData.values.length) {
                    new Chart(codeCanvas, {
                        type: 'bar',
                        data: {
                            labels: codeData.labels,
                            datasets: [{
                                label: '次数',
                                data: codeData.values,
                                backgroundColor: '#0d6efd',
                                borderRadius: 4
                            }]
                        },
                        options: {
                            indexAxis: 'y',
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: {legend: {display: false}},
                            scales: {
                                x: {beginAtZero: true, ticks: {precision: 0}}
                            }
                        }
                    });
                }

                var copyBtn = document.getElementById('copy-raw-btn');
                if (copyBtn) {
                    copyBtn.addEventListener('click', function () {
                        var content = document.getElementById('report-raw-content');
                        if (!content || !navigator.clipboard) return;
                        navigator.clipboard.writeText(content.textContent).then(function () {
                            copyBtn.textContent = '已复制';
                            setTimeout(function () {
                                copyBtn.textContent = '复制内容';
                            }, 1500);
                        });
                    });
                }
            }

            if (document.readyState === 'loading') {
                document.addEventListener('DOMContentLoaded', initReportPage);
            } else {
                initReportPage();
            }
        })();
    </script>
{% endblock %}
```

- [ ] **Step 2: 运行详情测试**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.ReportDetailTests -v 1
```

Expected: `OK`，6 个测试全部通过。

---

### Task 6: 真实下载（TDD）

**Files:**
- Modify: `test_manager/views/views.py`（新增 `test_report_download` 与 `_build_results_workbook`）
- Modify: `EasyTesting/urls.py:137-143`
- Modify: `test_manager/tests/test_report_views.py`（追加测试类）

- [ ] **Step 1: 追加失败测试**

在 `test_manager/tests/test_report_views.py` 末尾追加：

```python
class ReportDownloadTests(ReportViewTestBase):
    def test_login_required(self):
        self.client.logout()

        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'html'])
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)

    def test_download_html(self):
        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'html'])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/html; charset=utf-8')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(b''.join(response.streaming_content), b'<html></html>')

    def test_download_json(self):
        report = self.make_report(self.run, name='JSON 报告', report_format='json')
        report.content = '{"total": 2}'
        report.save(update_fields=['content'])

        response = self.client.get(
            reverse('test_report_download', args=[report.pk, 'json'])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json; charset=utf-8')
        self.assertEqual(b''.join(response.streaming_content), b'{"total": 2}')

    def test_download_xlsx(self):
        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'xlsx'])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        workbook = load_workbook(BytesIO(b''.join(response.streaming_content)))
        sheet = workbook.active
        self.assertEqual(sheet.cell(row=1, column=2).value, '用例名称')
        self.assertEqual(sheet.max_row, 3)
        self.assertEqual(sheet.cell(row=2, column=2).value, '登录接口')

    def test_download_pdf_requires_file(self):
        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'pdf'])
        )

        self.assertEqual(response.status_code, 404)

    def test_download_existing_pdf(self):
        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                self.report.report_format = 'pdf'
                self.report.pdf_file.save(
                    'report.pdf',
                    SimpleUploadedFile('report.pdf', b'%PDF-1.4 test', content_type='application/pdf'),
                    save=True,
                )

                response = self.client.get(
                    reverse('test_report_download', args=[self.report.pk, 'pdf'])
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response['Content-Type'], 'application/pdf')
                self.assertEqual(b''.join(response.streaming_content), b'%PDF-1.4 test')

    def test_unknown_format_returns_404(self):
        response = self.client.get(
            reverse('test_report_download', args=[self.report.pk, 'csv'])
        )

        self.assertEqual(response.status_code, 404)
```

在文件顶部导入区补充：

```python
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.ReportDownloadTests -v 1
```

Expected: FAIL / ERROR，`NoReverseMatch: 'test_report_download'`。

- [ ] **Step 3: 新增下载视图**

在 `test_report_delete` 之后、`_generate_pdf_from_html` 之前加入：

```python
def _build_results_workbook(report, results_qs):
    """把报告关联的用例结果导出为 openpyxl 工作簿。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '用例明细'

    headers = ['序号', '用例名称', '请求方法', '请求URL', '状态', '状态码', '响应时间(ms)', '错误摘要']
    if report.report_type == 'test_suite_run':
        headers.insert(4, '所属运行')
    sheet.append(headers)

    header_fill = PatternFill(start_color='2F5496', end_color='2F5496', fill_type='solid')
    for cell in sheet[1]:
        cell.font = Font(color='FFFFFF', bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')

    status_labels = {'passed': '通过', 'failed': '失败', 'error': '错误', 'skipped': '跳过'}
    for index, result in enumerate(results_qs.order_by('id'), start=1):
        row = [
            index,
            result.test_case.name,
            result.test_case.request_method,
            result.test_case.request_url,
            status_labels.get(result.status, result.status),
            result.response_status_code,
            result.response_time,
            result.error_message or '',
        ]
        if report.report_type == 'test_suite_run':
            row.insert(4, result.test_run.name)
        sheet.append(row)

    widths = [8, 28, 10, 40, 10, 10, 14, 40]
    if report.report_type == 'test_suite_run':
        widths.insert(4, 22)
    for column_index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(column_index)].width = width
    sheet.freeze_panes = 'A2'
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)

    return workbook


@login_required
def test_report_download(request, pk, fmt):
    """下载报告原文或导出用例明细。"""
    report = get_object_or_404(
        TestReport.objects.select_related('project', 'test_run', 'test_suite_run'),
        pk=pk,
    )
    fmt = (fmt or '').lower()

    if fmt in ('html', 'json'):
        if report.report_format != fmt or not report.content:
            raise Http404('报告内容不存在')
        content_type = (
            'text/html; charset=utf-8' if fmt == 'html'
            else 'application/json; charset=utf-8'
        )
        return FileResponse(
            io.BytesIO(report.content.encode('utf-8')),
            as_attachment=True,
            filename=f'{report.name}.{fmt}',
            content_type=content_type,
        )

    if fmt == 'pdf':
        if not report.pdf_file:
            raise Http404('PDF 文件不存在')
        return FileResponse(
            report.pdf_file.open('rb'),
            as_attachment=True,
            filename=f'{report.name}.pdf',
            content_type='application/pdf',
        )

    if fmt == 'xlsx':
        if not (report.test_run_id or report.test_suite_run_id):
            raise Http404('报告未关联测试运行')
        workbook = _build_results_workbook(report, report_results_queryset(report))
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return FileResponse(
            buffer,
            as_attachment=True,
            filename=f'{report.name}.xlsx',
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    raise Http404('未知下载格式')
```

在 `EasyTesting/urls.py` 的报告路由区加入：

```python
    path('reports/<int:pk>/download/<str:fmt>/', views.test_report_download, name='test_report_download'),
```

- [ ] **Step 4: 运行下载测试**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.ReportDownloadTests -v 1
```

Expected: `OK`，7 个测试全部通过。

---

### Task 7: 移除 `is_public` 承诺与死模板

**Files:**
- Modify: `test_manager/forms.py:373-377`
- Modify: `test_manager/views/views.py:1670,1725`
- Modify: `templates/test_manager/generate_test_report.html:61-71,94`
- Delete: `templates/test_manager/partials/report_nav_item.html`
- Delete: `templates/test_manager/partials/report_dashboard_card.html`
- Delete: `templates/test_manager/partials/project_reports_tab.html`
- Test: `test_manager/tests/test_report_views.py`

- [ ] **Step 1: 写失败测试**

在 `test_manager/tests/test_report_views.py` 末尾追加：

```python
class GenerateReportFormTests(TestCase):
    def test_form_has_no_public_field(self):
        from test_manager.forms import GenerateReportForm

        form = GenerateReportForm()

        self.assertNotIn('is_public', form.fields)
```

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.GenerateReportFormTests -v 1
```

Expected: FAIL，`'is_public' unexpectedly found in ...`。

- [ ] **Step 2: 移除表单字段与读取**

`test_manager/forms.py` 的 `GenerateReportForm` 删除这一行：

```python
    is_public = forms.BooleanField(required=False, initial=False)
```

`test_manager/views/views.py` 删除两处：

```python
                is_public=form.cleaned_data['is_public'],
```

（分别位于 `generate_test_run_report` 与 `generate_test_suite_run_report` 的 `TestReport(...)` 构造中。）

`templates/test_manager/generate_test_report.html` 删除：

```html
                <div class="mb-3 form-check">
                    {{ form.is_public }}
                    <label class="form-check-label" for="{{ form.is_public.id_for_label }}">
                        公开报告（无需登录即可查看）
                    </label>
                    {% if form.is_public.errors %}
                    <div class="invalid-feedback d-block">
                        {{ form.is_public.errors }}
                    </div>
                    {% endif %}
                </div>
```

以及 JS 中的：

```javascript
        document.getElementById('id_is_public').classList.add('form-check-input');
```

- [ ] **Step 3: 删除死模板**

Run:

```bash
rm templates/test_manager/partials/report_nav_item.html \
   templates/test_manager/partials/report_dashboard_card.html \
   templates/test_manager/partials/project_reports_tab.html
```

- [ ] **Step 4: 运行表单测试**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_report_views.GenerateReportFormTests -v 1
```

Expected: `OK`。

---

### Task 8: 回归、浏览器验收与 AQG 检查

**Files:**
- Modify: `.aqg/code-construction/test-report-redesign.md`（补全真实结果）
- No production code changes

- [ ] **Step 1: 运行报告相关全量测试**

Run:

```bash
venv/Scripts/python.exe manage.py test \
  test_manager.tests.test_report_analysis \
  test_manager.tests.test_report_views \
  test_manager.tests.test_dashboard \
  test_manager.tests.test_pagination -v 1
```

Expected: `OK`，0 failed，0 error。

- [ ] **Step 2: 运行 test_manager 全量回归**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager -v 1
```

Expected: 无新增 failed/error；若出现与报告无关的既有失败，记录到台账 `skipped_checks` 并说明原因。

- [ ] **Step 3: Django 系统检查**

Run:

```bash
venv/Scripts/python.exe manage.py check
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 4: 启动开发服务器**

Run（后台）：

```bash
venv/Scripts/python.exe manage.py runserver 127.0.0.1:8010
```

Expected: `Starting development server at http://127.0.0.1:8010/`。

- [ ] **Step 5: 准备浏览器验收账号**

Run:

```bash
venv/Scripts/python.exe manage.py shell -c "from django.contrib.auth.models import User; u,_=User.objects.get_or_create(username='report_verify'); u.set_password('report-verify-123'); u.is_staff=True; u.save(); print(u.pk)"
```

Expected: 输出用户 id。

- [ ] **Step 6: Playwright 验收脚本**

创建临时文件 `tmp_verify_reports.py`：

```python
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:8010'
OUTPUT = Path('docs/superpowers/evidence/2026-11-10-report')
OUTPUT.mkdir(parents=True, exist_ok=True)


def assert_no_horizontal_overflow(page, label):
    overflow = page.evaluate(
        'document.documentElement.scrollWidth - document.documentElement.clientWidth'
    )
    assert overflow <= 1, f'{label}: 横向溢出 {overflow}px'


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={'width': 1280, 'height': 900})
    console_errors = []
    page.on(
        'console',
        lambda msg: console_errors.append(msg.text)
        if msg.type == 'error' and 'favicon' not in msg.text.lower()
        else None,
    )

    page.goto(f'{BASE}/login/')
    page.fill('input[name="username"]', 'report_verify')
    page.fill('input[name="password"]', 'report-verify-123')
    page.click('button[type="submit"]')
    page.wait_for_load_state('networkidle')

    page.goto(f'{BASE}/reports/')
    page.wait_for_load_state('networkidle')
    assert_no_horizontal_overflow(page, '列表 1280')
    page.screenshot(path=str(OUTPUT / 'list-1280.png'), full_page=True)

    page.set_viewport_size({'width': 375, 'height': 812})
    page.reload()
    page.wait_for_load_state('networkidle')
    assert_no_horizontal_overflow(page, '列表 375')
    page.screenshot(path=str(OUTPUT / 'list-375.png'), full_page=True)

    page.set_viewport_size({'width': 1280, 'height': 900})
    page.goto(f'{BASE}/reports/')
    page.click('table.report-table tbody tr a.fw-semibold')
    page.wait_for_load_state('networkidle')
    assert page.locator('#report-status-chart').count() in (0, 1)
    assert_no_horizontal_overflow(page, '详情 1280')
    page.screenshot(path=str(OUTPUT / 'detail-overview-1280.png'), full_page=True)

    page.click('#results-tab')
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUTPUT / 'detail-results-1280.png'), full_page=True)

    page.click('#raw-tab')
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUTPUT / 'detail-raw-1280.png'), full_page=True)

    page.set_viewport_size({'width': 375, 'height': 812})
    page.click('#overview-tab')
    page.wait_for_timeout(300)
    assert_no_horizontal_overflow(page, '详情 375')
    page.screenshot(path=str(OUTPUT / 'detail-overview-375.png'), full_page=True)

    assert not console_errors, f'控制台错误: {console_errors}'
    browser.close()

print('browser verification passed')
```

Run:

```bash
venv/Scripts/python.exe tmp_verify_reports.py
```

Expected: 输出 `browser verification passed`，`docs/superpowers/evidence/2026-11-10-report/` 下生成 6 张截图。

- [ ] **Step 7: 清理临时账号与脚本**

Run:

```bash
venv/Scripts/python.exe manage.py shell -c "from django.contrib.auth.models import User; User.objects.filter(username='report_verify').delete()"
rm -f tmp_verify_reports.py
```

Expected: 无输出（账号删除），脚本文件不存在。

- [ ] **Step 8: 运行 AQG 构建检查**

使用临时索引，避免影响工作区中用户未提交的改动：

```bash
export AQG_ROOT="C:/Users/Yafex/.deeppattern/agent-quality-gates"
export AQG_AGENT=claude
export AQG_NO_UPDATE_CHECK=1
export GIT_INDEX_FILE="$(pwd)/.aqg/tmp-report-index"
rm -f "$GIT_INDEX_FILE"
git read-tree HEAD
git add test_manager/utils/report_analysis.py \
  test_manager/tests/test_report_analysis.py \
  test_manager/tests/test_report_views.py \
  test_manager/views/views.py \
  EasyTesting/urls.py \
  test_manager/forms.py \
  templates/test_manager/test_report_list.html \
  templates/test_manager/test_report_detail.html \
  templates/test_manager/generate_test_report.html \
  static/css/system-theme.css
git add -u templates/test_manager/partials/report_nav_item.html \
  templates/test_manager/partials/report_dashboard_card.html \
  templates/test_manager/partials/project_reports_tab.html
venv/Scripts/python.exe "$AQG_ROOT/skills/aqg-code-construction/scripts/aqg_construction_check.py" --mode staged --ledger .aqg/code-construction/test-report-redesign.md
```

Expected: `decision: PASS`。若报 `ledger missing`，先执行：

```bash
mkdir -p .aqg/code-construction
ln -sf code-construction/test-report-redesign.md .aqg/current_ledger.md
```

清理临时索引：

```bash
unset GIT_INDEX_FILE
rm -f .aqg/tmp-report-index
```

- [ ] **Step 9: 补全台账并复核**

把 `.aqg/code-construction/test-report-redesign.md` 中 Step 2/5/6 的占位描述替换为真实结果：

- Step 2：记录 `test_report_analysis` 与 `test_report_views` 的 RED 失败信息、GREEN 通过数量。
- Step 5：记录测试命令、`manage.py check` 输出、Playwright 截图路径。
- Step 6：记录自审结论与遗留风险（如有）。

再次运行 Step 8 的检查命令（编辑台账后先重建硬链接：`ln -sf code-construction/test-report-redesign.md .aqg/current_ledger.md`），Expected: `PASS`。

- [ ] **Step 10: 最终核对（不提交）**

Run:

```bash
git status --short
```

Expected: 只出现本计划涉及的文件变更和用户原有未提交工作；**不要执行 `git add`（真实索引）/`git commit`/`git push`**。

---

## 计划自检

- 规格覆盖：列表汇总/筛选/排序（Task 2-3）、详情 KPI/图表/明细/原文（Task 4-5）、真实下载（Task 6）、移除假公开与死模板（Task 7）、回归与浏览器验收（Task 8）。
- 类型一致性：`report_summary` 返回 `pass_rate`、`pass_rate_display`、`duration_display`、`status_labels`、`status_chart`、`code_chart`，详情模板只使用这些键；列表模板只使用注解后的 `total_results`、`failed_results`、`pass_rate` 与视图附加的 `pass_rate_percent`、`duration_display`。
- 无 Git 写操作：所有任务均不要求提交；Task 8 的临时索引只用于 AQG 检查，并在结束后删除。

