# Ai-EasyTesting · AI 平台使用说明

## 设计原则

1. **AI 生成，代码执行**：大模型只参与用例生成、失败诊断与候选修复；CI 回放执行结构化契约，零 LLM 调用。
2. **三态判定**：任何结论只能为 `pass / fail / unknown`。证据不完整时返回 `unknown`，门禁不予放行。
3. **用例即契约**：契约以 YAML 落库，可导出进 Git 评审与版本控制，关联需求实现双向追溯。
4. **修复需审批**：自愈建议必须先在实时页面校验通过，再经人工审批才能应用，禁止静默改写业务预期。

## 用例契约格式

```yaml
schemaVersion: ai-easytesting/v1
id: TC-AUTH-001
title: 登录成功返回令牌
priority: P0
source: ai_generated        # ai_generated | manual | recorded | healed
status: draft               # draft | reviewed | active | disabled
traceability:
  requirement_id: 1
steps:
  - action: api_request     # api_request | ui_click | ui_fill | ui_assert | assert | wait | set_var
    name: 提交登录
    method: POST
    url: /api/login
    body: {username: demo, password: secret}
    expect:
      status_code: 200
      json_path: token
    extract:
      auth_token: token
```

`api_request` 步骤由内置确定性回放器执行；UI 动作明确返回 `unknown`，需接入 Playwright 执行器，绝不静默判通过。

## REST API

| 方法与路径 | 说明 |
|---|---|
| `GET/POST /api/ai/contracts/` | 用例契约列表 / 创建 |
| `POST /api/ai/contracts/import_yaml/` | 导入 YAML 契约（`yaml_text`, `project_id`） |
| `GET /api/ai/contracts/<id>/export_yaml/` | 导出 YAML |
| `POST /api/ai/contracts/<id>/replay/` | 零 LLM 确定性回放，生成证据包 |
| `POST /api/ai/contracts/from_requirement/` | 基于 `generator.Requirement` 生成待审契约草案 |
| `GET /api/ai/evidence/` | 证据包查询（支持 `contract_id` / `test_run_id` / `verdict`） |
| `POST /api/ai/agents/run/` | 触发指定 Agent（`agent_type`, `context`） |
| `GET/POST /api/ai/gates/` | 门禁配置 |
| `POST /api/ai/gates/<id>/evaluate/` | 评估门禁并保存结果（支持传 `test_run` 或 `metrics`） |
| `POST /api/ai/clusters/analyze/` | 失败聚类与根因归类 |
| `POST /api/ai/healing/suggest/` | 生成候选定位器修复 |
| `POST /api/ai/healing/<id>/approve/` | 审批应用（仅 `verified=True` 可用） |
| `POST /api/ai/mcp/` | MCP JSON-RPC over HTTP |

## 质量门禁规则

默认规则见 `EasyTesting/settings.py` 的 `AI_PLATFORM.DEFAULT_GATE_RULES`：

| 规则 | 默认阈值 | 违反后判定 |
|---|---|---|
| `min_pass_rate` | 0.95 | `fail` |
| `forbid_p0_failure` | True | `fail` |
| `max_unknown_rate` | 0.05 | `unknown` |
| `require_evidence` / `min_evidence_completeness` | True / 0.9 | `unknown` |
| `max_flaky_rate` | 0.05 | `fail` |
| `min_coverage` | 0.0 | `fail` |

从 `TestRun` 自动汇总指标时，若没有关联证据包，证据完整度为 0，门禁必定返回 `unknown` 并阻断放行。

## MCP Server

向编码 Agent 暴露工具：`validate_contract`、`replay_contract`、`evaluate_gate`、`list_contracts`、`get_contract`、`get_evidence`、`diagnose_failures`。

```bash
python manage.py ai_mcp_server
# 输入：{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}
```

MCP 客户端配置示例：

```json
{
  "mcpServers": {
    "ai-easytesting": {
      "command": "python",
      "args": ["manage.py", "ai_mcp_server"],
      "cwd": "<项目根目录>"
    }
  }
}
```

## CI 集成示例

```yaml
- name: AIQA 契约回放与质量门禁
  run: |
    python manage.py test ai_platform
    # 调用 /api/ai/gates/<id>/evaluate/ 获取 verdict，非 pass 则退出非零
```

## 模块结构

```text
ai_platform/
├── models.py          # 契约、证据、门禁、评估、聚类、自愈、AgentRun
├── contracts.py       # Schema 校验、YAML 导入导出、零 LLM 回放
├── evidence.py        # 证据采集与三态判定
├── agents.py          # 5 类 Agent 编排（复用 generator.llm_service）
├── gates.py           # 门禁规则评估与 JUnit XML
├── mcp_server.py      # JSON-RPC 2.0 / MCP 工具分发
├── api.py / urls.py   # DRF 接口
├── admin.py           # SimpleUI 管理注册
└── management/commands/ai_mcp_server.py
```
