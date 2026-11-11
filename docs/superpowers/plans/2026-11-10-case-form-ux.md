# API 用例录入减负（表单折叠 + 项目公共配置）实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 项目级公共请求头/公共断言在执行时动态合并（免重复填写），用例表单重组为五分区手风琴（缩短视觉长度）。

**Architecture:** Project 模型加两个 JSON 字段；执行器 `httprunner_executor.py` 在组装请求/求值断言处插入纯函数合并（公共头 + 用例头，用例覆盖；公共断言与用例断言都执行，失败消息带来源前缀）；公共配置在独立页面维护；用例表单模板用 Bootstrap collapse 包五个分区，视图传入徽标计数。

**Tech Stack:** Django 4.2、Bootstrap 5 collapse、既有 TestCaseForm 清洗模式、Playwright 验收。

**Spec:** `docs/superpowers/specs/2026-11-10-case-form-ux-design.md`

**提交纪律：所有 Task 不执行 `git add`（真实索引）/`git commit`/`git push`，由用户手动提交。AQG 检查一律用临时 `GIT_INDEX_FILE`。**

**与 spec 的两处实现差异（已在设计层面确认可行，照此实现）：**
1. spec 说公共配置挂在项目详情页「页签」；实际 `project_detail.html` 是卡片式单页、无页签基础设施。改为独立页面 `projects/<pk>/common-config/`，项目详情头部按钮区加「公共配置」入口链接，入口层级等价。
2. spec 说公共配置编辑器复用表格/文本双模式组件；该组件是 `test_case_form.html` 内 1500+ 行内联 JS，抽取为可复用组件属大规模重构。本次用等价 JSON 文本编辑 + 表单校验（保存口径与 spec 一致），表格化编辑明确留作后续。

---

### Task 0: 基线验证与 AQG 台账

**Files:**
- Create: `.aqg/code-construction/case-form-ux.md`

- [ ] **Step 1: 运行执行器相关基线测试**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_models test_manager.tests.test_ownership_contracts test_manager.tests.test_case_list_run_count -v 1
```

Expected: `OK`（全部通过；若有个别既有失败，记入台账 `skipped_checks` 并说明）。

- [ ] **Step 2: 创建 AQG 台账**

```bash
cp "C:/Users/Yafex/.deeppattern/agent-quality-gates/templates/code-construction-ledger.md" .aqg/code-construction/case-form-ux.md
```

编辑台账头部：`task_slug: case-form-ux`、`path: plan`、`created_at` 设为当前 UTC 时间（必须早于第一个文件编辑时间）、`session_agent: claude`。建 Windows 硬链接：

```bash
rm -f .aqg/current_ledger.md
python -c "import os; os.link('.aqg/code-construction/case-form-ux.md', '.aqg/current_ledger.md')"
```

行 1（Pattern Mining）证据：本计划「Architecture」一节列出的 4 个改动点；行 5 先占位，各 Task 完成后回填真实结果。**每次编辑台账后重建硬链接**（临时文件+重命名会断链）。

---

### Task 1: Project 公共配置字段 + 迁移（TDD）

**Files:**
- Modify: `test_manager/model/models.py`（Project 类，7-14 行附近）
- Test: `test_manager/tests/test_project_common_config.py`（新建）
- Create: 迁移文件（makemigrations 生成）

- [ ] **Step 1: 写失败测试**

创建 `test_manager/tests/test_project_common_config.py`：

```python
from django.contrib.auth.models import User
from django.test import TestCase

from test_manager.model.models import Project


class ProjectCommonConfigFieldTests(TestCase):
    """Project.common_headers / common_validation_rules 字段契约。"""

    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='pass12345')

    def test_common_fields_default_empty(self):
        project = Project.objects.create(name='P1', created_by=self.user)
        self.assertEqual(project.common_headers, {})
        self.assertEqual(project.common_validation_rules, [])

    def test_common_fields_roundtrip(self):
        project = Project.objects.create(
            name='P1', created_by=self.user,
            common_headers={'X-Env': 'test'},
            common_validation_rules=[{"eq": ["$.code", 0]}],
        )
        project.refresh_from_db()
        self.assertEqual(project.common_headers, {'X-Env': 'test'})
        self.assertEqual(project.common_validation_rules, [{"eq": ["$.code", 0]}])
```

- [ ] **Step 2: 运行确认 RED**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_project_common_config -v 1`
Expected: `ERROR`（`Project` 无 `common_headers` 参数，TypeError）。

- [ ] **Step 3: 加字段并生成迁移**

在 `test_manager/model/models.py` 的 `Project` 类中，`data = models.JSONField(...)` 行之后加：

```python
    common_headers = models.JSONField(default=dict, blank=True, verbose_name="公共请求头", db_comment="公共请求头")
    common_validation_rules = models.JSONField(default=list, blank=True, verbose_name="公共断言", db_comment="公共断言")
```

Run:

```bash
venv/Scripts/python.exe manage.py makemigrations test_manager --name add_project_common_config
venv/Scripts/python.exe manage.py migrate test_manager
```

Expected: 生成 `00XX_add_project_common_config.py`，migrate 输出 `Applying test_manager.00XX_add_project_common_config... OK`。

