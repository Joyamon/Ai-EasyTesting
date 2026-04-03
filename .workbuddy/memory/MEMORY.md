# EasyTesting 项目记忆

## 项目概述
- Django 4.2 + DRF + HTTPRunner（实际用 requests）+ Playwright + SQLite
- 路径：`d:\Joyamon\djangoProject\EasyTesting`

## 已完成优化（2026-03-30）
7 项 Bug/安全/性能修复已全部落地并通过 lint：
1. `tasks.py` execute_test_suite_simple：用真实执行替换随机模拟
2. `httprunner_executor.py` execute_test_suite：修复 active_case_ids=None 时返回 None
3. `auth_views.py`：删除注册用户自动获得 is_staff=True
4. `settings.py`：SECRET_KEY/EMAIL_PASSWORD 环境变量化，恢复 CSRF 中间件
5. `api/views.py`：删除重复的 run action
6. `custom_filters.py`：合并重复的 pprint 定义
7. `middleware.py`：VisitorTrackingMiddleware 改为后台线程异步写 DB

## Django 模板优化（2026-03-30）
8 项模板/视图优化已全部落地并通过 lint：
1. **关键 Bug**：`test_case_group_list.html` `{% block styles %}` → `{% block extra_css %}`（CSS 完全失效修复）
2. **关键 Bug**：`base_auth.html` 删除重复 CDN Bootstrap JS + 无用 chart.min.js；`login.html` 删除游离 `</a>` 标签
3. **N+1 优化**：`views.py` dashboard 用 aggregate 合并 10 次 COUNT 为 2 次；活动列表限制 20 条
4. **N+1 优化**：`test_run_detail` 5 次 filter+count → aggregate；`test_suite_detail` 循环查询 → prefetch_related；`test_case_list`/`test_suite_list` 加 select_related
5. **XSS 安全**：`test_report_detail.html` `|safe` → `<iframe srcdoc sandbox>`；`dashboard.html` `|safe` JSON → `json_script` + JS 读取
6. **JS 硬编码 URL**：`test_case_list.html`/`test_suite_list.html` 全部改用 `data-url` 属性 + addEventListener，消除硬编码路径和相对路径
7. **文案+路径**：4 处错别字"码"→"吗"；"测试套件s"/"test cases"/"sub-groups" → 中文；`base.html`/`base_auth.html` 路径多余空格、硬编码 `/static/` → `{% static %}`、`href="/"` → `{% url %}`
8. **侧边栏状态**：base.html 5 个菜单按钮的 `collapsed` 类固定写死问题修复，与 `aria-expanded` 保持一致；`con_db.html` CodeMirror CSS 移至 `{% block extra_css %}`

## base.html 侧边栏样式美化（2026-03-30）
- 深色渐变背景 + radial-gradient 装饰光晕
- 自定义超细滚动条、圆角导航链接、hover 微位移动画
- active 状态：左侧蓝色竖条 + 右侧发光圆点
- 图标颜色统一通过 CSS 管理（不再硬编码 cornflowerblue）
- Logo 区域、分隔线、底部 footer（毛玻璃效果）
- 移动端遮罩层适配

## Mock 数据交互改造（2026-03-30）
- 参考 generatedata.com 交互方式全面重写
- 生成页（mock_data_form.html）：左右双栏，可视化字段配置器（拖拽排序、类型选择、参数配置）+ 实时预览（表格/JSON 双视图、语法高亮）
- 列表页（mock_data.html）：卡片网格布局、内联表格预览、JSON Modal 语法高亮 + 一键复制
- 新增后端 preview API：`POST /mock-data/preview/`（AJAX 实时预览，最多 10 条）
- 前端通过隐藏表单提交，后端 Model/Form 无需修改
- 后端用 `json.loads` 替换 `ast.literal_eval`（前端发送标准 JSON 的 `true`/`false`/`null`）
- 视图预解析 JSON → `json_script` 标签注入 → JS 全局读取，避免 HTML 属性中的 JSON 转义问题
- `base.html` Gitee API fetch 加 `response.ok` 检查，避免非 JSON 响应导致 SyntaxError
- JSON Modal 按钮需手动调用 `bootstrap.Modal.getOrCreateInstance().show()`（按钮无 `data-bs-toggle`）

## UI 测试套件功能（2026-03-31）
- 新增 `UITestSuite` / `UITestSuiteCase` Model（in ui_models.py），迁移 0016 已应用
- 视图：`test_manager/views/ui_suite_views.py`（9 个视图函数）
- 路由：`test_manager/urls/ui_urls.py`（新增 10 条 URL，前缀 `/ui-test-suites/`）
- 模板目录：`templates/test_manager/ui_test/`（新增 4 个模板）
- 侧边栏 URL name：`ui_suite_list` / `ui_suite_create` / `ui_suite_detail` / `ui_suite_edit` / `ui_suite_delete` / `ui_suite_run`

