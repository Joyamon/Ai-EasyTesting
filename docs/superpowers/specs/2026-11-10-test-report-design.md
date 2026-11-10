# 测试报告优化设计

**日期：** 2026-11-10
**状态：** 已确认，待实现
**范围：** 报告列表页与详情页的视觉/信息架构重做、单报告深度分析、列表汇总筛选排序

---

## 1. 背景与现状

报告模块已有完整链路：从测试运行生成 HTML/JSON/PDF 报告，列表可筛选项目与关键词，详情页可查看内容、打印、复制、下载原始内容。当前主要问题：

- 详情页是一套独立的玻璃拟态视觉，与新版仪表盘、侧边栏的设计语言不一致；模板内嵌约 1000 行 CSS/JS，维护成本高。
- 详情页的结构化展示分支只识别旧版 `Single run:` HTML，新报告实际落在 iframe 预览分支，信息层级不可控。
- 「导出 PDF / Excel / JSON」三个入口只弹出「开发中」，是假功能。
- 列表页只有项目与关键词筛选，没有汇总指标、类型/格式/日期筛选与排序，无法快速判断哪些报告失败。
- PDF 报告在概览卡中被标成「纯文本」；「文件大小」实际是字符数。
- 未引用的报告局部模板：`report_nav_item.html`、`report_dashboard_card.html`、`project_reports_tab.html`。

数据现状（开发库）：14 份报告全部为 `test_run` 类型；11 份 HTML、1 份 JSON、2 份 PDF；无套件报告、无关联运行缺失的报告；104 条测试结果分布于 153 次运行。

## 2. 目标与非目标

### 目标

1. 列表页与详情页统一到仪表盘的设计语言，重排信息层级。
2. 详情页提供单报告深度分析：状态分布、状态码分布、失败用例、最慢用例。
3. 列表页提供跨全部筛选结果的汇总指标，以及项目/类型/格式/日期筛选与排序。
4. 移除详情页假导出入口，改为真实下载能力。
5. 保留原始内容（HTML/JSON/PDF）的保真查看能力，兼容历史报告。

### 非目标

- 跨报告趋势视图。
- 两份报告并排对比。
- UI 测试运行报告（`UITestRun` / `UITestResult`）。
- 定时任务自动生成报告、邮件发送、公开分享链接。
- 套件报告的新增入口（现有生成路由保留，但本期不新增 UI 入口）。
- 重构 `test_manager/templatetags/custom_filters.py` 中的 `extract_*` 过滤器（有独立脚本 `test_extract.py`，本期不动）。

## 3. 信息架构

### 3.1 报告列表页

路由不变：`/reports/` → `test_report_list`。

自上而下：

1. **页头**：标题「测试报告」+ 一句说明。不放置无法脱离运行上下文的「生成报告」按钮。
2. **汇总指标条**（4 项，随筛选条件变化）：
   - 报告总数
   - 平均通过率（筛选后各报告通过率的等权平均）
   - 近 7 天有失败的报告数
   - 覆盖项目数
3. **筛选栏**：
   - 项目下拉（复用现有项目数据）
   - 报告类型：全部 / 单个测试运行 / 测试套件运行 / 自定义
   - 报告格式：全部 / HTML / PDF / JSON
   - 生成日期范围：开始日期、结束日期
   - 关键词：名称或描述
   - 「筛选」「重置」按钮
4. **排序**：生成时间（新→旧，默认）、生成时间（旧→新）、名称（A→Z）、通过率（高→低）、通过率（低→高）。
5. **表格列**：
   - 报告名称（第二行显示描述摘要，超长截断）
   - 项目
   - 类型徽章
   - 通过率（百分比 + 细进度条；无数据时显示「—」）
   - 用例数
   - 耗时
   - 格式
   - 生成时间
   - 操作：查看、删除
6. **状态表达**：通过率单元格旁用徽章显示「全部通过 / 有失败 / 无数据」，颜色不能作为唯一信息载体。
7. **分页**：每页 10 条；所有筛选、排序参数写入分页链接。
8. **空状态**：无报告时提示从「测试运行」列表生成报告，并提供跳转链接。