- [ ] **Step 4: 运行确认 GREEN**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_project_common_config -v 1`
Expected: `OK`（2 项通过）。

- [ ] **Step 5: 台账回填**

台账行 2（Behavior Lock）：记录测试文件路径、RED 的 TypeError 信息、GREEN 2/2；行 5 记录命令与结果。重建硬链接。

---

### Task 2: 执行器动态合并（TDD 核心）

**Files:**
- Modify: `test_manager/utils/httprunner_executor.py`（headers 构建 308-320 行、断言求值 427-528 行）
- Test: `test_manager/tests/test_project_common_config.py`（追加）

- [ ] **Step 1: 写失败测试（合并纯函数 + 集成）**

在 `test_manager/tests/test_project_common_config.py` 追加（顶部补 import）：

```python
import json
from unittest.mock import MagicMock, patch

from test_manager.model.models import Environment, TestCase as ApiTestCase
from test_manager.utils.httprunner_executor import (
    _execute_with_requests,
    merge_request_headers,
    merge_validation_rules,
)
```

```python
class HeaderMergeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='merger', password='pass12345')
        self.project = Project.objects.create(name='M1', created_by=self.user)

    def make_case(self, **kwargs):
        defaults = dict(
            name='m', project=self.project, request_method='GET',
            request_url='/x', created_by=self.user,
        )
        defaults.update(kwargs)
        return ApiTestCase.objects.create(**defaults)

    def test_case_headers_only_when_no_common(self):
        case = self.make_case(request_headers={'A': '1'})
        self.assertEqual(merge_request_headers(case), {'A': '1'})

    def test_common_and_case_merged_case_wins_on_conflict(self):
        self.project.common_headers = {'A': 'common', 'B': 'common'}
        self.project.save()
        case = self.make_case(request_headers={'A': 'case'})
        self.assertEqual(merge_request_headers(case), {'A': 'case', 'B': 'common'})

    def test_common_only_when_case_empty(self):
        self.project.common_headers = {'B': 'common'}
        self.project.save()
        case = self.make_case(request_headers={})
        self.assertEqual(merge_request_headers(case), {'B': 'common'})

    def test_legacy_invalid_common_headers_ignored(self):
        self.project.common_headers = 'not-a-dict'
        self.project.save()
        case = self.make_case(request_headers={'A': '1'})
        self.assertEqual(merge_request_headers(case), {'A': '1'})


class ValidationMergeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='validator', password='pass12345')
        self.project = Project.objects.create(name='V1', created_by=self.user)
        self.environment = Environment.objects.create(
            name='E', project=self.project, base_url='http://example.test',
        )

    def make_case(self, **kwargs):
        defaults = dict(
            name='v', project=self.project, request_method='GET',
            request_url='/x', created_by=self.user, expected_status_code=200,
        )
        defaults.update(kwargs)
        return ApiTestCase.objects.create(**defaults)

    def _mock_response(self, body):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        resp.json.return_value = body
        resp.text = json.dumps(body)
        return resp

    def test_rules_order_common_first_then_case(self):
        self.project.common_validation_rules = [{"eq": ["$.code", 0]}]
        self.project.save()
        case = self.make_case(validation_rules=[{"eq": ["$.data.id", 1]}])
        self.assertEqual(
            merge_validation_rules(case),
            [
                {"eq": ["$.code", 0]},
                {"eq": ["$.data.id", 1]},
            ],
        )

    @patch('test_manager.utils.httprunner_executor.requests')
    def test_common_rule_failure_marks_failed_with_source_prefix(self, mock_requests):
        self.project.common_validation_rules = [{"eq": ["$.code", 0]}]
        self.project.save()
        case = self.make_case(validation_rules=[])
        mock_requests.request.return_value = self._mock_response({'code': 1})

        result = _execute_with_requests(case, self.environment)

        self.assertEqual(result['status'], 'failed')
        self.assertIn('[公共断言]', result['error_message'])
        sources = {v.get('source') for v in result['validators']}
        self.assertIn('公共断言', sources)

    @patch('test_manager.utils.httprunner_executor.requests')
    def test_case_rule_failure_uses_case_source(self, mock_requests):
        case = self.make_case(validation_rules=[{"eq": ["$.code", 0]}])
        mock_requests.request.return_value = self._mock_response({'code': 1})

        result = _execute_with_requests(case, self.environment)

        self.assertEqual(result['status'], 'failed')
        self.assertIn('[用例断言]', result['error_message'])

    @patch('test_manager.utils.httprunner_executor.requests')
    def test_common_header_variable_replaced_after_merge(self, mock_requests):
        self.project.common_headers = {'Authorization': 'Bearer ${token}'}
        self.project.save()
        case = self.make_case(request_headers={})
        mock_requests.request.return_value = self._mock_response({'code': 0})

        _execute_with_requests(case, self.environment, variables={'token': 'abc'})

        sent_headers = mock_requests.request.call_args.kwargs['headers']
        self.assertEqual(sent_headers['Authorization'], 'Bearer abc')

    @patch('test_manager.utils.httprunner_executor.requests')
    def test_empty_config_execution_unchanged(self, mock_requests):
        case = self.make_case(request_headers={'A': '1'})
        mock_requests.request.return_value = self._mock_response({'code': 0})

        result = _execute_with_requests(case, self.environment)

        self.assertEqual(result['status'], 'passed')
        sent_headers = mock_requests.request.call_args.kwargs['headers']
        self.assertEqual(sent_headers, {'A': '1'})
```

- [ ] **Step 2: 运行确认 RED**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_project_common_config -v 1`
Expected: ImportError（`merge_request_headers` 不存在）。

