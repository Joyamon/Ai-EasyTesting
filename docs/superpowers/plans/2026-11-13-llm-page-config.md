# LLM 页面化配置实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **本仓库约定**：git 提交由用户本人执行，计划中不含 commit 步骤；每个 Task 完成后运行 AQG 检查（见 Task 5）。

**Goal:** 新增「模型配置」管理页（供应商 + API Key + 拉取模型 + 默认/启停），LLM 调用与生成下改从数据库读取配置，删除 settings.py 的 LLM 块。

**Architecture:** 新模型 `LLMConfig`（generator 应用）存供应商/Key/Base URL/模型清单/默认/启停；`llm_service` 的选项解析、调用函数改为查库与显式传参；新增拉取模型、测试连通两个动作视图；需求页模型下拉来自数据库；settings 删除 LLM 块。

**Tech Stack:** Django 4.2、SQLite、dashscope SDK（qwen）、requests（deepseek）、既有技能库/MCP 管理页面模式。

**设计文档**: `docs/superpowers/specs/2026-11-13-llm-page-config-design.md`

**关键约定**：
- 模型下拉的 option value 格式为 `'<config_id>:<model>'`（如 `3:deepseek-v4-flash`）。
- `resolve_llm_model(value)` 返回 dict（含 `value/label/provider/model/config_id`）或 `None`（无可用配置，不静默回退）。
- 编辑配置时 API Key 输入框留空 = 不修改。
- 供应商枚举：`qwen` / `deepseek`。

---

### Task 1: LLMConfig 模型 + 迁移

**Files:**
- Modify: `generator/models.py`（在 `Skill` 类之后、`MCPServerConfig` 之前插入新类）
- Create: `generator/migrations/0007_llmconfig.py`（makemigrations 生成）
- Test: `generator/tests.py`

- [ ] **Step 1: 写失败测试**

在 `generator/tests.py` 追加：

```python
class LLMConfigModelTests(TestCase):
    def test_masked_api_key_shows_head_and_tail(self):
        config = LLMConfig(name='DS', provider='deepseek', api_key='sk-abcdef1234567890')
        self.assertEqual(config.masked_api_key, 'sk-a****7890')

    def test_masked_api_key_hides_short_key(self):
        config = LLMConfig(name='Q', provider='qwen', api_key='abc123')
        self.assertEqual(config.masked_api_key, '****')
```

顶部 import 增加 `LLMConfig`（`from generator.models import MCPServerConfig, LLMConfig, Requirement, Skill`）。

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.LLMConfigModelTests -v 1`
Expected: `ImportError: cannot import name 'LLMConfig'`

- [ ] **Step 3: 实现模型**

在 `generator/models.py` 的 `class Skill` 之后插入（`models` 字段放在类内最后一行字段，避免遮蔽后续 `models.xxx` 引用）：

```python
class LLMConfig(models.Model):
    """大模型供应商配置"""

    PROVIDER_QWEN = 'qwen'
    PROVIDER_DEEPSEEK = 'deepseek'
    PROVIDER_CHOICES = [
        (PROVIDER_QWEN, '通义千问'),
        (PROVIDER_DEEPSEEK, 'DeepSeek'),
    ]

    name = models.CharField('配置名称', max_length=100, unique=True)
    provider = models.CharField('供应商', max_length=20, choices=PROVIDER_CHOICES)
    api_key = models.TextField('API Key', blank=True, default='')
    base_url = models.CharField('Base URL', max_length=500, blank=True, default='')
    is_default = models.BooleanField('默认配置', default=False)
    is_active = models.BooleanField('启用状态', default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='llm_configs', verbose_name='创建人',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)
    models = models.JSONField('模型清单', default=list, blank=True)

    class Meta:
        verbose_name = '大模型配置'
        verbose_name = '大模型配置'
        verbose_name_plural = '大模型配置'

    def __str__(self):
        return f'{self.name} ({self.get_provider_display()})'

    @property
    def masked_api_key(self):
        key = self.api_key or ''
        if not key:
            return ''
        if len(key) <= 8:
            return '****'
        return f'{key[:4]}****{key[-4:]}'
```

- [ ] **Step 4: 生成并应用迁移，跑测试**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py makemigrations generator && PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py migrate generator`
Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.LLMConfigModelTests -v 1`
Expected: 2/2 OK

---

### Task 2: llm_service 改查库 + 拉取/测试函数

**Files:**
- Modify: `generator/llm_service.py`（`BUILTIN_LLM_MODEL_OPTIONS`、`_configured_model_options`、`_label_from_model_id`、`_provider_for_model`、`get_llm_model_options`、`resolve_llm_model`、`call_qwen`、`call_deepseek`、`call_llm` 全部重写/替换；新增 `provider_base_url`、`list_provider_models`、`test_llm_config`）
- Modify: `generator/tests.py`（重写 `LLMModelServiceTests`，新增 `LLMResolveTests`）

- [ ] **Step 1: 重写失败测试**

把 `generator/tests.py` 中整个 `class LLMModelServiceTests` 替换为：

```python
class LLMModelServiceTests(TestCase):
    @patch('generator.llm_service.requests.post')
    def test_call_deepseek_uses_openai_compatible_chat_completion(self, mock_post):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            'choices': [{'message': {'content': '[{"title":"case"}]'}}],
        }
        mock_post.return_value = response

        result = call_deepseek(
            '生成测试用例', api_key='sk-test',
            base_url='https://api.deepseek.com', model='deepseek-v4-flash',
        )

        self.assertEqual(result, '[{"title":"case"}]')
        self.assertEqual(mock_post.call_args.args[0], 'https://api.deepseek.com/chat/completions')
        kwargs = mock_post.call_args.kwargs
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer sk-test')
        self.assertEqual(kwargs['json']['model'], 'deepseek-v4-flash')
        self.assertEqual(kwargs['json']['messages'][0]['content'], '生成测试用例')


class LLMResolveTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='llm-user', password='pass123')
        self.config = LLMConfig.objects.create(
            name='DeepSeek 主用', provider='deepseek', api_key='sk-abc',
            models=['deepseek-v4-flash', 'deepseek-v4-pro'], is_default=True,
            created_by=self.user,
        )

    def test_get_llm_model_options_expands_config_models(self):
        options = get_llm_model_options()

        values = [item['value'] for item in options]
        self.assertEqual(values, [f'{self.config.id}:deepseek-v4-flash', f'{self.config.id}:deepseek-v4-pro'])
        self.assertEqual(options[0]['label'], 'DeepSeek 主用 · deepseek-v4-flash')
        self.assertEqual(options[0]['provider'], 'deepseek')

    def test_get_llm_model_options_skips_inactive_config(self):
        self.config.is_active = False
        self.config.save(update_fields=['is_active'])

        self.assertEqual(get_llm_model_options(), [])

    def test_resolve_llm_model_hits_submitted_value(self):
        resolved = resolve_llm_model(f'{self.config.id}:deepseek-v4-pro')

        self.assertEqual(resolved['model'], 'deepseek-v4-pro')
        self.assertEqual(resolved['config_id'], self.config.id)

    def test_resolve_llm_model_falls_back_to_default_config(self):
        resolved = resolve_llm_model('')

        self.assertEqual(resolved['value'], f'{self.config.id}:deepseek-v4-flash')

    def test_resolve_llm_model_returns_none_without_config(self):
        self.config.delete()

        self.assertIsNone(resolve_llm_model(''))
        self.assertIsNone(resolve_llm_model(f'{999}:whatever'))

    @patch('generator.llm_service.list_provider_models', return_value=['m1', 'm2'])
    def test_test_llm_config_success(self, mock_list):
        ok, message = test_llm_config(self.config)

        self.assertTrue(ok)
```

`test_test_llm_config_success` 依赖 `test_llm_config` 内部调真实 call_deepseek——它会因 mock 掉 `list_provider_models` 而联网失败。改为 mock `generator.llm_service.call_deepseek`：

```python
    @patch('generator.llm_service.call_deepseek', return_value='ok')
    def test_test_llm_config_success(self, mock_call):
        ok, message = test_llm_config(self.config)

        self.assertTrue(ok)
        mock_call.assert_called_once()

    def test_test_llm_config_fails_without_model(self):
        self.config.models = []
        ok, message = test_llm_config(self.config)

        self.assertFalse(ok)
        self.assertIn('模型', message)
```

import 更新（`generator/llm_service.py` 相关）：

```python
from generator.llm_service import (
    call_deepseek,
    generate_test_cases_with_skill,
    get_llm_model_options,
    resolve_llm_model,
    test_llm_config,
)
```

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.LLMModelServiceTests generator.tests.LLMResolveTests -v 1`
Expected: ImportError（`get_llm_model_options` 等新符号不存在）

- [ ] **Step 3: 实现 llm_service 改造**

`generator/llm_service.py` 变更：

1. 删除 `BUILTIN_LLM_MODEL_OPTIONS`、`_BUILTIN_LLM_MODEL_OPTION_MAP`、`_label_from_model_id`、`_provider_for_model`、`_configured_model_options`。
2. 顶部新增 `from .models import LLMConfig`。
3. 替换 `get_llm_model_options` / `resolve_llm_model`：

```python
def get_llm_model_options() -> List[Dict]:
    """Return configured model choices for the generation UI (DB-driven)."""
    options = []
    for config in LLMConfig.objects.filter(is_active=True).order_by('id'):
        for model_name in config.models:
            model_name = str(model_name or '').strip()
            if not model_name:
                continue
            options.append({
                'value': f'{config.id}:{model_name}',
                'label': f'{config.name} · {model_name}',
                'provider': config.provider,
                'model': model_name,
                'config_id': config.id,
            })
    return options


def resolve_llm_model(value: str = '') -> Optional[Dict]:
    """Resolve a submitted model value; fall back to default config; None if unavailable."""
    options = get_llm_model_options()
    by_value = {item['value']: item for item in options}
    requested = (value or '').strip()
    if requested in by_value:
        return by_value[requested]

    default_config = (
        LLMConfig.objects.filter(is_active=True, is_default=True).order_by('id').first()
        or LLMConfig.objects.filter(is_active=True).order_by('id').first()
    )
    if default_config is None or not default_config.models:
        return None
    return by_value.get(f'{default_config.id}:{default_config.models[0]}')
```

4. `call_qwen` 改签名（去掉 settings 读取）：