### 3.2 报告详情页

路由不变：`/reports/<pk>/` → `test_report_detail`。

1. **页头**：返回列表、报告标题、元信息（项目 · 类型 · 格式 · 生成人 · 生成时间）；操作区为「下载」下拉、「打印」、「删除」。
2. **下载下拉**（全部为真实功能）：
   - 下载 HTML（仅 HTML 报告）
   - 下载 JSON（仅 JSON 报告）
   - 下载 PDF（仅存在 `pdf_file` 时显示）
   - 导出用例明细 Excel（关联运行存在时显示）
3. **KPI 指标条**：通过率、总用例、通过、失败、错误、跳过、耗时。
4. **页签**：
   - **概览**
     - 状态分布环形图（通过/失败/错误/跳过）。
     - 状态码分布横向条形图（出现次数前 8 的状态码 + 「无响应」）。
     - 「失败用例」表格：最多 10 条，列为例用名称、状态、状态码、耗时、错误摘要。
     - 「最慢用例」表格：按响应时间降序 Top 10，列为例用名称、状态、状态码、耗时。
   - **用例明细**
     - 状态筛选（全部/通过/失败/错误/跳过）+ 关键词搜索（用例名称）。
     - 分页表格，每页 20 条：序号、用例名称、方法、URL、状态、状态码、耗时、错误摘要。
     - 套件报告额外显示「所属运行」列。
   - **原始内容**
     - HTML：保留 `iframe srcdoc` + `sandbox="allow-scripts"` 预览。
     - PDF：保留 `pdf_file` 的 iframe 预览；无文件时显示提示。
     - JSON：保留格式化展示与复制。
     - 其他/纯文本：保留文本查看器。
5. **降级**：关联运行被删除时，概览与用例明细显示空状态并引导到「原始内容」；列表通过率显示「—」，不报错。
6. **响应式**：≤768px 时 KPI 指标条两列、图表单列、表格横向滚动、页签可横向滚动。

## 4. 指标口径

| 指标 | 口径 |
| --- | --- |
| 通过率 | `passed / 总结果数`；跳过计入总数，与 `_report_result_stats` 现有算法一致；总数为 0 时返回 `None`，界面显示「—」 |
| 平均通过率 | 筛选后所有 `总结果数 > 0` 的报告通过率的等权平均 |
| 近 7 天有失败的报告 | `created_at >= now - 7 天` 且关联结果中存在 `failed` 或 `error` 的报告数 |
| 覆盖项目数 | 筛选后报告涉及的 `project_id` 去重数 |
| 用例数 | 报告关联运行的结果总数；套件报告为所有子运行结果总数 |
| 耗时 | 单个测试运行取 `TestRun.duration`；套件报告取 `TestSuiteRun.duration`；缺失时显示「—」 |
| 状态分布 | 按 `TestResult.status` 分组计数，固定顺序：passed / failed / error / skipped |
| 状态码分布 | `response_status_code` 非空结果按状态码分组计数，取前 8；空值单独计为「无响应」 |
| 失败用例 | `status in (failed, error)`，按 `response_time` 降序，最多 10 条；无耗时的排在最后 |
| 最慢用例 | `response_time` 非空，按降序取 10 条 |

## 5. 数据与后端设计

### 5.1 新增模块 `test_manager/utils/report_analysis.py`

只读、无数据库迁移、无缓存。公开函数：

```python
def report_results_queryset(report):
    """返回报告关联的 TestResult 查询集，select_related('test_case', 'test_run')。
    test_run 报告按 test_run 过滤；test_suite_run 报告按 test_run__test_suite_run 过滤；
    无关联运行时返回 TestResult.objects.none()。
    """

def report_summary(report, results_qs):
    """返回单报告分析字典：status_counts、total、pass_rate、duration、
    status_codes、failures、slowest、analysis_available。"""

def annotate_report_metrics(queryset):
    """为报告查询集注解 total_results、passed_results、failed_results、pass_rate。"""

def report_list_summary(queryset):
    """返回列表页 4 项汇总：total_reports、average_pass_rate、
    recent_failed_reports、covered_projects。"""
```