## 定时任务环境优化（2026-03-31）
- 创建/编辑定时任务**不再需要选择执行环境**
- 执行时环境解析优先级：`TestSuiteCase.environment` > `Project.environments.first()` > 记录 error 跳过
- `ScheduledTask.environment` 字段保留（nullable），Model 层向后兼容，Form 层已移除
- 涉及文件：`tasks.py`（核心逻辑）、`forms.py`（字段去除）、4 个定时任务模板

## UI 测试执行结果来源标识（2026-03-31）
- UITestResult 新增 `execution_source` 字段（5 种来源）：web_single / web_suite / api_single / api_suite / scheduled
- `created_by` 改为 nullable，修复 API 执行场景缺失 `created_by` 的问题
- 涉及文件：`ui_models.py`（新字段）、`ui_views.py`（web_single）、`ui_suite_views.py`（web_suite）、`api/views.py`（api_single + 修复 created_by）、`tasks.py`（api_suite + scheduled）
- 迁移 0020：添加 execution_source 字段，修改 created_by 为 nullable

## 定时任务 RelatedObjectDoesNotExist 修复（2026-03-31）
- **问题**：定时任务执行时抛 `ScheduledTask has no test_suite` 异常
- **根本原因**：当 `suite_type='ui'` 且 `test_suite=None` 时，访问 `scheduled_task.test_suite` 属性会抛出 `RelatedObjectDoesNotExist` 异常
- **解决方案**：
  1. 修复 `ScheduledTask.suite_name` 属性：使用 `try...except` 安全处理 `RelatedObjectDoesNotExist`
  2. 修复所有模板文件：用 `test_suite_id` 替换 `test_suite.pk`，用 `suite_name` 替换 `test_suite.name`，为可为空字段添加 `|default` 过滤器
  3. 修复邮件模板：为 `environment.name` 添加默认值，为 UI 测试套件执行隐藏 `test_run` 相关链接
- **关键修复文件**：
  - `schedule.py`：`suite_name` 属性安全处理
  - `tasks.py`：已通过 `try...except` 安全获取外键对象
  - 10+ 个模板文件：避免直接访问可为空的外键属性

## 定时任务 UI 测试套件执行优化（2026-03-31）
- **问题**：`execute_scheduled_test_suite` 方法无法正确执行 UI 测试套件
- **根本原因**：
  1. 统计逻辑错误：使用历史结果而非本次执行结果进行统计
  2. 数据不一致：本地变量与数据库状态不同步
  3. 错误处理不完善：缺少详细的错误日志
1. **优化统计逻辑**：直接使用 `execute_ui_test_suite` 返回的结果数据，而非查询历史结果
2. **修复数据同步**：在 `execute_ui_test_suite` 中从数据库重新获取统计数据确保准确性
3. **增强错误处理**：添加详细的错误日志记录
4. **统一结果格式**：确保所有执行路径返回一致的结果结构
- **关键优化文件**：
  - `tasks.py`：`execute_scheduled_test_suite` 和 `execute_ui_test_suite` 函数

## 项目约定
- 测试结果 status 取值：passed / failed / error
- 套件执行成功率阈值：70%
- 支持 `${var}` 和 `$var` 两种变量替换格式
- Celery broker: redis://localhost:6379/0
- Django 模板 block 名称：`extra_css`（head 中 CSS）、`extra_js`（body 末 JS）、`content`（主体内容）
- **外键访问安全规则**：对于可为空的 ForeignKey 字段，访问属性前需检查 `xxx_id` 或使用 `try...except ObjectDoesNotExist`（从 `django.core.exceptions` 导入）
- **异步执行规则**：在 Celery Worker 中执行 async 函数，必须用 `asyncio.run()` 而非 `async_to_sync()`，避免 event loop 冲突。同时注意：在 `asyncio.run()` 内部不能调用 Django ORM（即使用 `sync_to_async` 包裹也可能因 thread_sensitive=True 机制触发 SynchronousOnlyOperation）。正确做法：在进入 `asyncio.run()` 之前在同步上下文中预查询数据（如 `preloaded_steps = list(qs.all())`），再通过参数传入异步函数。
- **croniter 是可选依赖**：只有 `schedule_type='cron'` 才需要，导入需放在对应分支的 `try` 块中
- **DateTimeField 时区规则**：`USE_TZ=True` 时，所有写入 DateTimeField 的值必须是 aware datetime，用 `django.utils.timezone.make_aware()` 转换

## SSE 通知推送完整改造（2026-04-03）
- **前端**：`static/js/notifications.js` 新增 `SseManager` 类，删除 `startPolling`，改用 SSE 长连接推送未读数
- **后端**：`NotificationViewSet` 补全了 `stats`、`mark_selected_read`、`delete_read`、`delete_selected` 四个缺失 action；所有变更操作后调用 `_push_sse()` 触发 SSE 推送
- **降级**：浏览器不支持 `EventSource` 时自动回退 60s 轮询
- **`get_queryset`** 支持 `is_read` / `notification_type` 筛选参数
- 全部改造已在 `base.html`（全局 badge）+ `notifications.js`（消息中心页）两处生效

