# 仪表盘改版设计（运维驾驶舱 · 右栏常驻）

- 日期：2026-11-09
- 状态：已与用户确认，待实施
- 范围：`/dashboard/` 页面（`test_manager.views.views.dashboard` + `templates/test_manager/dashboard.html`）

## 1. 背景与目标

现有仪表盘是「五张卡片 + 增长趋势 + 最近运行 + 活动时间线 + 快捷操作」。视图已经计算了
`test_run_stats` 和 `test_result_stats`，但模板从未使用；页面还残留上线前的「诊断数据」调试块、
只转圈不刷新的按钮，以及和「最近运行」重复的活动时间线。

目标：把首屏变成回答「现在有没有问题」的运维驾驶舱，同时保留现有的增长趋势图。
统计主体为接口测试（`TestRun` / `TestResult`）；UI 自动化与定时任务以独立小卡展示，不混入通过率口径。

## 2. 范围

**做**

- 重排为「主区 8 列 + 右栏 4 列常驻」布局
- 四个 KPI：今日运行、近 7 天通过率、近 7 天失败用例、运行中/卡住
- 保留增长趋势图（周/月/年切换、导出图片），逻辑与配色不变
- 新增通过率趋势图（近 14 天，可切 7/30）
- 新增近 7 天运行状态环形图
- 最近失败用例列表（最多 5 条，含错误摘要）
- 右栏卡片：定时任务、UI 自动化、快捷操作
- 删除活动时间线、「诊断数据」调试块、无效的刷新按钮

**不做**

- 项目筛选/多项目视角
- 自动刷新、WebSocket、通知中心
- 任何模型、迁移、增长趋势统计工具（`test_manager/utils/chart.py`）的改动

## 3. 页面结构

```
┌──────────────────────────────────────────────┬────────────────────┐
│ 主区 col-lg-8                                │ 右栏 col-lg-4      │
│ ┌────────────┬────────────┐                  │ （≥992px sticky）  │
│ │ 今日运行   │ 近7天通过率│                  │ ┌────────────────┐ │
│ ├────────────┼────────────┤                  │ │ 运行状态分布   │ │
│ │ 近7天失败  │ 运行中/卡住│                  │ ├────────────────┤ │
│ └────────────┴────────────┘                  │ │ 定时任务       │ │
│ ┌──────────────────────────────────────────┐ │ ├────────────────┤ │
│ │ 增长趋势（保留现有图）                    │ │ │ UI 自动化      │ │
│ ├──────────────────────────────────────────┤ │ ├────────────────┤ │
│ │ 通过率趋势（7/14/30）                     │ │ │ 快捷操作       │ │
│ ├──────────────────────────────────────────┤ │ └────────────────┘ │
│ │ 最近失败用例                              │ │                    │
│ └──────────────────────────────────────────┘ │                    │
└──────────────────────────────────────────────┴────────────────────┘
```

- `<992px` 时右栏按顺序堆叠到主区下方，sticky 失效。
- 右栏 sticky 偏移需要避开顶部导航栏，实施时在 1280px 与 375px 两个宽度下目视确认。
- 快捷操作沿用现有四个入口：创建项目、创建用例、创建测试套件、新增配置环境。

## 4. 指标口径

所有窗口以 `settings.TIME_ZONE` 本地时间计算；`today` 取 `timezone.localdate()`。

| 指标 | 计算方式 | 展示 |
|---|---|---|
| 今日运行 | `TestRun` 中 `created_at__date == today` 的数量 | 主值总数，子行「成功 x · 失败 y」（completed / failed） |
| 近 7 天通过率 | `TestResult` 近 7 天 `passed / (passed + failed + error)` | 百分比，分母 0 显示「—」 |
| 通过率环比 | 同上口径的前 7 天窗口，两个比率相减 | 子行「较前 7 天 ±x.x 个百分点」 |
| 近 7 天失败用例 | 近 7 天 `failed + error` | 主值总数，子行「失败 x · 错误 y」 |
| 运行中 / 卡住 | `status='running'`；卡住 = `start_time < now-30min`，`start_time` 为空时用 `created_at` | 主值运行中数量，子行「卡住 z」 |
| 运行状态分布 | 近 7 天 `TestRun` 按 `status` 计数（pending/running/completed/failed） | 环形图 + 图例数字 |
| 通过率趋势 | 近 30 天按天聚合 `TestResult` 的 passed/failed/error | 折线图，y 轴 0–100%；前端按 7/14/30 截取；分母为 0 的日期渲染为断点（null），不画成 0% |
| 最近失败用例 | `status in (failed, error)` 按 `created_at` 倒序取 5 条 | 用例名、所属运行、状态徽标、错误摘要、时间 |
| 定时任务 | 总数、启用数、最近 `next_run_time`、最近 3 条 `TaskExecutionLog` | 小卡；状态色：success 绿 / failed 红 / timeout 橙 / running 蓝 |
| UI 自动化 | `UITestRun` 总数与各状态计数、最近一次状态 | 小卡，链接到 UI 运行列表 |

