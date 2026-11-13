# AI 生成用例异步化 + 阶段进度 设计文档

日期：2026-11-13
状态：已确认（用户确认三项关键取舍）

## 1. 背景与目标

当前 `generate_cases`（`generator/views.py:784`）是同步请求：点击「生成用例」后 HTTP 请求阻塞在 `call_llm` 上，DeepSeek 单次最长 120s、Qwen 无显式超时。期间页面无任何反馈，用户不知道卡在哪一步，也容易触发浏览器/网关超时。

**目标**：
1. 生成改为后台异步执行，提交请求立即返回。
2. 需求详情页展示生成阶段（排队中 → 调用模型 → 解析响应 → 写入用例 → 完成/失败）与已用时。
3. 同一需求同时只允许一个进行中的生成任务。

**已确认取舍**：
- 执行通道：**后台线程 + DB 状态**（与 test_manager 执行套件同一模式），不引入 Celery 依赖。
- 进度粒度：**阶段式进度**（不做流式输出原文）。
- 展示位置：**需求详情页内嵌进度卡片**，不新增列表页/导航。

## 2. 非目标

- 不改 `call_llm` 为流式（`stream=True`）。
- 不迁移到 Celery；不改 broker/worker 配置。
- 不做生成任务历史列表页。
- 不改规则引擎、导出、技能解析。

## 3. 数据模型

新增 `GenerationTask`（`generator/models.py`，迁移 `0008_generationtask`）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| requirement | FK Requirement, CASCADE, related_name='generation_tasks' | 所属需求 |
| skill_name | Char(100) | 提交时技能名快照（技能删除不影响历史） |
| skill_prompt | Text | 提交时技能提示词快照（线程执行用，不依赖 Skill 行存在） |
| model_label | Char(150) | 展示用，如「DS · deepseek-v4-flash」 |
| model_value | Char(100) | 解析用，形如 `<config_id>:<model>` |
| clear_existing | Bool | 是否「重新生成」 |
| status | Char(20) | pending / running / success / failed |
| stage | Char(30) | queued / calling_model / parsing / saving / done / failed |
| error_message | Text(blank) | 失败原因（截断 2000 字符） |
| cases_created | Int | 实际写入条数 |
| created_by | FK User, SET_NULL, null | 提交人 |
| created_at / started_at / finished_at | DateTime | 时间线 |

属性：
- `stage_label`：阶段中文名（排队中 / 正在调用模型 / 解析模型响应 / 写入测试用例 / 已完成 / 失败）
- `is_active`：status ∈ {pending, running}
- `elapsed_seconds`：started_at 起算，finished_at 优先，无 started_at 返回 0
- `is_stale`：active 且 elapsed_seconds > 600

状态机：

```
pending(queued) → running(calling_model) → running(parsing) → running(saving) → success(done)
                        └────────────── 任一步异常 ──────────────→ failed(failed)
```

`Requirement` 表不加字段。

## 4. 执行流程

### 4.1 提交（`generate_cases` 视图，POST）

1. 校验技能、模型（沿用现有 `_resolve_generation_skill` / `resolve_llm_model`，报错行为不变）。
2. **判死重置**：该需求下 `running` 且 `started_at` 早于 10 分钟、或 `pending` 且 `created_at` 早于 10 分钟的任务，先置为 `failed`（error_message='任务超时未完成，可能已中断，请重试'）。
3. 若仍有进行中任务（pending/running）→ `messages.info('该需求正在生成用例中，请稍候')` 并重定向，不新建任务。
4. 新建 `GenerationTask`（提交时快照 skill_name / skill_prompt / model_label / model_value / clear_existing）。
5. 启动后台线程 `start_generation_task(task.id)`，`messages.info('已提交生成任务…')`，重定向回需求详情页。

### 4.2 线程执行（新文件 `generator/generation_runner.py`）

与 `test_manager/async_executor.py` 同模式：daemon 线程；线程入口先 `connection.close()`，`finally` 再 `connection.close()`。