- [ ] **Step 3: 实现合并函数与接线**

在 `test_manager/utils/httprunner_executor.py` 中，`_increment_test_case_run_count` 函数（约 64-77 行）之后加两个纯函数：

```python
def get_project_common_config(test_case):
    """读取项目公共配置；异常数据按空处理并记 warning。"""
    project = getattr(test_case, 'project', None)
    if project is None:
        return {}, []
    raw_headers = getattr(project, 'common_headers', None)
    raw_rules = getattr(project, 'common_validation_rules', None)
    common_headers = raw_headers if isinstance(raw_headers, dict) else {}
    if raw_headers and not common_headers:
        logger.warning(f"项目 {project.pk} common_headers 格式异常，按空处理: {raw_headers!r}")
    common_rules = raw_rules if isinstance(raw_rules, list) else []
    if raw_rules and not common_rules:
        logger.warning(f"项目 {project.pk} common_validation_rules 格式异常，按空处理: {raw_rules!r}")
    return common_headers, common_rules


def merge_request_headers(test_case):
    """项目公共请求头 + 用例请求头（用例同名覆盖公共值）。"""
    common_headers, _ = get_project_common_config(test_case)
    case_headers = test_case.request_headers
    if isinstance(case_headers, str):
        try:
            case_headers = json.loads(case_headers)
        except json.JSONDecodeError:
            logger.error(f"Invalid headers format: {test_case.request_headers}")
            case_headers = {}
    if not isinstance(case_headers, dict):
        case_headers = {}
    return {**common_headers, **case_headers}


def merge_validation_rules(test_case):
    """公共断言在前、用例断言在后，全部执行。"""
    _, common_rules = get_project_common_config(test_case)
    case_rules = test_case.validation_rules
    if isinstance(case_rules, str):
        try:
            case_rules = json.loads(case_rules)
        except json.JSONDecodeError:
            logger.error(f"Invalid validation rules format: {case_rules}")
            case_rules = []
    if not isinstance(case_rules, list):
        case_rules = []
    return list(common_rules) + list(case_rules)
```

接线 1——headers 构建（约 308-317 行）。把：

```python
        # 准备请求参数
        headers = {}
        if hasattr(test_case, 'request_headers') and test_case.request_headers:
            if isinstance(test_case.request_headers, str):
                try:
                    headers = json.loads(test_case.request_headers)
                except json.JSONDecodeError:
                    logger.error(f"Invalid headers format: {test_case.request_headers}")
            else:
                headers = test_case.request_headers.copy()
```

替换为：

```python
        # 准备请求参数（合并项目公共请求头，用例同名头覆盖公共值）
        headers = merge_request_headers(test_case)
```

接线 2——断言求值（约 431-441 行）。把：

```python
        if hasattr(test_case, 'validation_rules') and test_case.validation_rules:
            validation_rules = test_case.validation_rules

            # 如果验证规则是字符串，尝试解析为JSON
            if isinstance(validation_rules, str):
                try:
                    validation_rules = json.loads(validation_rules)
                except json.JSONDecodeError:
                    logger.error(f"Invalid validation rules format: {validation_rules}")
                    validation_rules = []

            for rule in validation_rules:
```

替换为：

```python
        if hasattr(test_case, 'validation_rules'):
            validation_rules = merge_validation_rules(test_case)

            for rule in validation_rules:
                source = '公共断言' if validation_rules.index(rule) < len(merge_validation_rules(test_case)) - len(
                    (test_case.validation_rules if isinstance(test_case.validation_rules, list) else [])) else '用例断言'
```

**注意：上面这种用 index 判断来源的方式既低效又易错，不要采用。** 正确做法：让 `merge_validation_rules` 返回带来源的元组列表会破坏既有调用方（views.py:458 直接读 `test_case.validation_rules`，不受影响；但本函数只被本文件使用）。改为在 `_execute_with_requests` 内直接构造来源列表——把上面替换块改为：

```python
        if hasattr(test_case, 'validation_rules'):
            _, common_rules = get_project_common_config(test_case)
            case_rules = merge_validation_rules(test_case)[len(common_rules):]
            validation_rules = (
                [(rule, '公共断言') for rule in common_rules]
                + [(rule, '用例断言') for rule in case_rules]
            )

            for rule, source in validation_rules:
```

接线 3——失败消息与 validators 条目的来源标注。在同函数内的断言分支中做 4 处小改：

- eq 分支（约 464-475 行）：`validators.append({...})` 字典内加一行 `"source": source,`；`validation_errors.append(f"Validation failed: expected {path} to be {expected}, got {actual}")` 改为 `validation_errors.append(f"[{source}] Validation failed: expected {path} to be {expected}, got {actual}")`
- contains 分支文本子分支（约 487-497 行）：同上（append 加 `"source": source,`；消息前缀加 `[{source}] `）
- contains 分支 JSONPath 子分支（约 506-517 行）：同上
- contains 分支 JSONPath 异常子分支（约 520-528 行）：append 加 `"source": source,`；两处 `validation_errors.append` 消息前缀加 `[{source}] `

