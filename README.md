# Ai-EasyTesting

独立研发的 AI 测试平台。仅在**业务编排层**沿用 Django + Celery 技术栈（参考 EasyTesting 的工程实践），平台其余各层均为自主设计实现，不依赖 EasyTesting 任何源码。

核心理念：**AI 生成 / 诊断 / 修复，代码确定性执行，证据负责门禁**。

## 五层架构

| 层 | 实现 | 职责 |
|---|---|---|
| 接入层 | `api/` · `mcp_server/` | REST API、MCP Server（stdio + HTTP）、CI 门禁 |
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
python manage.py test                             # 20 项测试，含完整闭环
python manage.py ai_mcp_server                    # stdio MCP Server
```

闭环链路：`需求录入 → 知识库检索 → Generator 生成待审契约 → 确定性回放（零 LLM）→ 证据包三态判定 → 质量门禁评估 → JUnit XML / MCP 查询`

无模型 API Key 时可使用 `mode=rule_based` 走确定性规则生成（明确标注 `source=rule_based`，不冒充 AI）；配置 `AIQA_MODEL_API_KEY` 后即可使用 `mode=llm`。模型不可用时 Agent 明确返回 `unknown`，禁止静默成功。

## API 概览（`/api/v1/`）

- `projects/` · `requirements/` · `plans/` · `task-runs/`
- `knowledge/` · `knowledge/ingest/` · `knowledge/search/`
- `contracts/` · `contracts/import_yaml/` · `contracts/<id>/export_yaml/` · `contracts/<id>/replay/`
- `evidence/` · `agents/run/` · `agent-runs/`
- `gates/` · `gates/<id>/evaluate/` · `gate-evaluations/`
- `pipeline/run/`（P0 闭环一键）· `mcp/`（MCP over HTTP）

详见 [架构说明](docs/ARCHITECTURE.md)。