```python
def call_qwen(prompt: str, api_key: str = '', model: str = '') -> str:
    """调用通义千问 API，返回文本响应。"""
    try:
        from dashscope import Generation
    except ImportError:
        logger.error('dashscope 未安装，请执行 pip install dashscope')
        return ''
    if not api_key:
        logger.error('qwen API Key 未配置')
        return ''

    model_name = model or 'qwen-plus'
    try:
        response = Generation.call(
            model=model_name,
            messages=[{'role': 'user', 'content': prompt}],
            api_key=api_key,
            result_format='message',
        )
        if response.status_code == 200:
            return response.output.choices[0]['message']['content']
        logger.error('Qwen API 错误: %s %s', response.status_code, response.message)
        return ''
    except Exception as e:
        logger.error('call_qwen 异常 [%s]: %s', type(e).__name__, e, exc_info=True)
        return ''
```

5. `call_deepseek` 改签名：

```python
def call_deepseek(prompt: str, api_key: str = '', base_url: str = '', model: str = '') -> str:
    """调用 DeepSeek OpenAI-compatible Chat Completions API，返回文本响应。"""
    if not api_key:
        logger.error('DeepSeek API Key 未配置')
        return ''

    base = (base_url or 'https://api.deepseek.com').rstrip('/')
    model_name = model or 'deepseek-v4-flash'
    url = f'{base}/chat/completions'

    try:
        response = requests.post(
            url,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            json={
                'model': model_name,
                'messages': [{'role': 'user', 'content': prompt}],
                'temperature': 0.2,
                'stream': False,
            },
            timeout=120,
        )
        if response.status_code >= 400:
            logger.error('DeepSeek API 错误: %s %s', response.status_code, response.text[:500])
            return ''

        data = response.json()
        choices = data.get('choices') or []
        if not choices:
            logger.error('DeepSeek API 返回 choices 为空: %s', data)
            return ''
        return (choices[0].get('message') or {}).get('content', '') or ''
    except requests.RequestException as e:
        logger.error('call_deepseek 请求异常 [%s]: %s', type(e).__name__, e, exc_info=True)
        return ''
    except (ValueError, KeyError, TypeError) as e:
        logger.error('call_deepseek 响应解析异常 [%s]: %s', type(e).__name__, e, exc_info=True)
        return ''
```

6. `call_llm` 按 resolved config 分发：

```python
def call_llm(prompt: str, model_value: str = '') -> str:
    model_config = resolve_llm_model(model_value)
    if model_config is None:
        logger.error('没有可用的大模型配置')
        return ''
    config = LLMConfig.objects.get(id=model_config['config_id'])
    if config.provider == 'deepseek':
        return call_deepseek(
            prompt, api_key=config.api_key, base_url=config.base_url,
            model=model_config['model'],
        )
    return call_qwen(prompt, api_key=config.api_key, model=model_config['model'])
```

7. 文件末尾新增：

```python
QWEN_DEFAULT_BASE_URL = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
DEEPSEEK_DEFAULT_BASE_URL = 'https://api.deepseek.com'


def provider_base_url(config) -> str:
    if config.provider == LLMConfig.PROVIDER_QWEN:
        return QWEN_DEFAULT_BASE_URL
    return (config.base_url or DEEPSEEK_DEFAULT_BASE_URL).rstrip('/')


def list_provider_models(config) -> List[str]:
    """调用供应商 /models 接口拉取可用模型名；失败抛 ValueError。"""
    if not config.api_key:
        raise ValueError('API Key 为空，请先保存 API Key 再拉取')
    url = f'{provider_base_url(config)}/models'
    try:
        response = requests.get(
            url,
            headers={'Authorization': f'Bearer {config.api_key}'},
            timeout=30,
        )
    except requests.RequestException as e:
        raise ValueError(f'连接供应商失败：{e}')
    if response.status_code >= 400:
        raise ValueError(f'供应商返回错误 {response.status_code}：{response.text[:200]}')
    try:
        data = response.json()
        models = sorted({str(item['id']) for item in data.get('data', []) if item.get('id')})
    except (ValueError, KeyError, TypeError):
        raise ValueError('供应商返回的模型列表格式无法解析')
    if not models:
        raise ValueError('供应商未返回任何模型')
    return models


def test_llm_config(config, model: str = ''):
    """用配置发一条极短请求验证连通性，返回 (ok, message)。"""
    model_name = model or (config.models[0] if config.models else '')
    if not model_name:
        return False, '该配置还没有模型，请先拉取或填写模型清单'
    if not config.api_key:
        return False, 'API Key 为空，请先填写并保存'
    prompt = '请只回复 ok 两个字'
    if config.provider == LLMConfig.PROVIDER_DEEPSEEK:
        text = call_deepseek(prompt, api_key=config.api_key, base_url=config.base_url, model=model_name)
    else:
        text = call_qwen(prompt, api_key=config.api_key, model=model_name)
    if text:
        return True, '连接成功，模型已响应'
    return False, '连接失败：无响应，请检查 API Key、模型名或网络'
```

8. `generate_test_cases_with_skill` 中 resolve 为 None 时提前返回：

```python
    model_config = resolve_llm_model(model)
    if model_config is None:
        logger.warning('没有可用的大模型配置，跳过 LLM 生成步骤')
        return []
    resp_text = call_llm(prompt, model_config['value'])
```