实现约束：

- 计数、状态码、最慢、失败均用数据库聚合与 `LIMIT`，不把全部结果加载进 Python。
- 套件报告通过 `test_run__test_suite_run` 聚合子运行；`test_run` 与 `test_suite_run` 均为空时返回空查询集。
- `pass_rate` 用 `ExpressionWrapper(passed * 1.0 / NullIf(total, 0))` 计算，避免除零。
- 列表注解对 `test_run` 与 `test_suite_run` 各构造一个 `Subquery`，再用 `Case/When` 按 `report_type` 选择，`Coalesce` 兜底为 0。
- 不作模型字段变更；不新增迁移。

### 5.2 视图改造 `test_manager/views/views.py`

**`test_report_list`**

1. 基础查询：`TestReport.objects.select_related('project', 'test_run', 'test_suite_run', 'created_by')`。
2. 筛选参数：`project`、`report_type`、`report_format`、`date_from`、`date_to`、`q`。日期按 `created_at__date` 比较；非法日期忽略并保留原输入。
3. 排序参数：`sort`，白名单映射到 `created_at`、`-created_at`、`name`、`pass_rate`、`-pass_rate`；通过率空值使用 `nulls_last()`。
4. 先对筛选后的查询集调用 `annotate_report_metrics`，再计算 `report_list_summary`，最后分页。
5. 上下文增加：`summary`、筛选与排序的当前值、`sort_options`。

**`test_report_detail`**

1. 使用 `report_results_queryset(report)` 构造结果集。
2. `report_summary(report, results_qs)` 计算 KPI、图表数据、失败与最慢列表。
3. 用例明细页签：在同一结果集上应用 `status` 与 `q` 筛选，`order_by('id')` 后分页 20 条。
4. 图表数据通过 `json_script` 输出，禁止把用户数据直接拼进 JS 字符串。
5. 继续提供 `report_content`（HTML 原文/格式化 JSON）与 `pdf_url` 给「原始内容」页签。

**新增下载视图** `reports/<pk>/download/<str:fmt>/`，名称 `test_report_download`：

- `html` / `json`：返回存储内容，`Content-Disposition: attachment`，文件名使用 ASCII 安全名 + UTF-8 `filename*`。
- `pdf`：仅当 `report.pdf_file` 存在时返回 `FileResponse`；否则 404。
- `xlsx`：用 openpyxl 将关联结果导出为工作簿（列见 §3.2），关联运行缺失时 404。
- 全部 `@login_required`；未知格式 404。

### 5.3 模板

- **重写** `templates/test_manager/test_report_list.html`：使用仪表盘的卡片、徽章、表格与按钮类；不引入新前端依赖。
- **重写** `templates/test_manager/test_report_detail.html`：移除内嵌的玻璃拟态 CSS、旧结构化分支、假导出模态框与相关 JS；保留打印、原始内容查看、复制 JSON/文本。图表使用全局已加载的 Chart.js 3.7.1，未加载时显示文字降级提示。
- **删除死模板**：`templates/test_manager/partials/report_nav_item.html`、`report_dashboard_card.html`、`project_reports_tab.html`（已确认全站无引用）。
- **生成表单** `templates/test_manager/generate_test_report.html`：移除「公开报告」勾选，避免承诺不生效的能力。

### 5.4 表单与生成视图

- `GenerateReportForm` 移除 `is_public` 字段。
- `generate_test_run_report` 与 `generate_test_suite_run_report` 删除对 `form.cleaned_data['is_public']` 的读取；`TestReport.is_public` 模型字段保留（历史数据与 admin 仍可使用）。
- 生成页文案保持，仅去掉公开勾选。

### 5.5 顺带修复

- 详情页格式标识统一使用 `report.get_report_format_display()`，PDF 不再显示为「纯文本」。
- 「文件大小」改为「内容长度：N 字符」。
- 项目报告 tab 的参数名不一致问题随死模板删除一并消失。

## 6. 错误处理与降级