- [ ] **Step 4: 运行确认 GREEN + 关联回归**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_project_common_config test_manager.tests.test_models -v 1
```

Expected: 全部 `OK`（含 Task 1 的 2 项 + 本 Task 10 项 + test_models 既有项）。

- [ ] **Step 5: 台账回填**

行 2 记录 RED（ImportError）/GREEN（12 项）；行 5 记录命令与结果。重建硬链接。

---

### Task 3: 公共配置维护页面（TDD）

**Files:**
- Modify: `test_manager/forms.py`（TestCaseForm 之后追加）
- Modify: `test_manager/views/views.py`（project_edit 之后加视图；顶部 import 补 ProjectCommonConfigForm）
- Modify: `EasyTesting/urls.py`（projects/<int:pk>/common-config/ 路由）
- Create: `templates/test_manager/project_common_config.html`
- Modify: `templates/test_manager/project_detail.html`（header_buttons 加入口链接，12-14 行「编辑」按钮旁）
- Test: `test_manager/tests/test_project_common_config.py`（追加）

- [ ] **Step 1: 写失败测试**

在 `test_manager/tests/test_project_common_config.py` 追加：

```python
from django.urls import reverse


class CommonConfigViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='cfg-admin', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='C1', created_by=self.user)

    def test_get_renders_current_config(self):
        self.project.common_headers = {'X-Env': 'test'}
        self.project.save()
        response = self.client.get(reverse('project_common_config', kwargs={'pk': self.project.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'X-Env')

    def test_post_valid_json_saves(self):
        response = self.client.post(reverse('project_common_config', kwargs={'pk': self.project.pk}), {
            'common_headers_json': '{"X-A": "1"}',
            'common_validation_rules_json': '[{"eq": ["$.code", 0]}]',
        })
        self.assertEqual(response.status_code, 302)
        self.project.refresh_from_db()
        self.assertEqual(self.project.common_headers, {'X-A': '1'})
        self.assertEqual(self.project.common_validation_rules, [{"eq": ["$.code", 0]}])

    def test_post_invalid_json_rejected(self):
        response = self.client.post(reverse('project_common_config', kwargs={'pk': self.project.pk}), {
            'common_headers_json': 'not json',
        })
        self.assertEqual(response.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(self.project.common_headers, {})

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(reverse('project_common_config', kwargs={'pk': self.project.pk}))
        self.assertEqual(response.status_code, 302)
```

- [ ] **Step 2: 运行确认 RED**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_project_common_config.CommonConfigViewTests -v 1`
Expected: `ERROR`（reverse 找不到 `project_common_config`）。

- [ ] **Step 3: 实现表单、视图、URL、模板、入口**

**forms.py**——`TestCaseForm` 类结束后追加：

```python
class ProjectCommonConfigForm(forms.Form):
    common_headers_json = forms.CharField(
        label='公共请求头',
        widget=forms.Textarea(attrs={'rows': 6, 'class': 'form-control font-monospace'}),
        required=False,
        help_text='JSON 对象格式，例如 {"Content-Type": "application/json"}',
    )
    common_validation_rules_json = forms.CharField(
        label='公共断言',
        widget=forms.Textarea(attrs={'rows': 6, 'class': 'form-control font-monospace'}),
        required=False,
        help_text='JSON 数组格式，例如 [{"eq": ["$.code", 0]}]',
    )

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.project = project
        if project is not None and 'initial' not in kwargs and not args:
            self.fields['common_headers_json'].initial = json.dumps(
                project.common_headers if isinstance(project.common_headers, dict) else {},
                ensure_ascii=False, indent=2)
            self.fields['common_validation_rules_json'].initial = json.dumps(
                project.common_validation_rules if isinstance(project.common_validation_rules, list) else [],
                ensure_ascii=False, indent=2)

    def clean_common_headers_json(self):
        raw = self.cleaned_data.get('common_headers_json')
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise forms.ValidationError('无效的 JSON 格式')
        if not isinstance(data, dict):
            raise forms.ValidationError('必须是 JSON 对象（key-value 格式）')
        return data

    def clean_common_validation_rules_json(self):
        raw = self.cleaned_data.get('common_validation_rules_json')
        if not raw:
            return []
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise forms.ValidationError('无效的 JSON 格式')
        if not isinstance(data, list):
            raise forms.ValidationError('必须是 JSON 数组')
        return data

    def save(self):
        self.project.common_headers = self.cleaned_data['common_headers_json']
        self.project.common_validation_rules = self.cleaned_data['common_validation_rules_json']
        self.project.save(update_fields=['common_headers', 'common_validation_rules'])
        return self.project
```

**views.py**——确认顶部 import 区有 `from test_manager.forms import ...`，补上 `ProjectCommonConfigForm`；在 `project_edit` 视图（约 155-168 行）之后加：

```python
@login_required
def project_common_config(request, pk):
    project = get_object_or_404(Project, pk=pk)

    if request.method == 'POST':
        form = ProjectCommonConfigForm(request.POST, project=project)
        if form.is_valid():
            form.save()
            messages.success(request, '公共配置已保存，对该项目的所有用例执行生效')
            return redirect('project_common_config', pk=project.pk)
    else:
        form = ProjectCommonConfigForm(project=project)

    return render(request, 'test_manager/project_common_config.html', {
        'form': form,
        'project': project,
    })
```

**EasyTesting/urls.py**——在 `projects/<int:pk>/edit/` 行（约 38 行）之后加：

```python
    path('projects/<int:pk>/common-config/', views.project_common_config, name='project_common_config'),
```

**templates/test_manager/project_common_config.html**——新建：

```html
{% extends 'base.html' %}

{% block title %}公共配置: {{ project.name }} - EasyTesting{% endblock %}

{% block header %}公共配置: {{ project.name }}{% endblock %}

{% block header_buttons %}
<a href="{% url 'project_detail' pk=project.pk %}" class="btn btn-outline-secondary">
    <i class="bi bi-arrow-90deg-left"></i> 返回项目
</a>
{% endblock %}

{% block content %}
<div class="row justify-content-center">
    <div class="col-md-10">
        <div class="card">
            <div class="card-body p-4">
                <div class="alert alert-info">
                    <i class="bi bi-info-circle"></i>
                    保存后对<strong>该项目所有用例（含存量）</strong>的执行生效：请求头自动附加（用例同名请求头覆盖公共值），公共断言与用例断言一起校验。
                </div>
                <form method="post">
                    {% csrf_token %}
                    <div class="mb-4">
                        <label for="{{ form.common_headers_json.id_for_label }}" class="form-label fw-medium">公共请求头</label>
                        {{ form.common_headers_json.errors }}
                        <textarea class="form-control font-monospace" id="{{ form.common_headers_json.id_for_label }}" name="{{ form.common_headers_json.html_name }}" rows="6">{{ form.common_headers_json.value|default:'' }}</textarea>
                        <div class="form-text">{{ form.common_headers_json.help_text }}；支持 ${变量} 占位符</div>
                    </div>
                    <div class="mb-4">
                        <label for="{{ form.common_validation_rules_json.id_for_label }}" class="form-label fw-medium">公共断言</label>
                        {{ form.common_validation_rules_json.errors }}
                        <textarea class="form-control font-monospace" id="{{ form.common_validation_rules_json.id_for_label }}" name="{{ form.common_validation_rules_json.html_name }}" rows="6">{{ form.common_validation_rules_json.value|default:'' }}</textarea>
                        <div class="form-text">{{ form.common_validation_rules_json.help_text }}；断言失败会标记来源「公共断言」</div>
                    </div>
                    <div class="d-flex justify-content-between">
                        <a href="{% url 'project_detail' pk=project.pk %}" class="btn btn-outline-secondary">取消</a>
                        <button type="submit" class="btn btn-primary px-4"><i class="bi bi-check-lg"></i> 保存</button>
                    </div>
                </form>
            </div>
        </div>
    </div>
</div>
{% endblock %}
```

**templates/test_manager/project_detail.html**——`header_buttons` 中「编辑」按钮（约 12-14 行）之后加（`bi-tools` 已在侧边栏使用、字形已验证存在）：

```html
    <a href="{% url 'project_common_config' pk=project.pk %}" class="btn btn-outline-secondary">
        <i class="bi bi-tools"></i> 公共配置
    </a>
```

- [ ] **Step 4: 运行确认 GREEN + check**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_project_common_config -v 1
venv/Scripts/python.exe manage.py check
```

Expected: 全部 `OK`；`System check identified no issues (0 silenced).`

- [ ] **Step 5: 台账回填**

行 2/5 补 RED（reverse NoReverseMatch）/GREEN（4 项视图测试）。重建硬链接。

---

### Task 4: 用例表单折叠分区 + 联动徽标（TDD）

**Files:**
- Modify: `test_manager/views/views.py`（`test_case_create` 约 367-384 行、`test_case_edit` 约 413-425 行）
- Modify: `templates/test_manager/test_case_form.html`（分区重组 + JS）
- Test: `test_manager/tests/test_project_common_config.py`（追加）

- [ ] **Step 1: 写失败测试**

在 `test_manager/tests/test_project_common_config.py` 追加：

```python
from test_manager.model.models import TestCase as ApiTestCase  # 若已有则忽略


class CaseFormBadgeTests(TestCase):
    """用例表单：折叠分区渲染 + 公共配置联动徽标计数。"""

    def setUp(self):
        self.user = User.objects.create_user(username='form-viewer', password='pass12345')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='F1', created_by=self.user)

    def test_create_form_shows_badge_with_common_count(self):
        self.project.common_headers = {'A': '1', 'B': '2'}
        self.project.common_validation_rules = [{"eq": ["$.code", 0]}]
        self.project.save()

        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '执行时自动附加 2 个项目公共请求头')
        self.assertContains(response, '执行时自动校验 1 条项目公共断言')

    def test_create_form_without_common_config_has_no_badge(self):
        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})
        self.assertNotContains(response, '项目公共请求头')
        self.assertNotContains(response, '项目公共断言')

    def test_edit_form_shows_badge(self):
        self.project.common_headers = {'A': '1'}
        self.project.save()
        case = ApiTestCase.objects.create(
            name='f', project=self.project, request_method='GET',
            request_url='/x', created_by=self.user,
        )
        response = self.client.get(reverse('test_case_edit', kwargs={'pk': case.pk}))
        self.assertContains(response, '执行时自动附加 1 个项目公共请求头')

    def test_form_has_five_collapsible_sections(self):
        response = self.client.get(reverse('test_case_create'), {'project': self.project.pk})
        content = response.content.decode()
        for section_id in ('section-basic', 'section-request', 'section-headers', 'section-extract', 'section-validation'):
            self.assertIn(section_id, content)
        self.assertIn('collapse show', content)