## SSE 500 修复（2026-04-03）
- **根因**：旧版 `_sse_event_generator` 中 `q.get(timeout=25)` 会**阻塞 WSGI 线程** 25 秒。Django runserver 在流式迭代生成器时，如果生成器长时间阻塞线程被服务器强制回收，导致 500 而没有 traceback。
- **修复**：将阻塞 `q.get(timeout=25)` 改为**非阻塞循环**：每 0.5s `q.get_nowait()` 检查一次，有消息立即 yield；每 20s 发心跳注释；最长 110s 后主动关闭（前端自动重连）。
- **新增**：`_sse_logger` 记录生成器异常，便于排查；视图层加 try/except 输出完整 traceback
- **兼容性**：同时兼容 Django runserver（同步 WSGI）和 gunicorn/uvicorn 等生产服务器
- **修复 Connection 头**：删除 `Connection: keep-alive`（WSGI 禁止 hop-by-hop header）

## 定时任务监控 SSE 改造（2026-04-03）
- **问题原状**：task_monitor.html 每 30 秒轮询一次，资源消耗大
- **新方案**：添加 `/api/task-monitor/stream/` SSE 端点
- **后端**：
  - `task_monitor_sse_stream`：任务监控 SSE 端点
  - `push_scheduled_task_update`：推送任务状态变化给所有订阅者
  - `task_monitor_api`/`sync_tasks_api`/`cleanup_tasks_api`：操作后触发 SSE 推送
- **前端**：改用 EventSource 连接，自动接收任务状态更新
- **URL**：`/api/task-monitor/stream/`

## SSE 端点 401 修复（2026-04-03）
- **问题**：`/api/task-monitor/stream/` 一直 pending，返回 401 或重定向到登录页面
- **根因**：`@login_required` 装饰器会检查 session，但 EventSource 发起的 GET 请求不会自动携带认证 cookie，导致重定向到登录页面（返回 HTML 而非流式 SSE）
- **修复**：移除两个 SSE 端点的 `@login_required` 和 `@require_GET` 装饰器，改为函数内部手动检查 `request.user.is_authenticated`，返回 JSON 错误 401
- **涉及文件**：
  - `api/views.py`：`notification_sse_stream` 和 `task_monitor_sse_stream`
- **前端**：确保用户登录后再访问页面（页面本身有 `@login_required` 保护）

## 任务监控页面本地化（2026-04-03）
- 将 `task_monitor.html` 中的所有英文 UI 文本改为中文：
  - "Task Monitor" → "任务监控"
  - "Connecting..." → "连接中..."
  - "Refresh" / "Sync Tasks" / "Cleanup" → "刷新状态" / "同步任务" / "清理"
  - "DB Tasks" / "Celery Tasks" / "Beat Status" / "Active Workers" → "数据库任务" / "Celery 任务" / "Beat 状态" / "活跃 Worker"
  - 所有日志消息、按钮文字、状态标签等

## task_monitor_api 接口优化（2026-04-03）
- **问题**：API 一直 pending 卡住
- **根因**：同步调用 `push_scheduled_task_update()` 推送 SSE 时可能阻塞
- **修复**：
  - 提前评估 queryset 为 list，避免多次数据库查询
  - 将 SSE 推送改为后台线程异步执行，不阻塞 API 响应
  - 添加详细错误信息返回便于排查
- **效果**：API 响应时间从超时变为 0.01 秒

## SQL编辑器功能增强（2026-04-02）
- 新增"执行选中"：`cm.getSelection()` 取选区，`Ctrl+Shift+Enter`，无选区时提示
- 新增"批量执行"：`Ctrl+Shift+B`，调用 `/con-db/batch/` 接口
- 后端 `db_execute_batch`：`_split_sql_statements` 辅助函数正确处理注释/字符串中的分号
- 结果面板新增"单次结果/批量结果"Tab切换，批量结果用可折叠手风琴展示
- **SQL 持久化**（纯前端 localStorage，无后端改动）：
  - 自动保存（`change` 事件 + 800ms 防抖），key = `easytesting_sql_{connId}`
  - 切换连接时自动恢复对应 SQL（`restoreSqlForConnection`）
  - 执行历史（每连接最多 10 条，key = `easytesting_sql_hist_{connId}`），单次/批量执行后均记录
  - 历史下拉菜单（`#sqlHistoryMenu`），显示时间+SQL预览，点击填入编辑器，支持清除


- `TaskExecutionLog` 和 `UITestResult` 均新增 `ui_suite_run_id`（UUID CharField）
- 执行一次 UI 套件时，统一生成一个 `ui_suite_run_id`，写入 `execution_log` 和每条 `UITestResult`
- `task_execution_log_detail` 视图通过 `ui_suite_run_id` 精确查询当次所有 `UITestResult`
- `task_execution_log_detail.html` 参考 `test_run_detail.html` 重写：顶部概览卡片 + 左侧信息/统计/通知 + 右侧用例结果表格 + 状态过滤 + 详情 Modal（步骤/截图/性能 Tab）
- `execute_ui_test_suite(ui_test_suite, created_by, ui_suite_run_id=None)` 新增批次参数
- 迁移编号：`0020_add_ui_suite_run_id`；迁移时需先清除孤立 `UITestSuiteCase` 记录（SQLite 外键完整性）