- [ ] **Step 4: 运行测试**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.LLMModelServiceTests generator.tests.LLMResolveTests -v 1`
Expected: 全部 OK

---

### Task 3: 配置管理视图 + 路由 + 导航

**Files:**
- Modify: `generator/views.py`（新增视图；顶部 import 增加 `LLMConfig`、`list_provider_models`、`test_llm_config`）
- Modify: `generator/urls.py`
- Modify: `test_manager/navigation.py`
- Modify: `generator/tests.py`（新增 `LLMConfigViewTests`）

- [ ] **Step 1: 写失败测试**

```python
class LLMConfigViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='cfg-user', password='pass123')
        self.client.force_login(self.user)

    def _create(self, **kwargs):
        defaults = dict(name='DS 配置', provider='deepseek', api_key='sk-abc123def456', models=['deepseek-v4-flash'])
        defaults.update(kwargs)
        return LLMConfig.objects.create(created_by=self.user, **defaults)

    def test_list_shows_masked_key(self):
        self._create()
        response = self.client.get(reverse('llm_config_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'sk-a****f456')

    def test_create_persists_config(self):
        self.client.post(reverse('llm_config_create'), {
            'name': '千问配置', 'provider': 'qwen',
            'api_key': 'sk-qwen', 'base_url': '',
            'models': 'qwen-plus\nqwen-turbo\n',
        })

        config = LLMConfig.objects.get(name='千问配置')
        self.assertEqual(config.provider, 'qwen')
        self.assertEqual(config.models, ['qwen-plus', 'qwen-turbo'])

    def test_create_rejects_unknown_provider(self):
        self.client.post(reverse('llm_config_create'), {
            'name': 'x', 'provider': 'openai', 'api_key': 'k', 'models': 'm',
        })

        self.assertFalse(LLMConfig.objects.exists())

    def test_edit_keeps_api_key_when_blank(self):
        config = self._create()
        self.client.post(reverse('llm_config_edit', args=[config.id]), {
            'name': 'DS 配置', 'provider': 'deepseek', 'api_key': '',
            'base_url': 'https://proxy.example.com', 'models': 'deepseek-v4-pro',
        })

        config.refresh_from_db()
        self.assertEqual(config.api_key, 'sk-abc123def456')
        self.assertEqual(config.base_url, 'https://proxy.example.com')
        self.assertEqual(config.models, ['deepseek-v4-pro'])

    def test_set_default_clears_other_defaults(self):
        first = self._create(name='A')
        second = self._create(name='B')
        LLMConfig.objects.filter(id=first.id).update(is_default=True)

        self.client.post(reverse('llm_config_set_default', args=[second.id]))

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_toggle_default_off_moves_default_to_next_active(self):
        first = self._create(name='A')
        second = self._create(name='B')
        LLMConfig.objects.filter(id=first.id).update(is_default=True)

        self.client.post(reverse('llm_config_toggle', args=[first.id]))

        second.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    @patch('generator.views.list_provider_models', return_value=['m2', 'm1', 'm2'])
    def test_fetch_models_merges_into_config(self, mock_fetch):
        config = self._create(models=['m0'])
        response = self.client.post(reverse('llm_config_fetch_models', args=[config.id]))

        self.assertEqual(response.status_code, 302)
        config.refresh_from_db()
        self.assertEqual(config.models, ['m0', 'm1', 'm2'])

    @patch('generator.views.list_provider_models', side_effect=ValueError('Key 无效'))
    def test_fetch_models_error_is_reported(self, mock_fetch):
        config = self._create()
        response = self.client.post(reverse('llm_config_fetch_models', args=[config.id]))

        self.assertEqual(response.status_code, 302)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any('Key 无效' in m for m in messages))

    @patch('generator.views.test_llm_config', return_value=(True, '连接成功，模型已响应'))
    def test_test_connectivity_success(self, mock_test):
        config = self._create()
        response = self.client.post(reverse('llm_config_test', args=[config.id]))

        self.assertEqual(response.status_code, 302)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any('连接成功' in m for m in messages))

    def test_delete_removes_config(self):
        config = self._create()
        self.client.post(reverse('llm_config_delete', args=[config.id]))

        self.assertFalse(LLMConfig.objects.filter(id=config.id).exists())
```

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.LLMConfigViewTests -v 1`
Expected: `NoReverseMatch`（`llm_config_list` 等路由不存在）

- [ ] **Step 3: 实现视图**

`generator/views.py` 新增（放在技能库视图之后）：

