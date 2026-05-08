# EasyTesting 项目记忆

## 项目概述
- **Django 4.2 + DRF** + HTTPRunner（实际用 requests）+ Playwright + SQLite
- **路径**：`d:\Joyamon\djangoProject\EasyTesting`

## 目录结构

```
EasyTesting/
├── EasyTesting/           # 项目配置
│   └── urls.py           # 主 URL 配置（直接定义大部分路由）
├── generator/            # 独立的 LLM 用例生成模块
│   ├── models.py         # 独立的 Project, Requirement, TestCase
│   ├── views.py         # CRUD + 生成流水线
│   ├── urls.py          # 挂载在 /llm/ 路径下
│   ├── rule_engine.py   # 规则引擎
│   ├── llm_service.py   # LLM 服务
│   ├── export_utils.py  # 导出工具
│   └── templates/generator/  # generator 专用模板
├── test_manager/         # 主测试管理应用
│   ├── model/models.py  # 核心模型（13个）
│   ├── views/           # 视图模块
│   ├── urls/            # URL 配置
│   │   └── ui_urls.py  # UI 测试路由
│   ├── api/             # REST API
│   └── migrations/      # 数据库迁移
├── templates/           # 主模板目录
│   ├── base.html        # 基础模板
│   └── test_manager/    # test_manager 专用模板
└── static/             # 静态文件
```

## 核心 Model（test_manager/model/models.py）

| Model | 说明 |
|-------|------|
| Project | 项目 |
| Environment | 测试环境 |
| TestCaseGroup | 用例分组（树形） |
| TestCase | 测试用例（API/UI 双类型） |
| TestSuiteGroup | 套件分组（树形） |
| TestSuite | 测试套件 |
| TestSuiteCase | 套件-用例关联 |
| TestRun | 测试运行记录 |
| TestResult | 单用例执行结果 |
| TestSuiteRun | 套件执行记录 |
| TestReport | 测试报告 |
| Notification | 用户通知 |

## Generator 模块（独立 App）

**Models（generator/models.py）**：
- `Project` - 独立的项目模型（与 test_manager 不同）
- `Requirement` - 需求（关联到 Project）
- `TestCase` - 用例（关联到 Requirement）

**Views（generator/views.py）**：
- 项目管理：list/create/detail/edit/delete
- 需求管理：create/detail/edit/delete
- 用例生成流水线：rule_only / llm_only / both 三种模式
- 导出：Excel / Markdown

**URLs（generator/urls.py）**：
- 挂载路径：`/llm/`
- 首页：`/llm/index`
- 需求：`/llm/projects/<id>/requirements/create/` 等
- 生成：`/llm/requirements/<id>/generate/`
- 导出：`/llm/requirements/<id>/export/excel/` 等

## URL 路由架构

```
EasyTesting/urls.py（主路由）
├── /api/              → test_manager/api/urls.py
├── /                  → test_manager/urls/ui_urls.py
├── /dashboard/        → test_manager.views.dashboard
├── /projects/...      → test_manager.views.*
├── /test-cases/...   → test_manager.views.*
├── /test-suites/...  → test_manager.views.*
├── /mock-data/...    → test_manager.views.mockdata_views
├── /scheduled-tasks/... → test_manager.views.scheduled_views
├── /con-db/...       → test_manager.views.tools_views
├── /tools-list/      → test_manager.views.tools_views.tools
└── /llm/             → generator/urls.py  ⚠️ 独立模块
```

## 侧边栏导航（templates/base.html）

主要菜单入口：
- 首页仪表盘
- 项目管理
- 测试用例 / 测试套件
- Mock 数据
- 定时任务
- 工具集
- 数据库连接
- 任务监控

## 已完成优化汇总

### 2026-03-30
- 7 项 Bug/安全/性能修复
- 8 项 Django 模板优化
- base.html 侧边栏样式美化
- Mock 数据交互改造

### 2026-03-31
- UI 测试套件功能（UITestSuite/UITestSuiteCase）
- 定时任务环境优化
- UI 测试执行结果来源标识
- 定时任务 RelatedObjectDoesNotExist 修复
- 定时任务 UI 测试套件执行优化

### 2026-04-02
- SQL 编辑器功能增强

### 2026-04-03
- SSE 通知推送完整改造
- SSE 500 修复
- 定时任务监控 SSE 改造
- SSE 端点 401 修复
- 任务监控页面本地化
- task_monitor_api 接口优化

### 2026-05-07
- LLM 模块修复（dashscope 导入错误）
- 双引擎用例生成（规则引擎 + LLM）

## 项目约定

- **测试结果 status**：passed / failed / error
- **套件执行成功率阈值**：70%
- **变量替换格式**：`${var}` 和 `$var`
- **Celery broker**：`redis://localhost:6379/0`
- **模板 block 名称**：`extra_css`（head 中 CSS）、`extra_js`（body 末 JS）、`content`（主体内容）

### 外键访问安全规则
对于可为空的 ForeignKey 字段，访问属性前需检查 `xxx_id` 或使用 `try...except ObjectDoesNotExist`（从 `django.core.exceptions` 导入）

### 异步执行规则
在 Celery Worker 中执行 async 函数，必须用 `asyncio.run()` 而非 `async_to_sync()`，避免 event loop 冲突。在 `asyncio.run()` 内部不能调用 Django ORM，正确做法：提前预查询数据再传入异步函数。

### DateTimeField 时区规则
`USE_TZ=True` 时，所有写入 DateTimeField 的值必须是 aware datetime，用 `django.utils.timezone.make_aware()` 转换

### croniter 依赖规则
只有 `schedule_type='cron'` 才需要，导入需放在对应分支的 `try` 块中

## 技术栈

- **后端**：Django 4.2 + DRF
- **任务队列**：Celery + Redis
- **数据库**：SQLite
- **API 测试**：requests（模拟 HTTPRunner）
- **UI 测试**：Playwright
- **前端**：Bootstrap 5 + jQuery
- **LLM**：通义千问（dashscope）