```

- [ ] **Step 2: 运行确认 RED**

Run: `venv/Scripts/python.exe manage.py test test_manager.tests.test_project_common_config.CaseFormBadgeTests -v 1`
Expected: 4 项 FAIL（模板无分区 id / 徽标文案）。

- [ ] **Step 3: 视图传入徽标计数**

`views.py` 加小工具函数（放在 `test_case_create` 之前）：

```python
def _common_config_counts(project):
    """项目公共配置数量；无项目或数据异常时返回 0。"""
    if project is None:
        return 0, 0
    headers = project.common_headers if isinstance(project.common_headers, dict) else {}
    rules = project.common_validation_rules if isinstance(project.common_validation_rules, list) else []
    return len(headers), len(rules)
```

`test_case_create`——`return render(...)` 行（约 384 行）改为：

```python
    common_headers_count, common_rules_count = _common_config_counts(getattr(form.instance, 'project', None))
    return render(request, 'test_manager/test_case_form.html', {
        'form': form,
        'title': '新增测试用例',
        'common_headers_count': common_headers_count,
        'common_rules_count': common_rules_count,
    })
```

`test_case_edit`——同样改其 `return render(...)`（约 425 行），`title` 保持 `'编辑测试用例'`：

```python
    common_headers_count, common_rules_count = _common_config_counts(getattr(form.instance, 'project', None))
    return render(request, 'test_manager/test_case_form.html', {
        'form': form,
        'title': '编辑测试用例',
        'common_headers_count': common_headers_count,
        'common_rules_count': common_rules_count,
    })