```python
def _parse_llm_config_post(request, existing=None):
    name = request.POST.get('name', '').strip()
    provider = request.POST.get('provider', '').strip()
    api_key = request.POST.get('api_key', '').strip()
    base_url = request.POST.get('base_url', '').strip()
    models = [line.strip() for line in request.POST.get('models', '').splitlines() if line.strip()]
    if not name:
        raise ValueError('配置名称不能为空')
    if provider not in {LLMConfig.PROVIDER_QWEN, LLMConfig.PROVIDER_DEEPSEEK}:
        raise ValueError('供应商必须是 qwen 或 deepseek')
    if existing is not None and not api_key:
        api_key = existing.api_key
    return {'name': name, 'provider': provider, 'api_key': api_key, 'base_url': base_url, 'models': models}


@login_required
def llm_config_list(request):
    configs = LLMConfig.objects.order_by('-is_default', 'id')
    return render(request, 'generator/llm_config_list.html', {
        'configs': configs,
        'providers': LLMConfig.PROVIDER_CHOICES,
    })


@login_required
@require_POST
def llm_config_create(request):
    try:
        data = _parse_llm_config_post(request)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('llm_config_list')
    try:
        LLMConfig.objects.create(created_by=request.user, **data)
    except IntegrityError:
        messages.error(request, f'配置「{data["name"]}」已存在，请改名')
        return redirect('llm_config_list')
    messages.success(request, f'配置「{data["name"]}」已创建')
    return redirect('llm_config_list')


@login_required
def llm_config_edit(request, config_id):
    config = get_object_or_404(LLMConfig, id=config_id)
    if request.method == 'POST':
        try:
            data = _parse_llm_config_post(request, existing=config)
        except ValueError as exc:
            messages.error(request, str(exc))
            return render(request, 'generator/llm_config_form.html', {
                'config': config, 'providers': LLMConfig.PROVIDER_CHOICES,
                'models_text': request.POST.get('models', ''),
            })
        for key, value in data.items():
            setattr(config, key, value)
        try:
            config.save()
        except IntegrityError:
            messages.error(request, f'配置「{data["name"]}」已存在，请改名')
            return render(request, 'generator/llm_config_form.html', {
                'config': config, 'providers': LLMConfig.PROVIDER_CHOICES,
                'models_text': request.POST.get('models', ''),
            })
        messages.success(request, '配置已更新')
        return redirect('llm_config_list')
    return render(request, 'generator/llm_config_form.html', {
        'config': config,
        'providers': LLMConfig.PROVIDER_CHOICES,
        'models_text': '\n'.join(config.models),
    })


@login_required
@require_POST
def llm_config_toggle(request, config_id):
    config = get_object_or_404(LLMConfig, id=config_id)
    config.is_active = not config.is_active
    update_fields = ['is_active', 'updated_at']
    if not config.is_active and config.is_default:
        config.is_default = False
        update_fields.append('is_default')
    config.save(update_fields=update_fields)
    if not config.is_active:
        nxt = LLMConfig.objects.filter(is_active=True).order_by('id').first()
        if nxt is not None:
            LLMConfig.objects.filter(id=nxt.id).update(is_default=True)
    messages.success(request, f'配置「{config.name}」已{"启用" if config.is_active else "停用"}')
    return redirect('llm_config_list')


@login_required
@require_POST
def llm_config_set_default(request, config_id):
    config = get_object_or_404(LLMConfig, id=config_id)
    if not config.is_active:
        messages.error(request, '停用中的配置不能设为默认')
        return redirect('llm_config_list')
    with transaction.atomic():
        LLMConfig.objects.filter(is_default=True).exclude(id=config.id).update(is_default=False)
        config.is_default = True
        config.save(update_fields=['is_default', 'updated_at'])
    messages.success(request, f'配置「{config.name}」已设为默认')
    return redirect('llm_config_list')


@login_required
@require_POST
def llm_config_fetch_models(request, config_id):
    config = get_object_or_404(LLMConfig, id=config_id)
    try:
        fetched = list_provider_models(config)
    except ValueError as exc:
        messages.error(request, f'拉取模型失败：{exc}')
        return redirect('llm_config_list')
    merged = sorted(set(config.models) | set(fetched))
    config.models = merged
    config.save(update_fields=['models', 'updated_at'])
    messages.success(request, f'已拉取 {len(fetched)} 个模型，当前共 {len(merged)} 个')
    return redirect('llm_config_list')


@login_required
@require_POST
def llm_config_test(request, config_id):
    config = get_object_or_404(LLMConfig, id=config_id)
    ok, message = test_llm_config(config)
    if ok:
        messages.success(request, f'「{config.name}」{message}')
    else:
        messages.error(request, f'「{config.name}」{message}')
    return redirect('llm_config_list')


@login_required
@require_POST
def llm_config_delete(request, config_id):
    config = get_object_or_404(LLMConfig, id=config_id)
    name = config.name
    was_default = config.is_default
    config.delete()
    if was_default:
        nxt = LLMConfig.objects.filter(is_active=True).order_by('id').first()
        if nxt is not None:
            LLMConfig.objects.filter(id=nxt.id).update(is_default=True)
    messages.success(request, f'配置「{name}」已删除')
    return redirect('llm_config_list')
```

import 处补：`from django.db import transaction`、从 `generator.llm_service` 导入 `list_provider_models`、`test_llm_config`，从 `generator.models` 导入 `LLMConfig`。

- [ ] **Step 4: 配置路由**

`generator/urls.py` 在 skills 路由后追加：

```python
    path('configs/', views.llm_config_list, name='llm_config_list'),
    path('configs/create/', views.llm_config_create, name='llm_config_create'),
    path('configs/<int:config_id>/edit/', views.llm_config_edit, name='llm_config_edit'),
    path('configs/<int:config_id>/toggle/', views.llm_config_toggle, name='llm_config_toggle'),
    path('configs/<int:config_id>/default/', views.llm_config_set_default, name='llm_config_set_default'),
    path('configs/<int:config_id>/fetch-models/', views.llm_config_fetch_models, name='llm_config_fetch_models'),
    path('configs/<int:config_id>/test/', views.llm_config_test, name='llm_config_test'),
    path('configs/<int:config_id>/delete/', views.llm_config_delete, name='llm_config_delete'),
```

- [ ] **Step 5: 导航菜单**

`test_manager/navigation.py` 在「技能库」条目后追加：

```python
        {'label': '模型配置', 'icon': 'bi-cpu', 'url_name': 'llm_config_list', 'prefixes': ('/llm/configs/',)},
```

