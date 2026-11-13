# AI 技能可插拔改造设计

**日期**：2026-11-13
**范围**：`generator` 应用（AI 首页 / AI 项目 / 生成流水线）

## 背景与目标

现有生成流水线由「规则引擎 + LLM」双通道组成：`generator/rule_engine.py` 用关键词模板、数字边界、必填字段规则硬编码生成用例，LLM 再补充。规则引擎场景覆盖差、维护成本高，且与 LLM 输出重复。

目标：

1. 删除规则引擎，生成用例完全由大模型完成。
2. 引入可插拔「技能」：用户上传 Markdown 提示词包，生成时选择一个已启用技能，其正文作为 LLM 指令。
3. AI 首页 / AI 项目做轻量接入：技能库入口、生成区技能下拉，不做大改版。

## 非目标

- 不做上传后自动生成（保留手动点击生成）。
- 不做项目级技能、项目默认技能、技能版本管理、异步任务。
- 不执行用户上传的任何代码。

## 技能格式

支持两种上传形态：单个 Markdown，或 zip 技能包（保留完整目录）。

### 单文件 Markdown

可选 frontmatter：

```markdown
---
name: 边界值优先
description: 侧重边界值与异常场景
---

你是资深测试工程师，请优先覆盖边界值与异常场景……
```

- `name`：技能名称，缺省取文件名（去扩展名），最长 100 字符，全局唯一。
- `description`：可选，最长 500 字符。
- `---` 之后为提示词正文，必填，空正文拒绝。
- 文件编码 UTF-8（容忍 BOM）；单文件 ≤ 100KB；仅接受 `.md`。
- 提示词只拼进 LLM 请求，页面转义展示，不执行、不渲染为 HTML。

### zip 技能包

- 压缩包 ≤ 5MB，解包总量 ≤ 10MB，条目数 ≤ 200；超限拒绝。
- 技能 Markdown 选取优先级：任一层级的 `SKILL.md`（大小写不敏感，多份时取路径最浅者）→ 包内唯一 `.md` → 多个 `.md` 且无 `SKILL.md` 时拒绝并在提示中列出候选文件名。
- 选取与解包均忽略 macOS 垃圾条目（`__MACOSX/`、`._*`）。
- 仅解析选中的 Markdown 作为提示词；包内其余文件（资源、脚本）原样解包到 `MEDIA_ROOT/skill_packages/<uuid>/` 保留，当前不执行、不读取。
- 解包前逐条校验成员路径，拒绝绝对路径、盘符与 `..`（防 zip slip），并断言最终路径仍在目标目录内。

## 数据模型

`generator/models.py` 新增：

| 字段 | 类型 | 说明 |
|---|---|---|
| name | CharField(100, unique) | 技能名称 |
| description | TextField(blank) | 技能描述 |
| prompt_text | TextField | 提示词正文 |
| source_filename | CharField(255, blank) | 原始文件名（追溯用） |
| package_file | FileField(upload_to='skill_packages/', null) | 原始 zip，单文件上传为空 |
| package_dir | CharField(255, blank) | 相对 `MEDIA_ROOT` 的解包目录 |
| package_file_count | PositiveIntegerField(default=0) | 包内文件数 |
| is_active | BooleanField(default=True) | 是否启用 |
| created_by | FK User SET_NULL | 上传人 |
| created_at / updated_at | DateTime | 时间戳 |

`package_files` 属性读取解包目录，返回最多 50 个相对路径供页面展示。

迁移：`generator/migrations/0005_skill.py`、`0006_skill_package_dir_skill_package_file_and_more.py`。

## 页面与路由

- 新增 `templates/generator/skill_list.html`，路由前缀 `/llm/skills/`：
  - `skills/` 列表：上传表单（`.md` / `.zip`）+ 技能卡片（启停、删除、`<details>` 预览提示词；技能包展示文件数与包内文件列表）
  - `skills/upload/`（POST）上传解析
  - `skills/<id>/toggle/`（POST）启用/禁用
  - `skills/<id>/delete/`（POST）删除
- 侧边栏「AI 与工具」组新增「技能库」（`url_name='skill_list'`，前缀 `/llm/skills/`）。
- AI 首页快捷操作区新增「技能库」入口；统计卡保持现有三项。

## 生成流水线

`generate_cases`（POST）字段：`skill`、`model`、`clear`。

- `skill` 为空时使用第一个启用技能（默认技能）；提交的技能不存在或已禁用时报错。
- 无任何启用技能时：`messages.error` 引导去技能库，不调用 LLM。
- 保留「追加 / 重新生成（清空自动生成用例）」语义与按标题去重。

`llm_service` 改造：

- 删除 `generate_test_cases_with_llm(rule_cases=...)` 与未使用的 `generate_test_cases_from_attachment`。
- 新增 `generate_test_cases_with_skill(raw_text, attachment_text, skill_prompt, model)`。
- Prompt 结构：技能正文 → 需求文本/附件（截断 6000 字符）→ 固定 JSON 输出契约（契约放在最后，字段与 `_normalize_case` 一致）。
- 保留 `_extract_json_from_text` / `_normalize_case` / 模型解析逻辑。

## 删除规则引擎

- 删除 `generator/rule_engine.py`。
- `requirement_create` / `requirement_edit` 不再调用 `extract_features`；`Requirement.extracted_features` 字段保留（兼容历史数据），不再写入，不迁移。
- 需求详情删除「识别到的功能点」标签与模式下拉；项目详情删除功能点列与 `mode` 隐藏域，行内生成使用默认技能（按钮提示默认技能名）。

## 错误处理

- 上传：非 md/zip / 超限 / 空正文 / 重名 / 编码错误 / zip 无 Markdown / 多 Markdown 无 `SKILL.md` / 非法路径 → `messages.error` 并留在技能库页。
- 删除技能：校验解包目录位于 `MEDIA_ROOT/skill_packages/` 内后删除目录，并删除原始 zip。
- 生成：无技能、技能无效、LLM 返回空或无法解析 → `messages.error`（不再用成功提示掩盖失败）。

## 测试

- 技能解析：frontmatter / 无 frontmatter 取文件名 / 空正文 / 非 md / 超限 / 重名。
- 技能 CRUD：上传成功入库、启停切换、删除。
- zip 技能包：`SKILL.md` + 资源解包、嵌套 `SKILL.md`（含其它 md 时仍选中）、macOS 垃圾条目忽略、无 Markdown 拒绝、多 Markdown 无 `SKILL.md` 拒绝并列出候选、zip slip 拒绝、超限拒绝、删除清理目录。
- 生成：选中技能提示词进入 LLM 请求；无启用技能不调 LLM 并提示；禁用技能不可用。
- 模板契约：需求详情含 `name="skill"`、不含 `name="mode"` 与「识别到的功能点」。
- 回归 `generator/tests.py` 中引用旧 `mode` 的用例。
