# 架构说明

本项目与《AI 测试平台建设方案》的对应关系如下：**仅业务编排层参考 Django + Celery 技术栈（复用 EasyTesting 的工程经验），其余各层均为独立实现**。

## 分层与模块

```
接入层        api/ (DRF)  ·  mcp_server/ (JSON-RPC 2.0 stdio/HTTP)
                 ↓
编排层        orchestration/ (Django 4.2 + Celery: Project/Requirement/TestPlan/TaskRun)
                 ↓                    ↓
智能体层      agents/ (6 Agent)  ←  knowledge/ (RAG 混合检索)
                 ↓                    ↑
              model_gateway/ (OpenAI 兼容、脱敏、预算)
                 ↓
执行与证据层  execution/ (契约 YAML + 插件化执行器 + Mock Registry + 零 LLM 回放)
              evidence/ (三态判定 + 证据包)
              gates/ (门禁规则 + GateEvaluation + JUnit XML)
```

## 关键设计约束

1. **确定性优先**：CI 回放只执行结构化步骤与断言，`llm_calls` 恒为 0；未接入执行器的动作返回 `unknown`，绝不静默判通过。
2. **三态判定**：`pass / fail / unknown`。证据缺失或不足返回 `unknown`，门禁不放行。
3. **用例即契约**：`ai-easytesting/v1` YAML，可导出进 Git 评审；AI 生成物统一 `status=draft`，必须人工审阅。
4. **可插拔执行器**：`execution.registry.register_executor(action, executor)` 可扩展 UI / 单测 / 压测执行器；未注册动作走 `UnsupportedExecutor`。
4a. **离线确定性回放**：`execution/mocks.py` 按 method + path + query/params + body 的规范化指纹录制/匹配 HTTP 快照（与 host/port 无关），自动录制时脱敏敏感响应头与字段且仅录 2xx/3xx；`mock` 模式未命中返回 `unknown` 且禁止联网；`manage.py ai_ci_gate` 默认 `mock` 模式回放仓库内 YAML 契约并产出 JUnit 与 CI 退出码（0/1/2）。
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

## MCP 工具

`validate_contract` · `replay_contract` · `evaluate_gate` · `diagnose_failures` · `list_contracts` · `get_contract` · `get_evidence` · `retrieve_knowledge`

```json
{"mcpServers": {"ai-easytesting": {"command": "python", "args": ["manage.py", "ai_mcp_server"], "cwd": "<项目根目录>"}}}
```
