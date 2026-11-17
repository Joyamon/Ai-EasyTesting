# API 用例快速填写设计（cURL 导入 + 试运行反推 + AI 补全）

**日期**：2026-11-17
**范围**：`test_manager`（用例表单、环境模型/表单、三个新端点、两个新工具模块），复用 `generator.llm_service`
**状态**：设计已确认，待实现

## 背景与目标

新增一条 API 用例要手工填 method、URL、请求头、请求体、参数提取、断言，字段多且格式要求高，录入成本大。目标是让用户在用例表单里用三条低成本路径把大部分字段带出来：

1. **cURL 导入**：粘贴抓包得到的 cURL，自动回填 method / URL / headers / body。
2. **试运行反推**：对指定调试环境真实发一次请求，从响应 JSON 字段树勾选生成断言与提取参数。
3. **AI 补全**：基于当前请求信息（可附响应样例）生成断言/提取/描述，预览后写入。

三条路径都只填充表单、不自动保存，最终由用户确认后提交；写入均为「追加去重」，不覆盖已有内容。

## 已确认决策

- cURL 导入只做**表单内单条**，不做列表页批量导入。
- 试运行在弹窗内**选择环境**，仅允许 `allow_debug_requests=True` 的环境；发送前二次确认并展示完整 URL + 方法。
- 反推/AI 生成的结果**追加去重**写入 `validation_rules` / `extract_params`。
- AI 补全放在**表单内**，输入为当前请求信息 + 可选响应样例；未配置 LLM 时降级提示，不报错中断。
- 本期不做 Postman / OpenAPI 批量导入、不做响应持久化、不重做断言编辑器整体。

## 非目标

- 不改变用例执行链路的行为（执行器只做一次无行为变更的重构，见「共享请求构造」）。
- 不解析 cURL 中的文件上传（`-F file=@x`）、客户端证书（`--cert/--key`）、`-k/--compressed` 等参数，只给 warning。
- 不把试运行响应存入数据库或测试报告。
- 不做 AI 结果的自动保存，也不做多轮对话式补全。

## 数据模型

`Environment` 新增一个字段（迁移 `0035`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| allow_debug_requests | BooleanField(default=False) | 允许在用例表单中对本环境发起「试运行」请求 |

默认 `False`，存量环境不受影响；`EnvironmentForm` 的 `fields` 增加该字段，环境表单页加一个勾选项 + 说明文字「允许在用例表单中向本环境发送调试请求（会真实调用接口，可能写入数据）」。

## 模块设计

### 1. `test_manager/utils/curl_parser.py`（纯函数，无 IO）

```python
class CurlParseError(ValueError): ...

def parse_curl(command: str) -> dict:
    """返回 {'method','url','headers','body','body_format','warnings'}"""
```

- 输入处理：合并 `\`+换行的续行；支持单引号、双引号（含 `\"` 转义）与反斜杠续行。
- 支持参数：`-X/--request`、`-H/--header`（可重复，同名后者覆盖）、`-d/--data/--data-raw/--data-binary/--data-urlencode`、`-F/--form`（`key=value`）、`--url`、`-A/--user-agent`（转 header）、`-e/--referer`（转 header）。
- 忽略并产生 warning：`-b/--cookie`、`-u/--user`、`-k/--insecure`、`--compressed`、`--cert`、`--key`、`-F` 中的 `@file` 上传。
- 无 `-X` 时：有 body → `POST`，无 body → `GET`。
- `body_format` 判定：含 `-F` 或 Content-Type 为 `application/x-www-form-urlencoded`/`multipart/*` → `form-data`；否则 `json`。
- body 处理：`json` 下能解析为 dict/list 则存解析结果，否则保留原始字符串（执行器对非 JSON 字符串按 `data` 原样发送，已确认）；`form-data` 下把 `-F` 键值聚成 dict。
- URL 保持原样（可能是完整 URL 或相对路径），由用户自行决定是否改成相对 `request_url`；若与项目 `base_url` 同源，前端提示可去掉域名。

### 2. `test_manager/utils/preview_request.py`

- `build_preview_kwargs(method, url, headers, body, body_format, variables)`：与执行器一致的请求构造（body 仅在 POST/PUT/PATCH 发送、缺省 Content-Type 补齐、变量替换）。
- `perform_preview_request(...)`：`requests.request(..., timeout=15)`；返回
  `{'status_code', 'headers'（dict）, 'body'（JSON 优先，否则文本）, 'elapsed_ms', 'size', 'truncated'}`。
- 响应体超过 512KB 截断（`truncated=True`）；响应头原样返回但前端只展示常用项。
- 不写日志级别的请求头/响应体（沿用执行器现有限制，新增代码不打印）。

