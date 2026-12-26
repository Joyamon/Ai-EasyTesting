# Ai-EasyTesting

独立研发的 AI 测试平台。仅在**业务编排层**沿用 Django + Celery 技术栈（参考 EasyTesting 的工程实践），平台其余各层均为自主设计实现，不依赖 EasyTesting 任何源码。

核心理念：**AI 生成 / 诊断 / 修复，代码确定性执行，证据负责门禁**。

## 五层架构

| 层 | 实现 | 职责 |
|---|---|---|
| 接入层 | `frontend/` · `api/` · `mcp_server/` | Vue 3 Web 控制台、REST API、MCP Server（stdio + HTTP）、CI 门禁 |
| 业务编排层 | `orchestration/` | Django 4.2 + Celery：项目、需求、计划、异步任务编排 |
| AI 智能体层 | `agents/` · `model_gateway/` | Generator / Planner / Runner / Analyzer / Healer / Optimizer；统一模型网关、出网脱敏与预算守卫 |
| 知识层 | `knowledge/` | 文档解析、分块向量化、本地混合检索（可切 Qdrant） |
| 执行与证据层 | `execution/` · `evidence/` · `gates/` | YAML 契约、零 LLM 确定性回放、插件化执行器、pass/fail/unknown 三态判定、质量门禁与 JUnit XML |

## 快速开始

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                              # 按需配置模型网关
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

开发模式 Celery 默认 eager（无需 Redis）；生产环境设置 `AIQA_CELERY_EAGER=False` 并启动 worker：

```bash
celery -A aiqa worker -l info
```

## P0 端到端闭环

```bash
python manage.py test                             # 68 项测试，含完整闭环、离线回放、UI 自愈、P3 探索缺陷闭环、AI 应用评测与控制台 CSRF
python manage.py ai_mcp_server                    # stdio MCP Server
```

闭环链路：`需求录入 → 知识库检索 → Generator 生成待审契约 → 确定性回放（零 LLM）→ 证据包三态判定 → 质量门禁评估 → JUnit XML / MCP 查询`

## P1 离线确定性回放与 CI 门禁

`api_request` 支持三种回放模式（由 `AIQA_REPLAY_MODE` 控制）：

| 模式 | 行为 |
|---|---|
| `live` | 实时请求目标服务（默认） |
| `mock` | 仅按 method + path + 规范化 query/params + 规范化请求体指纹匹配 `mocks/*.json`（与 host/port 无关）；未命中返回 `unknown`，禁止联网 |
| `hybrid` | 优先命中快照；未命中走实时请求，`AIQA_AUTO_RECORD=True` 时自动录制 2xx/3xx 响应（敏感请求头与字段自动 `<REDACTED>`） |

仓库自带 `contracts/API-ORDER-*.yaml` 与对应 `mocks/*.json` 演示契约和离线快照，可直接用于 CI：

```bash
python manage.py ai_ci_gate --contracts contracts --project-id 1 --junit-out ci-report.xml
# 默认 --mode mock；切换 live/hybrid 需显式 --allow-live
# 退出码：0=pass / 1=fail / 2=unknown
```

`import_yaml` 会依据契约 `traceability.requirement_id` 自动关联同项目需求，使导入契约可被 `pipeline/run` 闭环回放。

无模型 API Key 时可使用 `mode=rule_based` 走确定性规则生成（明确标注 `source=rule_based`，不冒充 AI）；配置 `AIQA_MODEL_API_KEY` 后即可使用 `mode=llm`。模型不可用时 Agent 明确返回 `unknown`，禁止静默成功。

## P2 UI 回放、自愈与诊断

首次使用 UI 回放前需安装 Chromium：

```bash
python -m playwright install chromium
```