- [ ] **Step 6: 运行测试**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.LLMConfigViewTests -v 1`
Expected: 全部 OK（模板缺失不影响这些视图测试，除 edit GET 外均 redirect；如有 TemplateDoesNotExist 则先建 Task 4 模板）

---

### Task 4: 生成流水线集成 + 模板 + settings 清理

**Files:**
- Modify: `generator/views.py`（`requirement_detail`、`generate_cases`）
- Modify: `templates/generator/requirement_detail.html`
- Modify: `templates/generator/llm_config_form.html`（Task 3 已建引用，本任务创建实际文件）
- Create: `templates/generator/llm_config_list.html`
- Modify: `EasyTesting/settings.py`（删除 LLM 块）
- Modify: `generator/tests.py`（更新 `GenerateCaseModelSelectionTests` 与需求页模板契约用例）

- [ ] **Step 1: 更新失败测试**

`generator/tests.py`：

`GenerateCaseModelSelectionTests.setUp` 增加：

```python
        self.llm_config = LLMConfig.objects.create(
            name='DS', provider='deepseek', api_key='sk-x',
            models=['deepseek-v4-flash', 'deepseek-v4-pro'], is_default=True,
            created_by=self.user,
        )
```

`test_requirement_detail_shows_model_selector` 改为：

```python
    def test_requirement_detail_shows_model_selector(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('requirement_detail', args=[self.requirement.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="model"')
        self.assertContains(response, f'{self.llm_config.id}:deepseek-v4-flash')
```

`test_generate_cases_passes_selected_model_to_llm` 改为：

```python
    @patch('generator.views.generate_test_cases_with_skill')
    def test_generate_cases_passes_selected_model_to_llm(self, mock_generate):
        mock_generate.return_value = [{
            'title': 'DeepSeek 生成用例',
            'preconditions': '',
            'steps': ['打开登录页'],
            'expected_result': '登录成功',
            'priority': 'Medium',
            'category': '功能测试',
        }]
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('generate_cases', args=[self.requirement.id]),
            {'skill': '', 'clear': '0', 'model': f'{self.llm_config.id}:deepseek-v4-flash'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(mock_generate.call_args.kwargs['model'], f'{self.llm_config.id}:deepseek-v4-flash')
        self.assertTrue(self.requirement.testcase_set.filter(title='DeepSeek 生成用例').exists())
```

新增无配置报错用例：

```python
    @patch('generator.views.generate_test_cases_with_skill')
    def test_generate_cases_without_any_config_skips_llm(self, mock_generate):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('generate_cases', args=[self.requirement.id]),
            {'skill': '', 'clear': '0', 'model': ''},
        )

        self.assertEqual(response.status_code, 302)
        mock_generate.assert_not_called()
```

注意 `setUp` 里已建配置，此用例需在类内 `LLMConfig.objects.all().delete()`。

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.GenerateCaseModelSelectionTests -v 1`
Expected: FAIL（`name="model"` 下拉内容来自 DB 尚未实现 / resolve 回退 settings 不存在）

- [ ] **Step 3: 改造 requirement_detail 与 generate_cases**

`generator/views.py` `requirement_detail`：

```python
        'llm_model_options': get_llm_model_options(),
        'default_llm_model': (resolve_llm_model('') or {}).get('value', ''),
```

`generate_cases` 中替换 resolve 逻辑：

```python
    model_config = resolve_llm_model(request.POST.get('model'))
    if model_config is None:
        messages.error(request, '尚未配置可用大模型，请先到「模型配置」页添加并启用')
        return redirect('requirement_detail', req_id=req_id)
```

后续调用 `generate_test_cases_with_skill(..., model=model_config['value'])`（把原来的 `model_config['value']` 变量名对齐，避免引用未定义变量）。

- [ ] **Step 4: 改造需求页模板**

`templates/generator/requirement_detail.html` 模型下拉：

```html
            <select name="model" class="form-select form-select-sm" style="width: 190px;" aria-label="选择生成模型"
                    {% if not llm_model_options %}disabled{% endif %}>
              {% if llm_model_options %}
              {% for option in llm_model_options %}
              <option value="{{ option.value }}" {% if option.value == default_llm_model %}selected{% endif %}>
                {{ option.label }}
              </option>
              {% endfor %}
              {% else %}
              <option value="">未配置模型</option>
              {% endif %}
            </select>
```

生成按钮 disabled 条件由 `{% if not skills %}` 改为 `{% if not skills or not llm_model_options %}`，并在无配置时展示提示：

```html
            {% if not llm_model_options %}
            <div class="text-muted small mt-1">尚未配置大模型，请先到 <a href="{% url 'llm_config_list' %}">模型配置</a> 添加。</div>
            {% endif %}
```

- [ ] **Step 5: 新建配置管理模板**

`templates/generator/llm_config_list.html`：

```html
{% extends 'base.html' %}
{% block title %}模型配置 - EasyTesting{% endblock %}
{% block content %}
<nav aria-label="breadcrumb" class="mb-3">
  <ol class="breadcrumb">
    <li class="breadcrumb-item"><a href="{% url 'llm_project_list' %}">项目列表</a></li>
    <li class="breadcrumb-item active">模型配置</li>
  </ol>
</nav>

<div class="d-flex justify-content-between align-items-center mb-4">
  <div>
    <h2 class="mb-1"><i class="bi bi-cpu me-2 text-primary"></i>模型配置</h2>
    <p class="text-muted mb-0">按供应商与 API Key 维护大模型，生成用例时在需求页选择。</p>
  </div>
  <a href="{% url 'llm_config_create' %}" class="btn btn-primary">
    <i class="bi bi-plus-lg me-1"></i>新增配置
  </a>
</div>

{% if configs %}
<div class="row g-3">
  {% for config in configs %}
  <div class="col-md-6">
    <div class="card h-100">
      <div class="card-header d-flex justify-content-between align-items-center">
        <div>
          <strong>{{ config.name }}</strong>
          <span class="badge bg-light text-dark border ms-1">{{ config.get_provider_display }}</span>
          {% if config.is_default %}<span class="badge bg-primary ms-1">默认</span>{% endif %}
          {% if not config.is_active %}<span class="badge bg-secondary ms-1">已停用</span>{% endif %}
        </div>
        <div class="d-flex gap-1">
          {% if not config.is_default and config.is_active %}
          <form method="post" action="{% url 'llm_config_set_default' config.id %}" class="d-inline">
            {% csrf_token %}
            <button type="submit" class="btn btn-sm btn-outline-primary" title="设为默认">设默认</button>
          </form>
          {% endif %}
          <a href="{% url 'llm_config_edit' config.id %}" class="btn btn-sm btn-outline-secondary" title="编辑">
            <i class="bi bi-pencil"></i>
          </a>
        </div>
      </div>
      <div class="card-body">
        <p class="mb-1 small"><span class="text-muted">API Key：</span><code>{{ config.masked_api_key|default:"-" }}</code></p>
        {% if config.provider == 'deepseek' %}
        <p class="mb-1 small"><span class="text-muted">Base URL：</span>{{ config.base_url|default:"官方默认" }}</p>
        {% endif %}
        <p class="mb-2 small"><span class="text-muted">模型（{{ config.models|length }}）：</span></p>
        <div>
          {% for m in config.models %}
          <span class="badge bg-light text-dark border me-1 mb-1">{{ m }}</span>
          {% empty %}
          <span class="text-muted small">暂无，点下方「拉取模型」</span>
          {% endfor %}
        </div>
      </div>
      <div class="card-footer d-flex flex-wrap gap-2">
        <form method="post" action="{% url 'llm_config_fetch_models' config.id %}" class="d-inline">
          {% csrf_token %}
          <button type="submit" class="btn btn-sm btn-outline-info">
            <i class="bi bi-cloud-download me-1"></i>拉取模型
          </button>
        </form>
        <form method="post" action="{% url 'llm_config_test' config.id %}" class="d-inline">
          {% csrf_token %}
          <button type="submit" class="btn btn-sm btn-outline-success">
            <i class="bi bi-plug me-1"></i>测试连通
          </button>
        </form>
        <form method="post" action="{% url 'llm_config_toggle' config.id %}" class="d-inline">
          {% csrf_token %}
          <button type="submit" class="btn btn-sm btn-outline-warning">
            {% if config.is_active %}停用{% else %}启用{% endif %}
          </button>
        </form>
        <form method="post" action="{% url 'llm_config_delete' config.id %}" class="d-inline"
              onsubmit="return confirm('确认删除该配置？')">
          {% csrf_token %}
          <button type="submit" class="btn btn-sm btn-outline-danger">
            <i class="bi bi-trash"></i>
          </button>
        </form>
      </div>
    </div>
  </div>
  {% endfor %}
</div>
{% else %}
<div class="empty-state card">
  <div class="card-body">
    <i class="bi bi-cpu text-muted"></i>
    <h5 class="mt-3">还没有模型配置</h5>
    <p class="text-muted">点击右上角「新增配置」，填写供应商与 API Key 后即可拉取模型</p>
  </div>
</div>
{% endif %}
{% endblock %}
```

注意：新增配置先走 `llm_config_create` 直接 POST 不可行（无表单页），因此把「新增配置」按钮指向一个轻量表单页 `llm_config_form.html`（无 config 时即新建模式，POST 到 create）。即：列表页按钮改为 `<a href="{% url 'llm_config_create' %}"...>`，且 `llm_config_create` 视图同时支持 GET 渲染表单、POST 处理提交（与 edit 共用模板）。相应调整 Step 3 的 `llm_config_create`：

```python
@login_required
def llm_config_create(request):
    if request.method == 'POST':
        try:
            data = _parse_llm_config_post(request)
        except ValueError as exc:
            messages.error(request, str(exc))
            return render(request, 'generator/llm_config_form.html', {
                'config': None, 'providers': LLMConfig.PROVIDER_CHOICES,
                'models_text': request.POST.get('models', ''),
            })
        try:
            LLMConfig.objects.create(created_by=request.user, **data)
        except IntegrityError:
            messages.error(request, f'配置「{data["name"]}」已存在，请改名')
            return render(request, 'generator/llm_config_form.html', {
                'config': None, 'providers': LLMConfig.PROVIDER_CHOICES,
                'models_text': request.POST.get('models', ''),
            })
        messages.success(request, f'配置「{data["name"]}」已创建')
        return redirect('llm_config_list')
    return render(request, 'generator/llm_config_form.html', {
        'config': None, 'providers': LLMConfig.PROVIDER_CHOICES, 'models_text': '',
    })
```

（`llm_config_create` 去掉 `@require_POST`，测试中的 POST 用例不变。）

`templates/generator/llm_config_form.html`：

```html
{% extends 'base.html' %}
{% block title %}{% if config %}编辑配置{% else %}新增配置{% endif %} - 模型配置{% endblock %}
{% block content %}
<nav aria-label="breadcrumb" class="mb-3">
  <ol class="breadcrumb">
    <li class="breadcrumb-item"><a href="{% url 'llm_config_list' %}">模型配置</a></li>
    <li class="breadcrumb-item active">{% if config %}编辑{% else %}新增{% endif %}</li>
  </ol>
</nav>

<div class="card">
  <div class="card-header"><i class="bi bi-cpu me-2"></i>{% if config %}编辑配置{% else %}新增配置{% endif %}</div>
  <div class="card-body">
    <form method="post" action="{% if config %}{% url 'llm_config_edit' config.id %}{% else %}{% url 'llm_config_create' %}{% endif %}">
      {% csrf_token %}
      <div class="mb-3">
        <label class="form-label">配置名称</label>
        <input type="text" name="name" class="form-control" required maxlength="100"
               value="{{ request.POST.name|default:config.name }}">
      </div>
      <div class="mb-3">
        <label class="form-label">供应商</label>
        <select name="provider" class="form-select" required>
          {% for value, label in providers %}
          <option value="{{ value }}"
                  {% if request.POST.provider|default:config.provider == value %}selected{% endif %}>{{ label }}</option>
          {% endfor %}
        </select>
      </div>
      <div class="mb-3">
        <label class="form-label">API Key</label>
        <input type="password" name="api_key" class="form-control" autocomplete="new-password"
               placeholder="{% if config %}留空则不修改{% else %}必填{% endif %}">
      </div>
      <div class="mb-3">
        <label class="form-label">Base URL（DeepSeek 可填中转地址，留空用官方）</label>
        <input type="text" name="base_url" class="form-control"
               value="{{ request.POST.base_url|default:config.base_url }}">
      </div>
      <div class="mb-3">
        <label class="form-label">模型清单（一行一个，保存后可在列表页拉取合并）</label>
        <textarea name="models" class="form-control" rows="4">{{ request.POST.models|default:models_text }}</textarea>
      </div>
      <button type="submit" class="btn btn-primary">保存</button>
      <a href="{% url 'llm_config_list' %}" class="btn btn-outline-secondary">取消</a>
    </form>
  </div>
</div>
{% endblock %}
```

- [ ] **Step 6: settings.py 删除 LLM 块**

`EasyTesting/settings.py` 删除以下行（保留 `VERSION`）：

```python
# LLM settings
DASHSCOPE_API_KEY = os.environ.get('DASHSCOPE_API_KEY', '')
QWEN_MODEL = os.environ.get('QWEN_MODEL', 'qwen-plus')
DEEPSEEK_API_KEY = os.environ.get('DEEPSEEK_API_KEY', '')
DEEPSEEK_BASE_URL = os.environ.get('DEEPSEEK_BASE_URL', 'https://api.deepseek.com')
DEEPSEEK_MODEL = os.environ.get('DEEPSEEK_MODEL', 'deepseek-v4-flash')
LLM_DEFAULT_MODEL = os.environ.get('LLM_DEFAULT_MODEL', QWEN_MODEL)
```

全仓 grep `QWEN_MODEL|DASHSCOPE_API_KEY|DEEPSEEK_MODEL|DEEPSEEK_BASE_URL|LLM_DEFAULT_MODEL` 确认除 `.env`/文档外无残留引用。

- [ ] **Step 7: 运行测试**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator -v 1`
Expected: 全部 OK

---

### Task 5: 回归、实测与 AQG 收尾

**Files:**
- `.aqg/code-construction/llm-page-config.md`（新建台账）

- [ ] **Step 1: 全量回归**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test test_manager generator -v 1`
Expected: 仅 3 个已知环境错误（captcha 缺 pytest、2 个 ProductionDefaultsTests GBK stderr None）

- [ ] **Step 2: 9999 实测**

1. 页面 GET `/llm/configs/` 200；新增配置（用真实 Key 由用户决定，可用假 Key 验证表单校验）。
2. mock 或真实环境验证「拉取模型」「测试连通」按钮行为（无真实 Key 时确认错误提示可读）。
3. 需求页模型下拉显示 `配置名 · 模型`；无配置时禁用并提示。

- [ ] **Step 3: AQG 台账 + 检查**

新建 `.aqg/code-construction/llm-page-config.md`（path=plan，6 步表、≥5 条带 `file:line` 的异议、Behavior Contract），用临时索引 `git add` 本计划全部改动文件后运行：

```bash
export GIT_INDEX_FILE=.git/aqg-temp-index
git read-tree HEAD && git add generator/models.py generator/llm_service.py generator/views.py generator/urls.py generator/tests.py generator/migrations/0007_llmconfig.py templates/generator/llm_config_list.html templates/generator/llm_config_form.html templates/generator/requirement_detail.html test_manager/navigation.py EasyTesting/settings.py
source "$HOME/.deeppattern/agent-quality-gates/scripts/_aqg_context.sh"
AQG_AGENT=claude python "$aqg_root/skills/aqg-code-construction/scripts/aqg_construction_check.py" --mode staged --ledger .aqg/code-construction/llm-page-config.md
rm -f "$GIT_INDEX_FILE"
```

Expected: PASSED。

- [ ] **Step 4: 告知用户收尾事项**

- `.env` 中 `DASHSCOPE_API_KEY` / `QWEN_MODEL` / `QWEN_BASE_URL` / `DEEPSEEK_*` / `LLM_DEFAULT_MODEL` 行可手动删除。
- 生成用例前需在「模型配置」页重新创建配置（旧 env 值已不在代码中读取）。
- git 提交由用户执行。