**共享请求构造**：把 `httprunner_executor.execute_test_case()` 中构造 `kwargs` 的代码段（约 [httprunner_executor.py:341-440](file:///d:/Joyamon/djangoProject/EasyTesting/test_manager/utils/httprunner_executor.py#L341)）抽成 `prepare_request_kwargs()`，执行器与 preview 共用。该重构行为不变，由现有执行器测试兜底。

### 3. `test_manager/utils/ai_fill.py`

- `generate_assertions(request_summary, response_sample='') -> dict`：
  - 组装 prompt（要求仅返回 JSON：`{"validation_rules": [...], "extract_params": [...], "description": ""}`），调用 `generator.llm_service.call_llm`。
  - 用 `generator.llm_service._extract_json_from_text` 同款容错方式解析。
  - 校验并过滤：规则必须是 `{"eq": [path, expected]}` 或 `{"contains": [path, expected]}`，path 为 `status_code` 或以 `$.` 开头；提取必须是 `{"name": <标识符>, "path": "$..."}`。不合法条目丢弃并计入 `dropped`。
  - 返回 `{'validation_rules', 'extract_params', 'description', 'dropped'}`；无 LLM 配置抛 `AIFillUnavailable`，调用失败抛 `AIFillError`。

## 接口契约

三个端点均 `@login_required` + `@require_POST`，CSRF 保护，返回 JSON。

| 端点 | 请求体 | 响应 | 说明 |
|---|---|---|---|
| `POST /test-cases/parse-curl/` | `{"command": "<curl 文本>"}` | `{success, method, url, headers, body, body_format, warnings}` | 纯解析，无 DB 写入；解析失败 `success=false, error` |
| `POST /test-cases/preview-request/` | `{environment, request_method, request_url, request_headers, request_body, request_body_format}` | `{success, status_code, headers, body, elapsed_ms, size, truncated}` | 服务端校验环境属于当前用户可见项目且 `allow_debug_requests=True`，否则 403 |
| `POST /test-cases/ai-fill/` | `{request_method, request_url, request_headers, request_body, request_body_format, response_sample?, description?}` | `{success, validation_rules, extract_params, description, dropped}` | LLM 未配置 → 400 + 明确文案；超时/解析失败 → 400 + 原因 |

`preview-request` 的权限判定：`Environment.objects.filter(pk=..., project__created_by=request.user, allow_debug_requests=True)`，查不到返回 403，前端提示「该环境未开启调试请求」。

## 前端交互（`templates/test_manager/test_case_form.html`）

### cURL 导入

- 「请求」区顶部加折叠框：textarea +「解析并填入」按钮 + 结果提示区。
- 成功后：设置 method 下拉、URL 输入框、请求体格式单选，然后复用现有的表头/请求体/表单数据行的添加函数逐条填充（先清空对应容器再填，属于用户显式动作）。
- warning 以列表展示在框内，不阻断。

### 试运行

- 请求区加「试运行」按钮（`test_type` 为 api 时显示）。
- 弹窗：环境下拉（页面渲染时只输出该项目 `allow_debug_requests=True` 的环境，无环境时按钮置灰并提示去环境设置开启）+ 最终 URL 预览 + 确认按钮（文案含「会真实发送请求」）。
- 结果区：状态码 + 耗时徽标、响应头折叠、JSON 字段树。
- 字段树每个叶子行提供：`断言相等`（值可编辑）、`断言包含`、`提取变量`（变量名输入，默认字段名）。勾选进入待写入清单，点「写入表单」按追加去重调用现有断言/提取的添加行逻辑并同步文本模式 textarea。
- 状态码区提供「设为期望状态码」按钮（仅建议，用户点击才改）。

### AI 补全

- 只做**一个入口**：放在「请求」区底部的「AI 补全」按钮（与「试运行」并排），弹窗内展示请求摘要、可选粘贴响应样例、说明「需人工确认」。
- 返回后以勾选清单预览（默认全选），确认后同样追加去重写入；`dropped` 非空时提示被丢弃的条目数。
- 未配置 LLM：按钮 disabled + tooltip「未配置模型，请先在 AI 模型配置中设置」。

## 安全与限制

- 试运行是唯一会真实写数据的路径：环境级开关 + 发送前确认 + 服务端强制校验开关，三重限制。
- 超时 15s，响应体 512KB 截断；不落库、不写请求头与响应体日志。
- AI 补全产生的规则必须通过结构校验才写入，避免非法 JSON 破坏执行。
- 三个端点不接受 URL 直连（必须先有环境），因此不引入新的 SSRF 面；base_url 由项目维护者配置，与执行链路信任级别一致。
- 表单页面的权限沿用现状（登录 + 项目下拉只列本人项目）。

## 错误处理

| 场景 | 表现 |
|---|---|
| cURL 为空/无法识别 | 框内红色提示，表单不变 |
| cURL 中不支持的参数 | warning 列表，其余字段照常填充 |
| 环境未开启调试 | 403 → 顶部 warning 横幅（复用统一消息组件） |
| 请求超时/连接失败 | 弹窗内提示原因，保留弹窗可重试 |
| 响应非 JSON | 字段树不可用，展示文本片段 + 仅提供「设为期望状态码」 |
| LLM 未配置/失败 | 400 → 弹窗内提示，表单保持原状 |
| AI 返回条目不合法 | 丢弃该条并在预览中显示 `dropped` 数量 |

## 测试策略

- `curl_parser`：单测覆盖引号/续行/各参数/无 -X 推断/非 JSON body/form 上传 warning/错误输入。
- `preview_request`：mock `requests.request` 验证 kwargs 构造与执行器一致、超时、截断；端点测试验证 `allow_debug_requests=False` 返回 403、非本人项目 403、正常返回结构。
- `ai_fill`：mock `call_llm`，验证 JSON 提取、非法条目丢弃、无配置异常映射为 400。
- 模板契约测试：表单包含三个入口元素；环境下拉只渲染开启调试的环境。
- 浏览器验收：curl 回填、试运行→勾选→写入（追加去重）、AI 预览写入、未开启环境时的禁用态。

## 兼容与回滚

- 唯一模型变更是一个默认 `False` 的布尔字段，回滚只需回退迁移与相关代码。
- `prepare_request_kwargs()` 抽取不改变执行器输出，由既有执行器测试与全量回归验证。
- 前端新增区块使用独立容器与函数，不出现在 `test_type=ui` 的表单里。