```

- [ ] **Step 4: 模板重组为五分区手风琴**

`templates/test_manager/test_case_form.html` 的 `{% block content %}` 内，在 `<form ...>` 之后、原「基本信息」`div.row.mb-4`（约 16 行）之前，插入样式块：

```html
<style>
    .section-toggle .section-chevron { transition: transform .2s; display: inline-block; }
    .section-toggle[aria-expanded="false"] .section-chevron { transform: rotate(-90deg); }
    .form-section.has-error { border-color: #dc3545 !important; }
    .common-badge { display: inline-block; padding: 2px 10px; border-radius: 12px; background: #e7f5ff; color: #1971c2; font-size: 12px; font-weight: normal; }
</style>
```

然后把原五个内容块分别包进分区外壳（**块内 HTML 原样保留，只做搬运**）：

**分区 1 — 基本信息**（包原 16-60 行：名称/项目行、分组、描述）：

```html
<!-- ===== 分区 1：基本信息（默认展开） ===== -->
<div class="form-section border rounded mb-3" id="form-section-basic">
    <button type="button" class="section-toggle btn w-100 text-start d-flex justify-content-between align-items-center p-3"
            data-bs-toggle="collapse" data-bs-target="#section-basic" aria-expanded="true">
        <span><i class="bi bi-chevron-down section-chevron"></i> <strong>基本信息</strong></span>
        <span class="text-muted small" data-summary-for="basic"></span>
    </button>
    <div class="collapse show" id="section-basic">
        <div class="p-3 border-top">
            <!-- ★ 原「基本信息」全部内容移到这里（名称/项目 row、分组 mb-4、描述 mb-4） -->
        </div>
    </div>
</div>
```

**分区 2 — 请求设置**（包原 62-91 行请求方式/URL/状态码/执行次数 + 93-162 行请求参数 + 240-343 行请求体格式/JSON/FormData；注意 164-238 请求头、345-419 提取参数不属于本区）：

```html
<!-- ===== 分区 2：请求设置（默认展开） ===== -->
<div class="form-section border rounded mb-3" id="form-section-request">
    <button type="button" class="section-toggle btn w-100 text-start d-flex justify-content-between align-items-center p-3"
            data-bs-toggle="collapse" data-bs-target="#section-request" aria-expanded="true">
        <span><i class="bi bi-chevron-down section-chevron"></i> <strong>请求设置</strong></span>
        <span class="text-muted small" data-summary-for="request"></span>
    </button>
    <div class="collapse show" id="section-request">
        <div class="p-3 border-top">
            <!-- ★ 原「请求方式/URL/预期状态码/执行次数」row、原「请求参数」mb-4、原「请求体格式」+「JSON 请求体」+「Form Data 请求体」移到这里 -->
        </div>
    </div>
</div>
```

**分区 3 — 请求头**（包原 164-238 行；标题行加公共配置徽标）：

```html
<!-- ===== 分区 3：请求头（默认折叠） ===== -->
<div class="form-section border rounded mb-3" id="form-section-headers">
    <button type="button" class="section-toggle btn w-100 text-start d-flex justify-content-between align-items-center p-3"
            data-bs-toggle="collapse" data-bs-target="#section-headers" aria-expanded="false">
        <span>
            <i class="bi bi-chevron-down section-chevron"></i> <strong>请求头</strong>
            {% if common_headers_count %}
                <span class="common-badge ms-2">执行时自动附加 {{ common_headers_count }} 个项目公共请求头</span>
            {% endif %}
        </span>
        <span class="text-muted small" data-summary-for="headers"></span>
    </button>
    <div class="collapse" id="section-headers">
        <div class="p-3 border-top">
            <!-- ★ 原「请求头」mb-4 区块整体移到这里 -->
        </div>
    </div>
</div>
```

**分区 4 — 提取参数**（包原 345-419 行）：

```html
<!-- ===== 分区 4：提取参数（默认折叠） ===== -->
<div class="form-section border rounded mb-3" id="form-section-extract">
    <button type="button" class="section-toggle btn w-100 text-start d-flex justify-content-between align-items-center p-3"
            data-bs-toggle="collapse" data-bs-target="#section-extract" aria-expanded="false">
        <span><i class="bi bi-chevron-down section-chevron"></i> <strong>提取参数</strong></span>
        <span class="text-muted small" data-summary-for="extract"></span>
    </button>
    <div class="collapse" id="section-extract">
        <div class="p-3 border-top">
            <!-- ★ 原「提取参数」mb-4 区块整体移到这里 -->
        </div>
    </div>
</div>
```

**分区 5 — 断言**（包原 421-497 行；标题行加公共断言徽标）：

```html
<!-- ===== 分区 5：断言（默认折叠） ===== -->
<div class="form-section border rounded mb-3" id="form-section-validation">
    <button type="button" class="section-toggle btn w-100 text-start d-flex justify-content-between align-items-center p-3"
            data-bs-toggle="collapse" data-bs-target="#section-validation" aria-expanded="false">
        <span>
            <i class="bi bi-chevron-down section-chevron"></i> <strong>断言</strong>
            {% if common_rules_count %}
                <span class="common-badge ms-2">执行时自动校验 {{ common_rules_count }} 条项目公共断言</span>
            {% endif %}
        </span>
        <span class="text-muted small" data-summary-for="validation"></span>
    </button>
    <div class="collapse" id="section-validation">
        <div class="p-3 border-top">
            <!-- ★ 原「断言」mb-4 区块整体移到这里 -->
        </div>
    </div>
</div>
```

「表单按钮」（原约 499-507 行）保持不动，留在五个分区之后、`</form>` 之前。模态框与 `{% block extra_js %}` 全部不动。

- [ ] **Step 5: 加分区交互 JS**

在 `{% block extra_js %}` 的 `<script>` 内**文件末尾**（`</script>` 之前）追加：

```javascript
    // ===== 表单分区：数量摘要 + 校验错误自动展开 =====
    (function () {
        var fieldIds = {
            headers: '{{ form.request_headers_json.id_for_label }}',
            extract: '{{ form.extract_params_json.id_for_label }}',
            validation: '{{ form.validation_rules_json.id_for_label }}'
        };
        var labels = {headers: '请求头', extract: '提取参数', validation: '断言'};

        function countOf(key) {
            var el = document.getElementById(fieldIds[key]);
            if (!el) return 0;
            try {
                var data = JSON.parse(el.value || (key === 'headers' ? '{}' : '[]'));
                return key === 'headers' ? Object.keys(data).length : data.length;
            } catch (e) {
                return 0;
            }
        }

        function refreshSummary(key) {
            var el = document.querySelector('[data-summary-for="' + key + '"]');
            if (!el) return;
            var n = countOf(key);
            el.textContent = n > 0 ? labels[key] + '（' + n + ' 项）' : '';
        }

        function refreshAll() {
            Object.keys(fieldIds).forEach(refreshSummary);
        }

        document.addEventListener('DOMContentLoaded', refreshAll);
        var form = document.querySelector('form[method="post"]');
        if (form) {
            form.addEventListener('input', refreshAll);
            form.addEventListener('change', refreshAll);
        }

        document.addEventListener('DOMContentLoaded', function () {
            document.querySelectorAll('.form-section').forEach(function (section) {
                if (section.querySelector('ul.errorlist')) {
                    var collapseEl = section.querySelector('.collapse');
                    if (collapseEl && !collapseEl.classList.contains('show')) {
                        bootstrap.Collapse.getOrCreateInstance(collapseEl).show();
                    }
                    section.classList.add('has-error');
                }
            });
        });
    })();
```

- [ ] **Step 6: 运行确认 GREEN + 模板回归**

Run:

```bash
venv/Scripts/python.exe manage.py test test_manager.tests.test_project_common_config test_manager.tests.test_case_list_run_count -v 1
```

Expected: 全部 `OK`。

- [ ] **Step 7: 台账回填**

行 2/5 补 RED（4 项 FAIL）/GREEN 记录。重建硬链接。

---

### Task 5: 回归、浏览器验收与 AQG 收尾

**Files:**
- Modify: `.aqg/code-construction/case-form-ux.md`（补全真实结果）
- 临时文件：`tmp_verify_form.py`（用后删除）

- [ ] **Step 1: test_manager 全量回归**

Run: `venv/Scripts/python.exe manage.py test test_manager -v 1`
Expected: 无新增 failed/error；既有 captcha 基线噪音（`test_captcha_recognizer.py` import pytest）如出现，记入台账 `skipped_checks`。

- [ ] **Step 2: Django check + 迁移检查**

```bash
venv/Scripts/python.exe manage.py check
venv/Scripts/python.exe manage.py makemigrations --check --dry-run
```

Expected: `0 silenced`；`No changes detected`。

- [ ] **Step 3: 启动开发服务器并准备数据**

```bash
venv/Scripts/python.exe manage.py runserver 127.0.0.1:8020 --noreload
```

（后台运行；8010 本机被拦，用 8020。）准备验收数据：

```bash
venv/Scripts/python.exe manage.py shell -c "from django.contrib.auth.models import User; from test_manager.model.models import Project; u,_=User.objects.get_or_create(username='form_verify'); u.set_password('form-verify-123'); u.is_staff=True; u.save(); p,_=Project.objects.get_or_create(name='验收项目', created_by=u); p.common_headers={'X-Env':'test','Authorization':'Bearer \${token}'}; p.common_validation_rules=[{'eq':['\$.code',0]}]; p.save(); print(p.pk)"
```

- [ ] **Step 4: Playwright 浏览器验收**

创建临时 `tmp_verify_form.py`：

```python
from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:8020'

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={'width': 1280, 'height': 900})
    page.goto(f'{BASE}/login/')
    page.fill('input[name="username"]', 'form_verify')
    page.fill('input[name="password"]', 'form-verify-123')
    page.click('button[type="submit"]')
    page.wait_for_load_state('load')
    page.wait_for_url('**/dashboard/**', timeout=10000)

    # 公共配置页
    page.goto(f'{BASE}/projects/1/common-config/')
    page.wait_for_load_state('load')
    assert '公共请求头' in page.content()
    page.screenshot(path='docs/superpowers/evidence/2026-11-10-run-ui-results/common-config-page.png', full_page=True)

    # 新建用例表单：分区与徽标
    page.goto(f'{BASE}/test-cases/create/?project=1')
    page.wait_for_load_state('load')
    content = page.content()
    assert 'section-basic' in content and 'section-validation' in content
    assert '执行时自动附加 2 个项目公共请求头' in content
    assert '执行时自动校验 1 条项目公共断言' in content
    # 折叠区默认收起
    assert not page.locator('#section-headers.show').count()
    assert page.locator('#section-basic.show').count() == 1
    page.screenshot(path='docs/superpowers/evidence/2026-11-10-run-ui-results/case-form-collapsed.png', full_page=False)

    # 点击展开请求头分区
    page.click('#form-section-headers .section-toggle')
    page.wait_for_timeout(300)
    assert page.locator('#section-headers.show').count() == 1
    page.screenshot(path='docs/superpowers/evidence/2026-11-10-run-ui-results/case-form-headers-open.png', full_page=False)

    console_errors = []
    page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' and 'favicon' not in m.text.lower() else None)
    browser.close()

print('form UX verification passed')
```

注意：脚本中项目 pk 以 Step 3 输出为准（上面按 `1` 写，若不同请改 `projects/<pk>/` 与 `?project=<pk>` 两处）。

Run: `venv/Scripts/python.exe tmp_verify_form.py`
Expected: 输出 `form UX verification passed`，evidence 目录下 3 张截图。

- [ ] **Step 5: 清理**

```bash
venv/Scripts/python.exe manage.py shell -c "from django.contrib.auth.models import User; User.objects.filter(username='form_verify').delete()"
rm -f tmp_verify_form.py
```

停掉 dev server。

- [ ] **Step 6: AQG 构建检查（临时索引）**

```bash
export AQG_ROOT="C:/Users/Yafex/.deeppattern/agent-quality-gates" AQG_AGENT=claude AQG_NO_UPDATE_CHECK=1
export GIT_INDEX_FILE="$(pwd)/.aqg/tmp-form-index"
rm -f "$GIT_INDEX_FILE"
git read-tree HEAD
git add test_manager/model/models.py test_manager/utils/httprunner_executor.py test_manager/forms.py test_manager/views/views.py EasyTesting/urls.py test_manager/tests/test_project_common_config.py templates/test_manager/project_common_config.html templates/test_manager/project_detail.html templates/test_manager/test_case_form.html
git add test_manager/migrations/00*add_project_common_config*.py 2>/dev/null || true
venv/Scripts/python.exe "$AQG_ROOT/skills/aqg-code-construction/scripts/aqg_construction_check.py" --mode staged --ledger .aqg/code-construction/case-form-ux.md
unset GIT_INDEX_FILE
rm -f .aqg/tmp-form-index
```

Expected: `decision: PASS`。若 `ledger missing`：先 `ln -sf code-construction/case-form-ux.md .aqg/current_ledger.md`（注意 Windows 用 `python -c "import os; os.link(...)"` 重建硬链接）。

- [ ] **Step 7: 台账补全并复核**

补齐台账行 2/5/6 真实结果；填 **Predicted Objections**（≥5，编号 `1. **Objection**: ...` 格式，每条含存在的 `file:line` 与具体 **Mitigation**）与 **Behavior Contract**（建议 R1 执行合并/R2 来源可区分/R3 配置页保存，场景用 GIVEN/WHEN/THEN，测试行 2 证据加 `covers: R1, R2, R3`）。重建硬链接后重跑 Step 6，Expected: PASS。

- [ ] **Step 8: 最终核对（不提交）**

Run: `git status --short`
Expected: 仅本计划涉及文件的变更 + 用户原有未提交工作。**不要** `git add`（真实索引）/`git commit`/`git push`。

---

## 计划自检

- **Spec 覆盖**：§1 模型→Task 1；§2 执行合并→Task 2；§3 配置页→Task 3；§4 表单折叠+徽标→Task 4；§5 错误处理→Task 2 容错测试 + Task 3 表单校验；§6 测试策略→各 Task TDD；§8 验收标准→Task 5。无缺口。
- **类型/命名一致**：`merge_request_headers` / `merge_validation_rules` / `get_project_common_config` / `_common_config_counts` / `ProjectCommonConfigForm` / `project_common_config`（URL/视图/模板同名）在 Task 2-4 间一致。
- **已知风险**：Task 4 模板搬运量大但无逻辑改动；Step 5 的 JS 用事件委托（input/change 冒泡），不依赖既有同步脚本是否触发事件。
