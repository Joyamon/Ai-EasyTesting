# EasyTesting 架构设计文档

> 版本: v2.2.0 | 更新: 2026-07-09

## 目录

1. [项目概述](#1-项目概述)
2. [技术栈](#2-技术栈)
3. [整体架构](#3-整体架构)
4. [Django App 结构](#4-django-app-结构)
5. [数据模型](#5-数据模型)
6. [测试用例执行流程](#6-测试用例执行流程)
7. [URL 路由体系](#7-url-路由体系)
8. [关键子系统](#8-关键子系统)
9. [部署架构](#9-部署架构)
10. [配置文件与环境变量](#10-配置文件与环境变量)

---

## 1. 项目概述

EasyTesting 是一个接口与 UI 自动化测试平台，核心能力包括：

- **API 测试**：创建 HTTP 请求用例 → 组织成套件 → 执行 → 断言验证 → 生成报告
- **UI 测试**：录制/编排浏览器操作步骤（Playwright）→ 组织成套件 → 无头执行 → 截图记录
- **AI 生成用例**：录入需求文本/附件 → 规则引擎/LLM 生成 → 导出 Excel/Markdown
- **定时执行**：Celery Beat 定时触发测试套件 → 通知邮件
- **异步执行**：后台线程或 Celery Worker 执行，不阻塞 Web 请求
- **参数提取与传递**：JSONPath 提取响应字段，在上下游用例间传递

---

## 2. 技术栈

| 层 | 技术 | 版本 | 说明 |
|------|------|------|------|
| **语言** | Python | 3.10+ | 推荐 3.12 |
| **Web 框架** | Django | 4.2 | MTV 架构 |
| **API 框架** | Django REST Framework | 3.15 | RESTful API |
| **数据库** | SQLite | 内置 | 开发/轻量生产 |
| **前端** | Bootstrap 5 + SimpleUI | - | 后端渲染模板 |
| **异步任务** | Celery + Redis | 5.3 | Worker + Beat |
| **UI 自动化** | Playwright | 1.58 | Chromium/Firefox/WebKit |
| **API 执行** | HTTPRunner / requests | 4.x | 直接 HTTP 请求 |
| **LLM** | DashScope(Qwen) + DeepSeek | - | AI 用例生成 |

---

## 3. 整体架构

```
┌─────────────────────────────────────────────────────────────────┐
│                       Nginx (反向代理)                            │
│                      :80 → Gunicorn :8000                        │
└──────────┬──────────────────────────────────────────────────────┘
           │
┌──────────▼──────────────────────────────────────────────────────┐
│   Django / Gunicorn (Web 服务)                                   │
│                                                                  │
│   ┌─────────────┐  ┌────────────────────┐  ┌───────────────┐   │
│   │ test_manager │  │ generator          │  │ Django Admin  │   │
│   │ (核心测试)    │  │ (AI 用例生成)       │  │ (SimpleUI)    │   │
│   └──────┬───────┘  └────────┬──────────┘  └───────────────┘   │
│          │                    │                                   │
│   ┌──────▼────────────────────▼──────────────────────────────┐  │
│   │  DB: SQLite / Model Layer                                 │  │
│   └──────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
           │
┌──────────▼──────────────────────────────────────────────────────┐
│   Celery Worker              │   Celery Beat                   │
│   异步执行测试用例             │   定时触发测试套件               │
└──────────┬───────────────────┴────────────┬─────────────────────┘
           │                                 │
           │     ┌───────────────────┐       │
           └────►│   Redis (Broker)  │◄──────┘
                 └───────────────────┘
```

---

## 4. Django App 结构

### 4.1 `EasyTesting/` — 项目配置

```
EasyTesting/
├── __init__.py          # Celery app 初始化
├── celery.py            # Celery 配置，自动发现任务，定时任务定义
├── settings.py          # Django 配置（DB/DRF/Celery/LLM/Logging）
├── urls.py              # 根路由，分发到各 App
├── wsgi.py              # WSGI 入口
├── asgi.py              # ASGI 入口
└── context_processors.py # 全局模板变量（版本号）
```

### 4.2 `test_manager/` — 核心测试管理 App

这是项目最核心的 App，按功能拆分为以下模块：

```
test_manager/
├── model/                      # 模型层（按领域拆分为多文件）
│   ├── models.py               # 核心：Project, Environment, TestCase(sync/API), TestSuite, TestSuiteCase, TestRun, TestResult, TestSuiteRun, TestReport, Notification
│   ├── ui_models.py            # UI 测试：UITestStep, UITestResult, UITestRun, UITestSuite, UITestSuiteCase, UITestSession
│   ├── schedule.py             # 定时任务：ScheduledTask, TaskExecutionLog
│   ├── db_models.py            # 数据库连接管理
│   ├── email.py                # 邮件配置
│   ├── mockdata.py             # Mock 数据
│   └── visitor.py              # 访客日志
│
├── views/                      # 视图层（按业务域拆分为多文件）
│   ├── views.py                # 主 CRUD：项目/环境/用例/套件/运行/报告
│   ├── auth_views.py           # 注册、个人资料
│   ├── ui_views.py             # UI 测试用例 CRUD + 执行
│   ├── ui_suite_views.py       # UI 测试套件 CRUD
│   ├── debug_views.py          # Celery 任务/队列监控
│   ├── scheduled_views.py      # 定时任务管理
│   ├── tools_views.py          # 数据库连接工具
│   ├── mockdata_views.py       # 测试数据生成
│   ├── email_views.py          # 邮件配置管理
│   ├── domain_views.py         # 域名检测
│   ├── file_views.py           # 文件上传
│   ├── tester_views.py         # 测试人员管理
│   ├── visitor_views.py        # 访客日志
│   ├── test_views.py           # UI 测试页面（无需登录）
│   ├── execute_python.py       # Python 代码执行沙箱
│   └── common.py               # 分页工具函数
│
├── api/                        # RESTful API（DRF ViewSets）
│   ├── urls.py                 # API 路由注册（DefaultRouter）
│   ├── views.py                # ViewSets + SSE 流
│   └── serializers.py          # DRF 序列化器
│
├── automation/                 # UI 自动化引擎（Playwright）
│   ├── drivers/
│   │   └── playwright_driver.py    # 浏览器驱动：启动/导航/截图/关闭
│   ├── executors/
│   │   └── ui_executors.py         # UI 执行器：按步骤执行动作
│   └── locators/
│       └── element_locator.py      # 元素定位器：CSS/XPath/ID/Text
│
├── utils/                      # 工具模块
│   ├── httprunner_executor.py  # API 测试执行引擎（核心！）
│   ├── chart.py                # 仪表盘图表数据
│   ├── export.py               # 测试用例导出
│   ├── notification.py         # 通知创建
│   ├── gen_data.py             # 数据生成器
│   ├── randomuse.py            # 随机数据工具
│   ├── db.py                   # 数据库查询工具
│   ├── check_url.py            # URL 验证
│   └── record.py               # 记录工具
│
├── urls/                       # URL 配置
│   ├── ui_urls.py              # UI 测试路由（/ui-test-cases/ 等）
│   └── __init__.py
│
├── tasks.py                    # Celery 任务定义（关键！）
├── async_executor.py           # 后台线程执行器
├── scheduler.py                # 定时任务管理器
├── middleware.py                # 访客追踪中间件
├── signals.py                  # Django 信号
├── forms.py                    # Django 表单
├── email_backends.py           # 自定义邮件后端
├── management/                 # 管理命令
│   └── commands/
│       ├── sync_scheduled_tasks.py    # 清理孤立 Celery 任务
│       └── create_sample_notification.py
└── templatetags/               # 模板标签
    └── custom_filters.py
```

### 4.3 `generator/` — AI 测试用例生成 App

```
generator/
├── models.py                    # Requirement, TestCase(功能), MCPServerConfig, MCPToolCallLog
├── views.py                     # MCP 管理、AI 项目/需求/用例 CRUD、生成管线
├── urls.py                      # /llm/ 下的路由
├── llm_service.py               # LLM 调用：Qwen (dashscope)、DeepSeek (OpenAI API)
├── rule_engine.py               # 规则引擎：基于正则/关键词的用例模板生成
├── mcp_service.py               # MCP 工具调用
├── attachment_parser.py         # 附件解析：Word/PDF/Markdown/Excel/XMind
├── export_utils.py              # Excel/Markdown 导出
├── forms.py                     # Django 表单
└── tests.py                     # 测试
```

---

## 5. 数据模型

### 5.1 核心模型关系

```
Project ──┬── Environment (N:1)       # 项目 → 环境（base_url + 变量）
          ├── TestCaseGroup (N:1)     # 项目 → 用例分组（父子树）
          ├── TestCase (N:1)          # 项目 → 测试用例
          │    ├── test_type: 'api' | 'ui'
          │    ├── request_* (API)     # API用例字段
          │    ├── ui_steps (UI)       # UI步骤（反向关系）
          │    ├── extract_params      # JSONPath提取配置
          │    └── validation_rules    # 断言规则
          ├── TestSuite │              # 项目 → 测试套件
          │    └── TestSuiteCase       # 套件 ⇄ 用例多对多（带顺序 + 独立环境）
          ├── TestRun                  # 执行的批次
          │    └── TestResult          # 每个用例的执行结果
          ├── TestSuiteRun             # 套件执行的批次
          ├── TestReport               # 测试报告
          └── Notification             # 通知

UITestSuite ──┬── UITestSuiteCase      # UI套件 ⇄ 用例（关联TestCase.test_type='ui'）
              └── UITestRun            # UI套件执行的批次

UITestResult ─── test_run / ui_test_run / ui_test_suite  # 三种关联路径

ScheduledTask ─── test_suite / ui_test_suite              # 定时任务关联API或UI套件
    └── TaskExecutionLog              # 执行日志
```

### 5.2 TestCase — 统一的用例模型

关键点：`TestCase` 模型一张表同时承载 **API** 和 **UI** 两类测试用例，通过 `test_type` 字段区分：

```python
class TestCase(models.Model):
    # 通用字段
    name, project, group, description, created_by
    test_type = 'api' | 'ui'        # 区分 API 和 UI

    # API 用例字段（test_type='api'）
    request_method, request_url, request_headers, request_body
    request_body_format, expected_status_code
    validation_rules, extract_params

    # UI 用例字段（test_type='ui'）
    target_url, browser_type, viewport_width/height, headless

    # UI 步骤通过反向关系：test_case.ui_steps.all()
    # UITestStep: action_type, action_value, element_selector, selector_type, expected_result
```

### 5.3 TestResult — 两种结果存储

| 执行方式 | 结果存储表 | 字段侧重 |
|----------|-----------|----------|
| API 用例执行 | `TestResult` | 响应体/请求体/状态码/响应时间/提取参数 |
| UI 用例执行 | `UITestResult` | 步骤详情/截图/性能指标/FCP/LCP |
| 套件执行 | `TestResult` + `UITestResult` | 各自写入对应表 |

---

## 6. 测试用例执行流程

### 6.1 API 测试执行（核心路径）

```
Web UI "执行"按钮
      │
      ▼
test_case_run() / test_suite_run()       # test_manager/views/views.py
      │
      ▼
execute_test_case() / execute_test_suite()  # test_manager/utils/httprunner_executor.py
      │
      ├── 变量替换：${var} ← 环境变量 + 前序用例提取参数
      │       replace_variables(content, variables)
      │       ├── 递归处理 dict / list / str
      │       └── 替换 $var / ${var}
      │
      ├── URL 拼接：base_url + request_url
      │
      ├── headers 替换变量
      │
      ├── body 替换变量 → JSON / Form-Data
      │
      ├── requests.request(method, url, headers, json/data)
      │
      ├── 提取参数（JSONPath）：response ← extract_params
      │       jsonpath_ng.parse(path).find(response_json)
      │       → extracted_params → 传入下一个用例
      │
      └── 断言校验（validation_rules）
              eq: status_code / $.path == expected
              contains: content / $.path contains expected
              → validators[] + status = passed|failed
      │
      ▼
创建 TestResult 记录到数据库
      │
      ▼
更新 TestRun 状态 completed | failed
```

### 6.2 API 测试套件执行

```
execute_test_suite()（httprunner_executor.py）
      │
      ▼
1. 获取 TestSuiteCase（按 order 排序）
2. 环境解析优先级：
      TestSuiteCase.environment → 项目第一个可用环境 → error
3. 逐个执行用例（顺序执行）
4. 上下文传递：
      用例1 → extract_params → 变量池 → 用例2 → ...
5. aggregate 结果集
```

### 6.3 异步执行

```
Web UI → execute_test_case_async()     # async_executor.py
      │
      ▼
threading.Thread(target=_execute_test_case_thread)
      │
      ├── 新线程：connection.close() → 避免 Django ORM 线程安全问题
      ├── 执行测试（同步阻塞但不在主线程）
      ├── 创建 TestResult
      └── 更新 TestRun + 发送通知
```

### 6.4 Celery 定时任务执行

```
Celery Beat (django-celery-beat DatabaseScheduler)
      │
      ▼
execute_scheduled_test_suite()        # tasks.py
      │
      ├── suite_type='api' → execute_test_suite_simple()
      │       └── 内部调用 httprunner_executor.execute_test_case() / UITestExecutor
      │
      └── suite_type='ui'  → execute_ui_test_suite()
              └── 顺序执行 UITestSuiteCase → UITestExecutor
```

### 6.5 UI 测试执行

```
Web UI "执行"按钮 → ui_test_run()       # ui_views.py
      │
      ▼
executor = UITestExecutor(test_case, headless=True/False)
result = async_to_sync(executor.execute)()
      │
      ▼
async execute():                         # automation/executors/ui_executors.py
      ├── _setup_browser()
      │   └── PlaywrightBrowserDriver.launch()
      │       └── playwright.async_api → chromium.launch(headless)
      │
      ├── for step in steps:
      │       _execute_step(step)
      │       ├── handler = getattr(self, f'_handle_{action_type}')
      │       ├── _handle_navigate → driver.navigate(url)
      │       ├── _handle_click → locator.find → click()
      │       ├── _handle_fill → locator.find → fill()
      │       ├── _handle_assert_visible → locator.is_visible()
      │       ├── _handle_assert_text → locator.get_text()
      │       ├── _handle_screenshot → driver.screenshot()
      │       └── ...
      │
      ├── _teardown_browser() → driver.close()
      │
      ▼
创建 UITestResult（步骤详情 + 截图路径 + 性能指标）
```

**关键设计决策**：UI 测试分两条路径执行：

| 路径 | 调用方式 | 关键点 |
|------|----------|--------|
| Web 界面单用例 | `async_to_sync(executor.execute)()` | Django View 已有 event loop，用 `async_to_sync` 桥接 |
| Celery 定时任务 | `asyncio.run(executor.execute)()` | Celery Worker 无 event loop，用 `asyncio.run` 创建新事件循环 |

两条路径都需要**预加载步骤**（`preloaded_steps`），因为 Django ORM 在 `asyncio.run()` 创建的异步上下文中会触发 `SynchronousOnlyOperation` 异常。

### 6.6 混合套件执行

`execute_test_suite_simple()`（`tasks.py`）支持同一套件中包含 API 和 UI 两种用例：

```
TestSuite → TestSuiteCase[]
  ├── test_type='api' → httprunner_executor.execute_test_case()
  └── test_type='ui'  → UITestExecutor + asyncio.run()

  变量池跨类型传递：API 提取的参数可被 UI 用例引用（UI_url中可用${var}）
```

---

## 7. URL 路由体系

```
/                               # 登录页
/dashboard/                     # 仪表盘
/admin/                         # Django Admin (SimpleUI)

# 项目管理
/projects/                      # 列表/创建/详情/编辑/删除
/environments/                  # 环境管理
/test-cases/                    # API 测试用例
/test-suites/                   # 测试套件
/test-runs/                     # 测试运行历史
/reports/                       # 测试报告

# 测试用例分组
/test-case-groups/              # 用例分组管理
/test-suite-groups/             # 套件分组管理

# UI 测试
/ui-test-cases/                 # UI 测试用例
/ui-test-suites/                # UI 测试套件
/ui-test-runs/                  # UI 测试运行
/ui-test/                       # UI 测试页面（无需登录）

# AI 用例生成 (/llm/)
/llm/                           # LLM 首页
/llm/llm_projects/              # AI 项目管理
/llm/projects/{id}/requirements/ # 需求管理
/llm/requirements/{id}/generate/ # AI 生成用例
/llm/requirements/{id}/export/   # 导出 Excel/Markdown

# MCP
/llm/mcp/                       # MCP 服务配置管理

# 定时任务
/scheduled-tasks/               # 定时任务管理
/task-execution-logs/           # 执行日志

# 工具
/con-db/                        # 数据库连接管理
/mock-data/                     # Mock/测试数据生成
/tools-list/                    # 工具集
/domain-check/                  # 域名检测

# 调试
/debug/task-monitor/            # 任务监控
/debug/queue-monitor/           # 队列监控

# 通知 & 访客
/notifications/                 # SSE 通知流
/visitor-logs/                  # 访客日志

# 认证
/login/, /logout/, /register/
/password-reset/, /password-change/
/profile/

# API (/api/)
/api/projects/                  # DRF ViewSets (CRUD)
/api/environments/
/api/test-cases/
/api/test-suites/
/api/test-runs/
/api/test-results/
/api/notifications/
/api/notifications/stream/      # SSE 实时通知
/api/task-monitor/stream/       # SSE 任务监控
```

---

## 8. 关键子系统

### 8.1 变量替换系统

位置：`test_manager/utils/httprunner_executor.py` → `replace_variables()`

支持两种语法：
- `${variable_name}` — 标准语法
- `$variable_name` — 简写

递归处理字符串/字典/列表。变量来源：
1. `Environment.variables` — 环境变量（优先级低）
2. **前序用例提取参数**（`extract_params`）— 覆盖同名环境变量（优先级高）

### 8.2 参数提取系统

格式（存储于 `TestCase.extract_params` JSONField）：

```json
[
  {"name": "token", "path": "$.data.token"},
  {"name": "user_id", "path": "$.data.user.id"}
]
```

实现：`jsonpath_ng.parse(path).find(response_json)`，取第一个匹配值。

### 8.3 规则引擎（AI 用例生成）

位置：`generator/rule_engine.py`

不依赖 LLM，基于正则/关键词匹配需求文本中的字段名（如"手机号"、"邮箱"、"金额"），匹配到对应的模板生成用例（边界值、必填项、格式校验等）。

### 8.4 LLM 服务

位置：`generator/llm_service.py`

支持两家 LLM Provider：

| Provider | SDK | API 风格 | 配置项 |
|----------|-----|---------|--------|
| 通义千问 (Qwen) | `dashscope` | 原生 SDK | `DASHSCOPE_API_KEY`, `QWEN_MODEL` |
| DeepSeek | `requests` | OpenAI 兼容 | `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL` |

生成模式三种：`rule`（仅规则引擎）、`llm`（仅大模型）、`hybrid`（规则引擎 + LLM 补充）。

### 8.5 通知系统

位置：`test_manager/utils/notification.py`

支持：
- 测试运行完成通知（写库 + 可选邮件）
- 定时任务通知（成功/失败可分别配置）
- SSE 实时推送（`/api/notifications/stream/`）

---

## 9. 部署架构

### 9.1 Docker Compose 服务

```
┌───────────┐    ┌──────────────┐    ┌──────────────┐
│  Nginx    │───▶│  Web         │    │  SQLite      │
│  :80      │    │  Gunicorn    │────│  (卷挂载)    │
└───────────┘    │  :8000       │    └──────────────┘
                 └──────────────┘
                        │
┌───────────┐    ┌──────┴───────┐    ┌──────────────┐
│  Redis    │◀──▶│  Celery      │    │  Celery      │
│  :6379    │    │  Worker      │    │  Beat        │
└───────────┘    └──────────────┘    └──────────────┘
```

### 9.2 entrypoint 启动流程

1. `migrate --noinput` — 数据库迁移（幂等）
2. `collectstatic --noinput` — 静态文件收集
3. 创建默认管理员 `admin/admin123`（如果不存在）
4. 启动 Gunicorn

### 9.3 Celery 配置

- Broker/Backend：Redis
- 自动发现任务：`test_manager.tasks`
- Beat 调度器：`django_celery_beat.schedulers:DatabaseScheduler`
- 内置 Beat 任务：
  - `update_scheduled_tasks_next_run_time` — 每分钟更新下次执行时间
  - `cleanup_old_execution_logs` — 每天清理 30 天前的执行日志

---

## 10. 配置文件与环境变量

`.env` 文件加载方式：`load_dotenv(BASE_DIR / ".env")`（`settings.py`）

### 完整配置清单

| 变量 | 默认值 | 说明 | 必填 |
|------|--------|------|------|
| `DJANGO_DEBUG` | `True` | Debug 模式 | 否 |
| `DJANGO_ALLOWED_HOSTS` | `*` | 允许主机 | 否 |
| `DJANGO_SECRET_KEY` | 内置默认值 | 密钥 | 生产环境必填 |
| `DASHSCOPE_API_KEY` | 空 | 阿里云 Qwen API Key | AI 功能必填 |
| `QWEN_MODEL` | `qwen-plus` | Qwen 模型名 | 否 |
| `DEEPSEEK_API_KEY` | 空 | DeepSeek API Key | DeepSeek 必填 |
| `DEEPSEEK_MODEL` | `deepseek-v4-flash` | DeepSeek 模型名 | 否 |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | Redis 地址 | 异步任务必填 |
| `EMAIL_HOST` | `smtp.qq.com` | SMTP 服务 | 邮件必填 |
| `VERSION` | `v2.2.0` | 版本号 | 否 |

---

## 附录：关键代码定位

| 功能 | 文件（相对项目根） | 关键函数/类 |
|------|--------------------|------------|
| API 测试执行 | `test_manager/utils/httprunner_executor.py` | `execute_test_case()`, `execute_test_suite()`, `replace_variables()` |
| UI 测试执行 | `test_manager/automation/executors/ui_executors.py` | `UITestExecutor`, `UITestExecutor.execute()` |
| Playwright 驱动 | `test_manager/automation/drivers/playwright_driver.py` | `PlaywrightBrowserDriver` |
| 元素定位 | `test_manager/automation/locators/element_locator.py` | `ElementLocator` |
| 异步线程执行 | `test_manager/async_executor.py` | `execute_test_case_async()`, `execute_test_suite_async()` |
| Celery 任务 | `test_manager/tasks.py` | `execute_scheduled_test_suite()`, `execute_ui_test_suite()`, `execute_test_suite_simple()` |
| LLM 调用 | `generator/llm_service.py` | `call_qwen()`, `call_deepseek()`, `generate_test_cases_with_llm()` |
| 规则引擎 | `generator/rule_engine.py` | `parse_requirement_by_rules()` + FIELD_TEMPLATES |
| 用例模型 | `test_manager/model/models.py` | `TestCase`（API+UI 统一表） |
| UI 结果模型 | `test_manager/model/ui_models.py` | `UITestResult`, `UITestStep` |
| 定时任务模型 | `test_manager/model/schedule.py` | `ScheduledTask`, `TaskExecutionLog` |
| 仪表盘 | `test_manager/views/views.py` | `dashboard()` |
| 根路由 | `EasyTesting/urls.py` | URL 配置分发 |
| API 路由 | `test_manager/api/urls.py` | DRF Router |
| 设置文件 | `EasyTesting/settings.py` | 全量配置 |
| Celery 配置 | `EasyTesting/celery.py` | Celery app + Beat 调度 |