错误摘要用 `truncatechars` 截断，模板自动转义；不使用 `|safe`。

## 5. 数据流与代码结构

- 新增 `test_manager/utils/dashboard_stats.py`，提供 `get_dashboard_stats(now=None)`，返回结构固定的 dict：
  - `kpi`：四张卡片的主值与子行数据
  - `pass_rate_30d`：`[{'date': 'YYYY-MM-DD', 'passed': n, 'failed': n, 'error': n}, ...]`
  - `run_status_7d`：`{'pending': n, 'running': n, 'completed': n, 'failed': n}`
  - `recent_failures`：小列表（`select_related('test_case', 'test_run')`）
  - `schedule_summary` / `ui_summary`
- 每个指标一条聚合查询（条件 `Count` + `filter=Q(...)`），避免全量拉取；总计约 10 条查询。
- `views.dashboard` 变薄：调用 stats 模块 + 现有 `generate_time_series_data` + `paginate_queryset`，然后 render。
- 模板图表数据使用 `json_script` 注入（`pass-rate-data`、`run-status-data`），JS 读取后交给 Chart.js。
- Chart.js 已本地引入（`static/js/chart.min.js`），不新增依赖。
- 通过率趋势切换只更新已存在的 Chart 实例数据，不重复 `new Chart`。

## 6. 空态与容错

- 无数据：KPI 显示 0，比率显示「—」；图表保留坐标轴/空环并显示「近 7 天暂无运行」。
- `json_script` 元素缺失或 JSON 解析失败：沿用现有 try/catch，显示占位提示，不白屏。
- 不新增 HTTP 接口；`/dashboard/` 仍是同步渲染。

## 7. 测试

新增 `test_manager/tests/test_dashboard.py`（Django `TestCase`）：

1. 未登录访问 `/dashboard/` → 302 到 `/login/`；登录后 200。
2. 通过率口径：构造 passed 3 / failed 1 / error 1 → 60%；无结果时显示「—」。
3. 环比：前 7 天 50%、近 7 天 60% → 子行出现 +10 个百分点。
4. 今日运行只统计今天：昨天与今天各一条，KPI 只算今天。
5. 卡住判定：`start_time` 31 分钟前计入卡住，5 分钟前不计入。
6. 失败列表：只含 failed/error，倒序，最多 5 条。
7. 右栏数据：定时任务启用数/总数、UI 运行总数正确。
8. 页面内容：存在四个 KPI 标题、两张趋势图容器、右栏四张卡；不再出现「诊断数据」和「活动时间线」。
9. 增长趋势仍可用：页面包含 `daily-data-json` / `monthly-data-json` / `yearly-data-json` 与周/月/年按钮。

## 8. 验收标准

- **R1** 页面 MUST 按「主区 8 列 + 右栏 4 列」渲染，四种 KPI、两张趋势图、失败列表与右栏四卡齐全。
- **R2** 通过率 MUST 使用 `passed / (passed + failed + error)`，分母为 0 时 SHALL 显示「—」。
- **R3** 「今日运行」「运行中/卡住」MUST 按本地时区与 30 分钟阈值计算。
- **R4** 最近失败列表 MUST 只包含 failed/error，最多 5 条，并按时间倒序。
- **R5** 右栏定时任务、UI 自动化、快捷操作的数据与链接 MUST 指向真实页面且可访问。
- **R6** 增长趋势图 MUST 保留周/月/年切换与导出；活动时间线与「诊断数据」块 MUST NOT 出现。

## 9. 风险与取舍

- **时区边界**：SQLite 下 `created_at__date` 依赖 Django 的时区转换函数；用 `timezone.localdate()` 取「今天」，测试里固定 `now` 验证边界。
- **sticky 遮挡**：右栏 sticky 需要与固定顶栏留出间距；两个目标宽度目视验证，失败则退回普通文档流。
- **图例拥挤**：增长趋势保留五条序列，主区变窄后图例可能换行；Chart.js 图例允许换行，必要时缩小字号。
- **历史数据窗口**：开发库最近 7 天只有 3 次运行、12 条结果，页面会出现大量 0；视为正确空态，不造假数据。

## 10. 变更文件

| 文件 | 类型 |
|---|---|
| `test_manager/utils/dashboard_stats.py` | 新增 |
| `test_manager/tests/test_dashboard.py` | 新增 |
| `test_manager/views/views.py` | 修改 `dashboard` 视图 |
| `templates/test_manager/dashboard.html` | 重写页面与图表脚本 |

无模型改动、无迁移。
