# LLM 页面化配置设计

**日期**：2026-11-13
**范围**：`generator` 应用（模型配置管理 + 生成流水线），`EasyTesting/settings.py`

## 背景与目标

目前 LLM 的供应商、API Key、模型清单、默认模型都写在 `.env` / settings.py（`DASHSCOPE_API_KEY`、`QWEN_MODEL`、`DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`LLM_DEFAULT_MODEL`）。换模型或换 Key 需要改配置文件并重启，无法多人共用一套部署。

目标：

1. 在页面新增「模型配置」管理：按供应商 + API Key 维护多条配置，按 API Key 从供应商 `/models` 接口拉取可用模型，支持设默认、启停、编辑、删除、测试连通。
2. 生成用例时的模型下拉来自数据库，不再来自 settings 内置清单。
3. settings.py 删除 LLM 配置块，`.env` 中相关行由用户自行清理。

已确认决策：

- 多条配置 + 一条默认（不做单条全局配置）。
- 模型清单按 API Key 自动拉取（qwen 用 dashscope 兼容模式 `/v1/models`，deepseek 用 OpenAI 兼容 `/models`）。
- API Key 明文存库，列表页掩码显示（前 4 + 后 4）。
- 现有 `.env` 配置直接丢弃，用户在页面重新配置；不做自动迁移。

## 非目标

- 不做供应商插件化，供应商枚举写死 `qwen` / `deepseek`，新增供应商需改代码。
- 不做 API Key 加密存储、不做权限隔离（沿用 login_required）。
- 不做异步拉取、模型用量统计。

## 数据模型

`generator/models.py` 新增 `LLMConfig`：

| 字段 | 类型 | 说明 |
|---|---|---|
| name | CharField(100, unique) | 配置名称，如「我的 DeepSeek」 |
| provider | CharField(20, choices) | `qwen` / `deepseek` |
| api_key | TextField | 明文存库，列表掩码显示 |
| base_url | CharField(500, blank) | deepseek 可填第三方中转；qwen 留空走 dashscope SDK 默认 |
| models | JSONField(list) | 已入库的模型名列表（拉取或手填） |
| is_default | BooleanField(default=False) | 全表唯一默认；切换默认在事务内重置其它行 |
| is_active | BooleanField(default=True) | 启用/停用 |
| created_by | FK User SET_NULL | 创建人 |
| created_at / updated_at | DateTime | 时间戳 |

属性：`masked_api_key`（前 4 `****` 后 4，不足 8 位全部掩码）。

迁移：`generator/migrations/0007_llmconfig.py`。

## 页面与路由

新菜单「模型配置」（侧边栏「AI 与工具」组，紧跟技能库），路由前缀 `/llm/configs/`：

- `configs/`（GET）：配置列表卡片 —— 供应商徽标、名称、掩码 Key、模型数、默认/停用标记、模型清单展示。
- `configs/create/`、`configs/<id>/edit/`：表单（供应商、名称、API Key、Base URL、模型清单多行文本）。API Key 编辑框留空表示不修改（编辑不回显明文）。
- `configs/<id>/toggle/`（POST）：启用/停用。停用默认配置时自动把默认转移到下一条启用配置（无则置空默认）。
- `configs/<id>/default/`（POST）：设为默认。
- `configs/<id>/fetch-models/`（POST）：用表单/库中 Key 调供应商 `/models`，成功后合并进 models 并提示拉取数量；失败回显错误原因。
- `configs/<id>/test/`（POST）：用该配置发一条极短 chat（max_tokens≈5），成功/失败写 messages。
- `configs/<id>/delete/`（POST）：删除；删默认配置后默认转移到剩余启用配置首条。

样式参照技能库页（上传卡片 + 列表卡片）。

## 生成流水线改造

`generator/llm_service.py`：

- `get_llm_model_options()`：改为查库 —— 对每条启用配置、每个模型生成 `{value: '<config_id>:<model>', label: '<name> · <model>', provider, model, config_id}`。
- `resolve_llm_model(value)`：解析 `<config_id>:<model>`；无效/缺失时回退默认配置的第一个模型；无启用配置或无默认时返回 `None`（不再静默回退 qwen-plus）。
- `call_qwen(prompt, api_key, model)` / `call_deepseek(prompt, api_key, base_url, model)`：显式传参，不再读 settings；Key 缺失抛/记错误返回 `''`。
- `generate_test_cases_with_skill(..., model)`：resolve 为 `None` 时返回 `[]`；调用处把 `model` kwarg 传 resolved value。
- 新增 `list_provider_models(config)`：qwen → GET `https://dashscope.aliyuncs.com/compatible-mode/v1/models`（Bearer Key）；deepseek → GET `{base_url}/models`；解析 OpenAI 风格 `data[].id`，失败抛 `ValueError` 带原因。
- 新增 `test_llm_config(config, model='')`：发一条 "ping" 极短请求，返回 `(ok, message)`。

`generator/views.py`：

- `requirement_detail`：`llm_model_options` 来自 `get_llm_model_options()`；无启用配置时下拉置灰并提示去「模型配置」。
- `generate_cases`：POST 的 `model` 经 resolve；`None` 时 `messages.error('尚未配置可用大模型，请先到模型配置页添加')` 并 redirect，不调用 LLM。

`EasyTesting/settings.py`：删除整个 LLM 块（保留 `VERSION`）。

## 错误处理

- 无启用配置 / 无默认配置：生成时报错引导；需求页下拉禁用。
- 拉取模型失败（Key 无效、网络、供应商报错）：`messages.error` 回显状态码/原因。
- 测试连通失败：同上。
- Key 掩码展示，任何页面不回显完整明文。

## 测试

- 模型配置 CRUD：创建、编辑（空 Key 不改）、删除、启停、设默认唯一性（设 A 默认后 B 自动取消）。
- 掩码：长 Key 前 4 后 4；短 Key 全掩码。
- 拉取模型：mock requests.get 验证 qwen/deepseek 的 URL 与鉴权头；失败分支。
- 测试连通：成功/失败消息。
- resolve：`'id:model'` 命中；无效值回退默认；无配置返回 None。
- 需求页：含 `name="model"` 下拉来自 DB；无配置时禁用。
- 生成：所选配置+模型传入 `generate_test_cases_with_skill`；无配置不调 LLM 并提示。
- 改造既有 `LLMModelServiceTests`（原 patch settings 的用例改走数据库/显式传参）。