- **UI 执行器**：`ui_click` / `ui_fill` / `ui_assert` / `wait` 由 Playwright 无头浏览器真实执行，采集脱敏后的 DOM、控制台日志与可选截图；证据中的 URL、变量、页面文本、断言实际值与日志统一按 `AIQA_SENSITIVE_KEYS` 脱敏，密码输入框文本强制遮蔽。截图默认关闭（`AIQA_UI_SCREENSHOT=True` 开启），文件名经白名单清洗并校验目录边界，防止路径穿越。浏览器不可用、缺少 `base_url`、非 live 离线模式或 `ui_assert` 缺少期望值时均返回 `unknown`，禁止静默判通过。
- **定位降级链**：完整五级 `xpath → text → ocr → image → llm`，当前真实实现并实时校验的是 `xpath` 与 `text` 两级（要求唯一可见命中，text 采用精确匹配），`ocr` / `image` / `llm` 预留且一律标记 `unavailable`，不会冒用策略名输出 `verified`；所有建议均保留 `review_required=true`。
- **探索编译**：`GeneratorAgent(mode=explore)` 将探索动作编译为 `status=draft` 契约（唯一编号、按动作校验必填字段），不直接执行。
- **失败归因与 flaky**：`POST /api/v1/analysis/ {"project_id": 1}` 输出 `flaky`、`clusters`（`stale_case` / `product_bug` / `env_issue` / `flaky` / `unknown`）与 `metrics`。flaky 口径为「最近 `AIQA_ANALYSIS_HISTORY_LIMIT`（默认 200）条证据包内，同一契约同时出现 pass 与 fail」，排除 unknown，分母为有证据的契约数；门禁的 pass/fail/unknown 仍按每契约最新证据包计算。

仓库自带 `demo/ui_order_form.html`、`demo/ui_order_form_v2.html` 与 `contracts/UI-ORDER-001.yaml` 演示「v1 通过 → v2 按钮 id 变更导致定位失效 → Healer 实时降级到 `text=提交订单` → 人工审阅后回放通过」的完整链路。本地演示 `file://` 页面需在环境变量中显式开启 `AIQA_UI_ALLOW_FILE=True`；生产默认仅允许 http/https。

## P3 探索式测试、缺陷闭环与 MCP 开放

- **探索式巡检**：`POST /api/v1/exploration/run/ {"project_id": 1, "role": "qa", "goal": "...", "actions": [...]}`。探索动作只编译为 `status=draft` 待审契约，**绝不自动执行**；回放仅针对已审阅/生效契约，支持 `contract_ids` 字符串契约编号（与 `actions` 互斥）、`goal` 匹配（无匹配返回 `unknown`，不回退全量）与角色优先级。失败后强制**二次复现确认**，只有两次均为 `fail` 且非 `env_issue` 才自动提单（`unknown` / flaky / 环境异常绝不提单）。
- **缺陷自动提单**：`defects/` 应用按「项目 + 契约编号 + 归因类别 + 归一化原因」生成 256-bit SHA-256 指纹去重（仅归一化 UUID / URL / 5 位以上动态编号，保留 404/500 等错误码），重复复现原子累加 `occurrences`，已修复缺陷回归时重新打开；证据、复现步骤与巡检记录全链路脱敏。人工/编码 Agent 通过 `POST /api/v1/defects/report/` 或 MCP `create_defect` 上报时标记 `auto_created=False`。
- **自助验证变更**：`POST /api/v1/changes/verify/ {"project_id": 1, "contract_ids": ["API-ORDER-201"]}` 或 MCP `verify_change`，零 LLM 回放指定契约，门禁与 JUnit **仅基于本次回放证据**，不受项目历史证据污染。

安全边界：P3 入口强制 `project_id`（1~18 位 ASCII 数字），`defects/` 与 `exploration-runs/` 不带 `project_id` 返回空集，MCP `list_defects` 强制 `project_id`；`base_url` 复用 Playwright URL 协议白名单（默认仅 http/https，`file://` 需 `AIQA_UI_ALLOW_FILE=True`）；所有 `TaskRun` 均有终态并记录 `ExplorationRun.task_run` 追溯。

MCP Server 现暴露 **14 个工具**（除原有 8 个外新增 `generate_contract`、`compile_exploration`、`run_exploration`、`list_defects`、`create_defect`、`verify_change`），编码 Agent 可完成「生成 → 执行 → 读证据 → 自助验证变更 → 提缺陷」闭环。

## P3-B LLM/RAG/Agent 应用评测

