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

## 项目约定
- 测试结果 status 取值：passed / failed / error
- 套件执行成功率阈值：70%
- 支持 `${var}` 和 `$var` 两种变量替换格式
- Celery broker: redis://localhost:6379/0
- Django 模板 block 名称：`extra_css`（head 中 CSS）、`extra_js`（body 末 JS）、`content`（主体内容）

