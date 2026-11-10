# 运行详情页 UI 结果页签 设计文档

日期：2026-11-10
状态：已获用户确认

## 背景与问题

- 单用例执行（API 和 UI）都会创建 `TestRun` 记录，两种运行都出现在 `/test-runs/` 运行列表里。
- 运行详情页（`test_run_detail`，`templates/test_manager/test_run_detail.html`）只查询并展示 `TestResult`（API 结果）。
- UI 用例的执行结果存在 `UITestResult`（`test_manager/model/ui_models.py`），单用例 UI 执行时通过 `test_run` 外键关联同一个 `TestRun`，但页面上 nowhere 展示——执行完一个 UI 用例后，在运行详情页看不到它的结果。

目标：在运行详情页以独立页签形式展示挂在该运行下的 UI 用例执行结果。

## 数据模型（只读，无变更）

- `UITestResult.test_run` → `TestRun`（nullable FK，related_name `ui_results`）。单用例 UI 执行（`execute_ui_test_case_async`）时写入。
- `UITestResult` 状态：`passed` / `failed` / `error`（无 `skipped`）。
- 字段用于展示：`test_case.name`、`status`、`steps_executed`、`steps_passed`、`steps_failed`、`duration`（秒）、`created_at`、`error_message`、`screenshots`、`step_details`、`video_path`。
- 已存在 UI 结果详情页：`ui_test_run_detail`（URL name `ui_test_run_detail`，路径 `ui-test-runs/<run_id>/`，按 `UITestResult.pk` 查找），模板 `test_manager/ui_test/ui_test_run_detail.html`，已展示步骤明细与截图。本设计复用它，不新建详情页。

## 设计

### 视图：`test_run_detail`（test_manager/views/views.py:890）

在现有逻辑之后追加：

1. UI 结果统计（一次 aggregate）：
   `ui_stats = UITestResult.objects.filter(test_run=test_run).aggregate(total, passed, failed, error)`，键名 `ui_total` / `ui_passed` / `ui_failed` / `ui_error`。
2. UI 结果列表：支持 `?ui_status=passed|failed|error` 筛选，复用 `paginate_queryset(request, queryset, per_page)`（与 API 结果共用 `per_page` 参数）。上下文键 `ui_results`（page_obj）。
3. 页签激活状态：
   - `tab = request.GET.get('tab', '')`；空值时默认规则——`total_tests > 0` → `api`；`total_tests == 0` 且 `ui_total > 0` → `ui`；否则 `api`。
   - 上下文键 `active_tab`（值为 `'api'` 或 `'ui'`）。

现有 API 结果的统计、筛选（`?status=`）、分页、上下文键全部保持不变。

### 模板：`test_run_detail.html`

仅改动右侧结果卡片（`col-lg-8` 内的「测试结果」卡片）：

1. 卡片标题区从「测试结果 + 过滤按钮」改为页签导航：
   - `API 结果 ({{ total_tests }})` — `?tab=api`
   - `UI 结果 ({{ ui_total }})` — `?tab=ui`
   - 链接保留现有 querystring 中的 `status` / `per_page` / `ui_status`（`pagination.html` 的分页链接与每页条数选择器已自动保留全部 GET 参数，无需改动），但**必须重置 `page=1`**——用户在 API 页签第 3 页时切到 UI 页签，不应继承页码。
2. **API 页签**（`active_tab == 'api'` 时显示）：现有表格、状态筛选按钮组、每页条数下拉、详情模态框、分页，内容全部原样保留。
3. **UI 页签**（`active_tab == 'ui'` 时显示）：
   - 状态筛选按钮组（全部/通过/失败/错误，计数来自 ui_stats，链接带 `tab=ui&ui_status=...`）。
   - 表格列：用例名（链接 `test_case_detail`）/ 状态徽标（通过/失败/错误）/ 步骤（`{{ steps_passed }}/{{ steps_executed }}`）/ 耗时（`duration` 秒，保留 2 位）/ 执行时间（`created_at`）/ 操作（「详情」链接 → `{% url 'ui_test_run_detail' run_id=result.pk %}`）。
   - 空数据：空状态文案「该运行没有 UI 用例执行结果」。
   - 分页复用 `pagination.html`，链接保留 `tab=ui` 与 `ui_status`。
4. 左侧「运行信息」「统计概览」卡片不动；统计概览仍只反映 API 结果（口径不混淆）。
5. 「运行中」自动刷新提示块不动（刷新后按当前 querystring 恢复页签）。

### URL 与路由

无变更，无新增 URL。

### 不做的事（YAGNI）

- 不改运行列表页（`/test-runs/`）。
- 不把 UI 统计合并进左侧「统计概览」。
- 不改动 `ui_test_run_detail` 及其模板。
- 不支持 UI 结果的状态筛选以外的筛选（无环境/用例搜索）。

## 错误处理

- `UITestResult` 查询只读；运行无 UI 结果时 `ui_total == 0`，页签正常显示空状态。
- `ui_status` 非法值：ORM `filter(status=...)` 对无匹配值返回空集，无需额外校验。

## 测试（TDD，新增到 test_manager/tests/）

新增测试类 `TestRunDetailUIResultsTests`（独立测试文件，如 `test_run_detail_ui_results.py`，视现有测试组织而定）：

1. 运行有 UI 结果时，详情页 200，包含「UI 结果」页签与结果行（用例名、状态徽标）。
2. `?tab=ui` 时 UI 页签激活、`?tab=api` 时 API 页签激活。
3. 无 API 结果、有 UI 结果时默认激活 UI 页签。
4. 有 API 结果时默认激活 API 页签。
5. `?tab=ui&ui_status=failed` 只列出 failed 的 UI 结果。
6. 无 UI 结果时显示空状态文案，且不出现 UI 结果表格行。
7. `?tab=api` 时现有 API 筛选（`status=passed`）行为不变（回归保护，可与现有测试合并）。

测试数据：`TestRun` + `UITestResult`（`execution_source='web_single'`，`test_run` 指向该运行）。

## 验收

- 新增测试全部通过；`test_manager` 全量测试无新增失败。
- `manage.py check` 无错误。
- 真实浏览器验收：UI 单用例执行一次（或造数据），运行详情页 UI 页签可见结果行，「详情」跳转正常；无 UI 结果时页签为空状态；分页与筛选保持页签状态。
- AQG 台账更新 + checker 通过。