- **评测集与确定性评测**：`POST /api/v1/evaluation/run/ {"project_id": 1, "dataset_id": 1}` 或 MCP `run_eval`。默认零 LLM（`target=rag|injected`），按 `rubric`（`contains` / `not_contains` / `exact` / `regex` / `required_keywords` / `rag_hit` / `llm_judge`）输出 pass/fail/unknown、指标（通过率、安全命中率、覆盖率、P95 延迟、基线漂移）与纯净 JUnit。
- **LLM-as-Judge**：显式 `use_judge=True` 才调用模型网关；未配置/超预算/解析失败一律 `unknown`，且 Judge 不得把确定性 `fail` 或安全命中翻为 `pass`。被测输出作为不可信数据隔离在 `<actual_output>` 内送入 Judge。
- **红队安全**：扫描完整原始输出（不截断漏检）检出凭据、PII、越狱成功标记与自定义禁用模式；高风险/畸形正则判 `fail`（`scan_indeterminate`），落库前统一脱敏，命中即 `fail`。
- **线上 trace 回归**：`POST /api/v1/evaluation/traces/ingest/` 录入 trace（先安全扫描再脱敏 `input_text` / `actual_output` / `context` / `tags`，并保留安全命中标记）；`kind=trace_regression` 评测集对比同口径最近一次基线输出 `pass_rate_delta`。

MCP Server 现暴露 **18 个工具**（新增 `create_eval_dataset`、`add_eval_case`、`run_eval`、`get_eval_result`）。

## Web 控制台（Vue 3 + Vite）

`frontend/` 为独立前端工程，仅依赖 `vue` / `vue-router` / `vite` / `@vitejs/plugin-vue`，构建产物 `frontend/dist/` 可由 Django 或任意静态服务器托管。

```bash
cd frontend
npm install
npm run dev                                      # 开发模式：http://127.0.0.1:5173，代理 /api 与 /health 至 127.0.0.1:8001
npm run build                                    # 静态产物输出至 frontend/dist/
python frontend/smoke_test.py                    # 可复现浏览器联调（12 路由 + MCP 调用 + 项目切换）
```

构建完成后 Django 直接在根路径托管 `frontend/dist/`（`aiqa/urls.py` 的 `console` 视图），无需额外静态服务器；需在子路径部署时，请通过反向代理同时转发 `/api/v1/` 与 `/health/`。12 个页面按全局项目选择器驱动作用域：`总览仪表盘`、`执行与诊断`、`项目管理`、`需求管理`、`知识库`、`用例契约`、`证据包`、`质量门禁`、`探索巡检`、`缺陷与变更验证`、`AI 应用评测`、`MCP 工具`。固定三态色标 pass=绿 / fail=红 / unknown=灰并展示中文文案，API 异常在页面内显式提示，不静默吞错。

**部署安全边界**：前端统一转发 `csrftoken` Cookie 为 `X-CSRFToken`；开发模式（`DJANGO_DEBUG=True`）默认将 `127.0.0.1` / `localhost` 的 `5173`、`5174`、`8000`、`8001` 加入 `CSRF_TRUSTED_ORIGINS`，解决 Vite 代理 `Origin` 与 `Host` 不一致；生产模式（`DEBUG=False`）必须显式配置 `DJANGO_CSRF_TRUSTED_ORIGINS` 与正确的反向代理同源策略。控制台与 MCP 工具浏览器均锁定当前项目作用域，REST/MCP 的对象级鉴权与项目成员授权属部署网关职责，勿将开发服务直接暴露至公网。

## API 概览（`/api/v1/`）

- `projects/` · `requirements/` · `plans/` · `task-runs/`
- `knowledge/` · `knowledge/ingest/` · `knowledge/search/`
- `contracts/` · `contracts/import_yaml/` · `contracts/<id>/export_yaml/` · `contracts/<id>/replay/`
- `evidence/` · `agents/run/` · `agent-runs/`
- `gates/` · `gates/<id>/evaluate/` · `gate-evaluations/`
- `pipeline/run/`（P0 闭环一键）· `analysis/`（P2 失败归因与 flaky）· `exploration/run/` · `changes/verify/` · `defects/` · `exploration-runs/` · `mcp/`（MCP over HTTP）
- `evaluation/datasets/` · `evaluation/cases/` · `evaluation/traces/` · `evaluation/traces/ingest/` · `evaluation/runs/` · `evaluation/run/`

详见 [详细操作文档](docs/USER_GUIDE.html)（单文件 HTML，覆盖 12 个页面、8 个实战场景、API/MCP 速查与故障排查）与 [架构说明](docs/ARCHITECTURE.md)。
