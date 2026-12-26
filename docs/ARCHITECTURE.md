# 架构说明

本项目与《AI 测试平台建设方案》的对应关系如下：**仅业务编排层参考 Django + Celery 技术栈（复用 EasyTesting 的工程经验），其余各层均为独立实现**。

## 分层与模块

```
接入层        frontend/ (Vue 3 + Vite 控制台)  ·  api/ (DRF)  ·  mcp_server/ (JSON-RPC 2.0 stdio/HTTP)
                 ↓
编排层        orchestration/ (Django 4.2 + Celery: Project/Requirement/TestPlan/TaskRun)
                 ↓                    ↓
智能体层      agents/ (6 Agent)  ←  knowledge/ (RAG 混合检索)
                 ↓                    ↑
              model_gateway/ (OpenAI 兼容、脱敏、预算)
                 ↓
执行与证据层  execution/ (契约 YAML + 插件化执行器 + Playwright UI + Mock Registry + 零 LLM 回放)
              evidence/ (三态判定 + 证据包)
              gates/ (门禁规则 + flaky 检测 + 失败聚类 + GateEvaluation + JUnit XML)
              defects/ (P3 探索巡检 + 二次复现自动提单 + 指纹去重 + 变更验证)
```

## 关键设计约束

1. **确定性优先**：CI 回放只执行结构化步骤与断言，`llm_calls` 恒为 0；未接入执行器的动作返回 `unknown`，绝不静默判通过。
2. **三态判定**：`pass / fail / unknown`。证据缺失或不足返回 `unknown`，门禁不放行。
3. **用例即契约**：`ai-easytesting/v1` YAML，可导出进 Git 评审；AI 生成物统一 `status=draft`，必须人工审阅。
4. **可插拔执行器**：`execution.registry.register_executor(action, executor)` 可扩展 UI / 单测 / 压测执行器；未注册动作走 `UnsupportedExecutor`。
4a. **离线确定性回放**：`execution/mocks.py` 按 method + path + query/params + body 的规范化指纹录制/匹配 HTTP 快照（与 host/port 无关），自动录制时脱敏敏感响应头与字段且仅录 2xx/3xx；`mock` 模式未命中返回 `unknown` 且禁止联网；`manage.py ai_ci_gate` 默认 `mock` 模式回放仓库内 YAML 契约并产出 JUnit 与 CI 退出码（0/1/2）。
4b. **UI 回放与实时自愈**：`execution/ui_executor.py` 用 Playwright 无头 Chromium 真实执行 `ui_click`/`ui_fill`/`ui_assert`/`wait`，一次回放复用单个 `PlaywrightSession` 并在退出时用 `stop()` 释放事件循环；证据统一脱敏（URL、变量、DOM 文本、控制台、断言实际值、错误文本），截图路径经清洗与目录边界校验且默认关闭；仅允许 http/https，`file://` 需显式开启 `AIQA_UI_ALLOW_FILE`。无 `base_url`、离线模式或浏览器不可用一律 `unknown`。`HealerAgent` 按 `xpath → text → ocr → image → llm` 五级降级链实时校验候选定位器，当前仅 `xpath`/`text` 两级已实现（要求唯一可见命中），`ocr`/`image`/`llm` 始终标记 `unavailable`；只有实时命中才输出 `verified=true` 且仍保留 `review_required=true`；探索序列只编译为 `status=draft` 契约，不直接执行。
4c. **诊断与 flaky 检测**：`gates/rules.py` 的 `flaky_from_evidence` 在最近 `AIQA_ANALYSIS_HISTORY_LIMIT`（默认 200）条证据包窗口内统计同一契约同时出现 pass 与 fail 的比例（排除 unknown），`failure_clusters_from_evidence` 复用 `classify_failure` 聚类失败根因；`POST/GET /api/v1/analysis/` 输出 `flaky`、`clusters` 与 `metrics`。门禁 pass/fail/unknown 基于每契约最新证据包，flaky 显式在同一快照/全量窗口口径下传入，两种统计范围互不混淆。
5. **模型网关护栏**：出网前 `redact_sensitive` 脱敏敏感字段；`BudgetGuard` 限制单次运行 token；未配置模型时 Generator 明确返回 `unknown`。
6. **知识层可替换**：默认本地哈希向量 + 关键词混合检索，零外部依赖；配置 `AIQA_QDRANT_URL` 后可平滑切换向量库。

## 契约示例

```yaml
schemaVersion: ai-easytesting/v1
id: TC-AUTH-001
title: 登录成功返回令牌
priority: P0
source: manual
status: draft
traceability: {requirement_id: 1}
steps:
  - action: api_request
    name: 提交登录
    method: POST
    url: /api/login
    body: {username: demo, password: secret}
    expect: {status_code: 200, json_path: token}
    extract: {auth_token: token}
```

4d. **P3 探索与缺陷闭环**：`defects/service.py` 将探索动作编译为 `status=draft` 待审契约且绝不自动执行；回放仅覆盖已审阅/生效契约（`contract_ids` 字符串编号 / `goal` 匹配 / 角色优先级），零 LLM 确定性执行；首次失败后强制二次复现确认，仅两次均 `fail` 且非 `env_issue` 才由 `auto_triage_defect` 以 256-bit 指纹去重提单，证据、复现步骤与巡检记录全链路脱敏，重复命中原子累加 `occurrences` 并重开已修复缺陷。`verify_change` 为编码 Agent 提供仅基于本次回放证据的回放 + 门禁 + JUnit 自助验证入口。

4e. **P3-B AI 应用评测**：`evaluation/` 将评测集/用例/线上 trace 纳入三态判定体系。默认零 LLM，按 rubric 与红队安全规则确定性执行；可选 LLM-as-Judge 仅作评分信号且 fail-closed，绝不覆盖确定性失败；扫描完整原始输出后全链路脱敏落库，trace 安全命中标记在更新时合并保留；`trace_regression` 仅与同口径最近一次基线比较 `pass_rate_delta`。门禁与 JUnit 仅基于本次评测结果。

4f. **Web 控制台接入**：`frontend/` 采用 Vue 3 + Vite + Vue Router，构建产物 `frontend/dist/` 由 `aiqa/urls.py` 的 `console` 视图在根路径托管（开发期 Vite 代理 `/api` 与 `/health`）。由全局项目选择器统一驱动 `project_id` 作用域并在切换时重建视图；`/agent-runs/` 与 `/agents/run/` 均按项目过滤，MCP 浏览器强制锁定 `project_id` 为当前项目并区分 `isError` 与 JSON-RPC `error`；三态色标固定 pass=绿、fail=红、unknown=灰并始终展示中文文案，写操作统一转发 CSRF Token 且显式显示后端错误详情。

## MCP 工具（18 个）

`validate_contract` · `replay_contract` · `evaluate_gate` · `diagnose_failures` · `list_contracts` · `get_contract` · `get_evidence` · `retrieve_knowledge` · `generate_contract` · `compile_exploration` · `run_exploration` · `list_defects` · `create_defect` · `verify_change` · `create_eval_dataset` · `add_eval_case` · `run_eval` · `get_eval_result`

```json
{"mcpServers": {"ai-easytesting": {"command": "python", "args": ["manage.py", "ai_mcp_server"], "cwd": "<项目根目录>"}}}
```