`run_generation_task(task_id)`（测试中同步直调）：
1. 取任务与需求；置 `running + calling_model + started_at`。
2. 调 `generate_test_cases_with_skill(raw_text, attachment_text, skill_prompt, model_value, stage_callback=...)`；`stage_callback` 把 `'parsing'` 写入任务阶段（`llm_service` 新增可选参数，解析前回调一次）。
3. 有结果：置 `saving`；`transaction.atomic()` 内——若 `clear_existing` 先删旧自动用例，再按标题去重写入（逻辑与现同步版一致，`is_auto_generated=True`）。**「重新生成」的删除移到成功后，LLM 失败不会误删旧用例**（相对现状的行为改进）。
4. 无结果（空列表）：抛 `GenerationError('技能未生成可用用例：模型未返回可解析的 JSON，请检查 API Key、换模型或调整技能提示词')`。
5. 成功：置 `success + done + cases_created + finished_at`。
6. 异常（顶层边界 `except Exception  # aqg: top-level boundary`）：置 `failed + failed + error_message(≤2000) + finished_at`，记 `logger.exception`。

### 4.3 状态接口（新视图 `generation_status`，GET）

`GET /llm/requirements/<req_id>/generation-status/`（`@login_required`），返回该需求**最新**任务：

```json
{
  "exists": true,
  "status": "running",
  "stage": "calling_model",
  "stage_label": "正在调用模型",
  "elapsed_seconds": 12,
  "cases_created": 0,
  "error_message": "",
  "active": true,
  "stale": false
}
```

无任务：`{"exists": false}`。

## 5. 页面交互（`templates/generator/requirement_detail.html`）

视图上下文中增加：
- `latest_generation`：最新任务（无则 None）
- `show_generation_card`：`latest.is_active` 或（failed 且 `finished_at` 在 30 分钟内）
- `generation_active`：`latest.is_active`

渲染：
- **进行中卡片**（黄色边框 + spinner）：阶段文字、已用时、技能名 · 模型名；`data-*` 携带状态接口地址。JS（`{% block extra_js %}`）每 1.5s 轮询：
  - `success` → 停止轮询并 `location.reload()`（新用例入列）
  - `failed` → 停止轮询并 `location.reload()`（服务端渲染红色失败卡片）
  - 其余 → 更新阶段/用时；`stale=true` 时显示「任务可能已中断，可重试」
- **失败卡片**（红色，30 分钟内）：error_message + 「可调整技能/模型后重新生成」
- 任务进行中：「生成用例」按钮禁用（模板内 `{% if generation_active %}disabled{% endif %}`）

`project_detail.html` 的生成入口（POST 同一 URL）行为自动随视图变化，无需改模板。

## 6. 错误与边界

| 场景 | 行为 |
| --- | --- |
| 线程崩溃/进程重启 | 任务停在 running；提交时判死重置；页面 stale 提示 |
| LLM 返回空/不可解析 | 任务 failed，提示检查 Key/模型/提示词；旧用例保留 |
| 保存单条失败 | 记日志跳过该条（沿用现逻辑），其余正常计入 cases_created |
| 重复点击 | 进行中任务存在 → info 提示，不重复创建 |
| 技能/模型被删 | 任务用快照字段执行，不受影响；`resolve_llm_model` 找不到配置时 generate 返回空 → failed（提示换模型） |

## 7. 测试策略

- 模型：默认值、`stage_label`、`is_active`、`elapsed_seconds`、`is_stale`。
- 线程函数（同步直调 `run_generation_task`，mock `generate_test_cases_with_skill`）：
  - 成功路径：状态/阶段/`cases_created`/用例写入
  - `stage_callback` 写入 `parsing` 阶段
  - `clear_existing` 成功时先删后写；LLM 空结果时旧用例保留、任务 failed
  - 异常 → failed + error_message
- 视图：提交建任务并重定向（mock `start_generation_task`）；进行中阻塞；stale 重置后允许提交；无技能/无模型拦截不变。
- 状态接口：无任务、running、success 三种 JSON；未登录 302。
- 模板：进行中渲染卡片且按钮禁用；30 分钟内 failed 渲染错误；超 30 分钟不渲染。

## 8. 影响面

- 新增：`generation_runner.py`、`templates` 改动、迁移 0008、1 条路由。
- 修改：`generator/views.py`（generate_cases 重写 + 状态接口 + 详情上下文）、`generator/llm_service.py`（可选 `stage_callback` 参数，向后兼容）、`requirement_detail.html`。
- 兼容性：`generate_test_cases_with_skill` 新参数带默认值，现有调用与测试不受影响。