| 场景 | 行为 |
| --- | --- |
| 报告未关联运行（运行被删） | 分析可用标记为 False；概览/明细显示空状态；原始内容仍可查看；列表通过率显示「—」 |
| 运行存在但没有结果 | 总数为 0，通过率显示「—」，图表显示空状态 |
| `response_time` 或运行耗时缺失 | 耗时显示「—」；最慢用例跳过无耗时结果 |
| PDF 文件缺失 | 详情显示提示；下载 PDF 入口隐藏 |
| Chart.js 未加载 | 图表容器显示「图表库加载失败，请刷新页面」 |
| 非法日期/未知排序值 | 忽略该参数并使用默认值，不返回 500 |
| 下载格式未知 | 返回 404 |

## 7. 测试策略

### 7.1 单元测试 `test_manager/tests/test_report_analysis.py`

1. 单运行状态计数与通过率（含跳过计入总数）。
2. 总数为 0 时通过率返回 None。
3. 状态码分布只取前 8，并正确统计空状态码。
4. 最慢用例排序正确，无耗时结果不进入列表。
5. 失败用例只包含 failed/error，最多 10 条，耗时降序。
6. 套件报告跨子运行聚合结果。
7. 无关联运行时返回空结果且不抛异常。
8. 列表注解的 total/passed/failed/pass_rate 与逐条计算一致。

### 7.2 视图测试 `test_manager/tests/test_report_views.py`

1. 未登录访问列表、详情、下载均重定向到登录页。
2. 项目/类型/格式/日期/关键词筛选各自生效，组合筛选生效。
3. 汇总 4 项指标随筛选变化，计算口径正确。
4. 按通过率升降序排序正确，空通过率排在最后。
5. 列表分页保留筛选与排序参数。
6. 详情页渲染 KPI、三个页签、失败与最慢表格；数值与关联结果一致。
7. 用例明细状态筛选与关键词筛选生效，分页 20 条。
8. 孤儿报告详情返回 200，分析区显示空状态。
9. 下载 HTML/JSON/XLSX 的内容类型与内容正确；无 PDF 文件时下载 PDF 返回 404。
10. 未知下载格式返回 404。

### 7.3 回归与验收

- 运行 `test_manager` 全量测试，确认无新增失败。
- `manage.py check` 无错误。
- Playwright 在 1280×900 与 375×812 下验证列表、详情三个页签、筛选与排序、图表渲染、下载入口；保留截图作为证据。
- 按 AQG `path=plan` 建立台账，运行 construction checker 并通过。

## 8. 风险与权衡

| 风险 | 处理 |
| --- | --- |
| 实时计算与报告生成时快照可能不一致 | 结果表只追加不修改；原始内容页签保留生成时快照，作为最终凭证 |
| 大量结果导致详情页变慢 | 概览使用聚合 + LIMIT；用例明细数据库分页；列表使用注解而非逐条查询 |
| 列表通过率排序的跨类型注解复杂 | 先用 Subquery + Case/Coalesce 实现；测试覆盖单运行与套件两种类型 |
| 删除死模板可能影响未知引用 | 已全仓检索无引用；若模板测试失败则恢复并单独评估 |
| 移除 `is_public` 勾选改变现有表单 | 该能力从未生效；字段保留在模型中，后续做公开分享时再恢复 UI |

## 9. 验收标准

1. 列表页 4 项汇总指标随筛选实时变化，数值与详情页口径一致。
2. 列表的项目/类型/格式/日期/关键词筛选与 5 种排序全部生效，分页保留条件。
3. 详情页 KPI、状态分布、状态码分布、失败用例、最慢用例与关联运行数据一致。
4. 用例明细可筛选、可搜索、可分页；套件报告显示所属运行。
5. 原始 HTML/JSON/PDF 内容与改造前一致可查看。
6. 下载 HTML/JSON/PDF/Excel 均为真实文件；无对应数据时入口隐藏或返回 404。
7. 孤儿报告、空结果、无耗时等边界不出现 500。
8. 1280 与 375 宽度下无横向溢出、图表可见、页签可用。
