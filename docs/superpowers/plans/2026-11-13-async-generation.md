# AI 生成用例异步化 + 阶段进度 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 `generate_cases` 从同步阻塞改为后台线程异步执行，需求详情页内嵌阶段进度卡片并轮询状态接口。

**Architecture:** 新增 `GenerationTask` 模型记录任务状态机（pending→running(calling_model/parsing/saving)→success|failed）；`generator/generation_runner.py` 用 daemon 线程执行（与 `test_manager/async_executor.py` 同模式）；视图只创建任务并启动线程，页面通过 `generation-status` JSON 接口 1.5s 轮询。

**Tech Stack:** Django 4.2、threading、JSON 轮询（无 SSE/WebSocket）、Bootstrap 5。

**Spec:** `docs/superpowers/specs/2026-11-13-async-generation-design.md`

**约定：** 用户自行 git 提交，本计划不含 commit 步骤；AQG 台账用临时索引，检查后删除。

---

### Task 0: 基线验证与 AQG 台账

**Files:**
- Create: `.aqg/code-construction/async-generation.md`

- [ ] **Step 1: 跑基线测试**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator -v 1`
Expected: `Ran 57 tests ... OK`

- [ ] **Step 2: 建台账**

复制 `.aqg/code-construction/llm-page-config.md` 为模板，落 `.aqg/code-construction/async-generation.md`：
- `task_slug: async-generation`，`path: plan`，`created_at` 取当前 UTC 时间（须早于任何代码文件修改时间），`session_agent: claude`
- 先写 Plan / 6-Step 骨架 / Behavior Contract（R1-R3 见 Spec 第 4、5 节），异议与验证证据在 Task 5 补齐

- [ ] **Step 3: 更新 current_ledger 软链**

```bash
rm -f .aqg/current_ledger.md && cmd //c "mklink /H .aqg\\current_ledger.md .aqg\\code-construction\\async-generation.md"
```

---

### Task 1: GenerationTask 模型 + 迁移（TDD）

**Files:**
- Modify: `generator/models.py`（顶部加 `timezone` 导入；在 `LLMConfig` 类之后插入常量与 `GenerationTask`）
- Create: `generator/migrations/0008_generationtask.py`（`makemigrations` 生成）
- Test: `generator/tests.py`（文件末尾追加 `GenerationTaskModelTests`）

- [ ] **Step 1: 写失败测试**

`generator/tests.py` 顶部 imports 增加：

```python
from datetime import timedelta

from django.utils import timezone
```

`from generator.models import ...` 增加 `GenerationTask`、`GENERATION_STALE_SECONDS`。

文件末尾追加：

```python
class GenerationTaskModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='gen-model-user', password='pass123')
        self.project = Project.objects.create(name='任务项目', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='任务需求', raw_text='内容',
        )

    def _make(self, **kwargs):
        defaults = dict(
            requirement=self.requirement,
            skill_name='技能',
            skill_prompt='提示词',
            model_label='DS · m1',
            model_value='1:m1',
            created_by=self.user,
        )
        defaults.update(kwargs)
        return GenerationTask.objects.create(**defaults)

    def test_defaults(self):
        task = self._make()

        self.assertEqual(task.status, GenerationTask.STATUS_PENDING)
        self.assertEqual(task.stage, GenerationTask.STAGE_QUEUED)
        self.assertEqual(task.stage_label, '排队中')
        self.assertTrue(task.is_active)
        self.assertEqual(task.elapsed_seconds, 0)
        self.assertFalse(task.is_stale)
        self.assertEqual(task.cases_created, 0)

    def test_stale_running_task(self):
        task = self._make(
            status=GenerationTask.STATUS_RUNNING,
            stage=GenerationTask.STAGE_CALLING,
            started_at=timezone.now() - timedelta(seconds=GENERATION_STALE_SECONDS + 5),
        )

        self.assertTrue(task.is_stale)
        self.assertFalse(self._make(status=GenerationTask.STATUS_SUCCESS).is_stale)

    def test_elapsed_seconds_prefers_finished_at(self):
        now = timezone.now()
        task = self._make(
            status=GenerationTask.STATUS_SUCCESS,
            started_at=now - timedelta(seconds=100),
            finished_at=now - timedelta(seconds=40),
        )

        self.assertEqual(task.elapsed_seconds, 60)
        self.assertFalse(task.is_active)
```

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.GenerationTaskModelTests -v 1`
Expected: FAIL — `ImportError: cannot import name 'GenerationTask'`

- [ ] **Step 3: 实现模型**

`generator/models.py` 顶部改为：

```python
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone

from test_manager.model.models import Project
```

在 `LLMConfig` 类之后追加：

```python
GENERATION_STALE_SECONDS = 600
GENERATION_FAILED_CARD_MINUTES = 30


class GenerationTask(models.Model):
    """AI 生成用例的异步任务"""

    STATUS_PENDING = 'pending'
    STATUS_RUNNING = 'running'
    STATUS_SUCCESS = 'success'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [
        (STATUS_PENDING, '排队中'),
        (STATUS_RUNNING, '执行中'),
        (STATUS_SUCCESS, '成功'),
        (STATUS_FAILED, '失败'),
    ]

    STAGE_QUEUED = 'queued'
    STAGE_CALLING = 'calling_model'
    STAGE_PARSING = 'parsing'
    STAGE_SAVING = 'saving'
    STAGE_DONE = 'done'
    STAGE_FAILED = 'failed'
    STAGE_CHOICES = [
        (STAGE_QUEUED, '排队中'),
        (STAGE_CALLING, '正在调用模型'),
        (STAGE_PARSING, '解析模型响应'),
        (STAGE_SAVING, '写入测试用例'),
        (STAGE_DONE, '已完成'),
        (STAGE_FAILED, '失败'),
    ]

    requirement = models.ForeignKey(
        Requirement, on_delete=models.CASCADE, related_name='generation_tasks',
    )
    skill_name = models.CharField('技能名称', max_length=100)
    skill_prompt = models.TextField('技能提示词快照', blank=True, default='')
    model_label = models.CharField('模型', max_length=150)
    model_value = models.CharField('模型标识', max_length=100)
    clear_existing = models.BooleanField('重新生成', default=False)
    status = models.CharField('状态', max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    stage = models.CharField('阶段', max_length=30, choices=STAGE_CHOICES, default=STAGE_QUEUED)
    error_message = models.TextField('失败原因', blank=True, default='')
    cases_created = models.IntegerField('写入条数', default=0)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='generation_tasks',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    started_at = models.DateTimeField('开始时间', null=True, blank=True)
    finished_at = models.DateTimeField('结束时间', null=True, blank=True)

    class Meta:
        verbose_name = '用例生成任务'
        verbose_name_plural = '用例生成任务'
        ordering = ['-id']

    def __str__(self):
        return f'{self.requirement.title} - {self.stage_label}'

    @property
    def stage_label(self):
        return dict(self.STAGE_CHOICES).get(self.stage, self.stage)

    @property
    def is_active(self):
        return self.status in (self.STATUS_PENDING, self.STATUS_RUNNING)

    @property
    def elapsed_seconds(self):
        if not self.started_at:
            return 0
        end = self.finished_at or timezone.now()
        return max(0, int((end - self.started_at).total_seconds()))

    @property
    def is_stale(self):
        return self.is_active and self.elapsed_seconds > GENERATION_STALE_SECONDS
```

- [ ] **Step 4: 生成并应用迁移**

Run: `venv/Scripts/python.exe manage.py makemigrations generator && venv/Scripts/python.exe manage.py migrate generator`
Expected: `0008_generationtask.py` 生成；`Applying generator.0008_generationtask... OK`

- [ ] **Step 5: 测试通过**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.GenerationTaskModelTests -v 1`
Expected: `Ran 3 tests ... OK`

---

### Task 2: llm_service 阶段回调 + 线程执行器（TDD）

**Files:**
- Modify: `generator/llm_service.py:242`（`generate_test_cases_with_skill` 加 `stage_callback` 参数）
- Create: `generator/generation_runner.py`
- Test: `generator/tests.py`（追加 `GenerationRunnerTests`）

- [ ] **Step 1: 写失败测试**

`generator/tests.py` 顶部 `from generator.llm_service import (...)` 不变；新增：

```python
from generator.generation_runner import run_generation_task
```

文件末尾追加：

```python
class GenerationRunnerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='runner-user', password='pass123')
        self.project = Project.objects.create(name='Runner', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='Runner 需求', raw_text='用户可以登录',
        )
        self.task = GenerationTask.objects.create(
            requirement=self.requirement,
            skill_name='技能',
            skill_prompt='生成用例',
            model_label='DS · m1',
            model_value='1:m1',
            created_by=self.user,
        )

    @patch('generator.generation_runner.generate_test_cases_with_skill')
    def test_success_creates_cases(self, mock_generate):
        mock_generate.return_value = [
            {'title': '用例A', 'preconditions': '', 'steps': ['步骤1'],
             'expected_result': '通过', 'priority': 'Medium', 'category': '功能测试'},
            {'title': '用例B', 'preconditions': '', 'steps': ['步骤1'],
             'expected_result': '通过', 'priority': 'High', 'category': '功能测试'},
        ]

        run_generation_task(self.task.id, reset_connection=False)

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, GenerationTask.STATUS_SUCCESS)
        self.assertEqual(self.task.stage, GenerationTask.STAGE_DONE)
        self.assertEqual(self.task.cases_created, 2)
        self.assertIsNotNone(self.task.finished_at)
        self.assertEqual(
            self.requirement.testcase_set.filter(is_auto_generated=True).count(), 2,
        )
        self.assertEqual(mock_generate.call_args.kwargs['model'], '1:m1')
        self.assertEqual(mock_generate.call_args.kwargs['skill_prompt'], '生成用例')

    @patch('generator.generation_runner.generate_test_cases_with_skill')
    def test_parsing_stage_reported_to_db(self, mock_generate):
        captured = {}

        def fake_generate(**kwargs):
            kwargs['stage_callback']('parsing')
            captured['stage'] = GenerationTask.objects.get(id=self.task.id).stage
            return []

        mock_generate.side_effect = fake_generate

        run_generation_task(self.task.id, reset_connection=False)

        self.assertEqual(captured['stage'], GenerationTask.STAGE_PARSING)

    @patch('generator.generation_runner.generate_test_cases_with_skill')
    def test_clear_existing_replaces_old_cases_on_success(self, mock_generate):
        Case = self.requirement.testcase_set.model
        Case.objects.create(
            requirement=self.requirement, title='旧用例', steps=['旧'],
            expected_result='旧', is_auto_generated=True,
        )
        self.task.clear_existing = True
        self.task.save(update_fields=['clear_existing'])
        mock_generate.return_value = [
            {'title': '新用例', 'preconditions': '', 'steps': ['新'],
             'expected_result': '通过', 'priority': 'Medium', 'category': '功能测试'},
        ]

        run_generation_task(self.task.id, reset_connection=False)

        titles = set(self.requirement.testcase_set.values_list('title', flat=True))
        self.assertEqual(titles, {'新用例'})

    @patch('generator.generation_runner.generate_test_cases_with_skill')
    def test_clear_existing_keeps_old_cases_when_llm_empty(self, mock_generate):
        Case = self.requirement.testcase_set.model
        Case.objects.create(
            requirement=self.requirement, title='旧用例', steps=['旧'],
            expected_result='旧', is_auto_generated=True,
        )
        self.task.clear_existing = True
        self.task.save(update_fields=['clear_existing'])
        mock_generate.return_value = []

        run_generation_task(self.task.id, reset_connection=False)

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, GenerationTask.STATUS_FAILED)
        self.assertIn('未生成可用用例', self.task.error_message)
        self.assertTrue(self.requirement.testcase_set.filter(title='旧用例').exists())

    @patch('generator.generation_runner.generate_test_cases_with_skill')
    def test_exception_sets_failed_with_message(self, mock_generate):
        mock_generate.side_effect = RuntimeError('供应商超时')

        run_generation_task(self.task.id, reset_connection=False)

        self.task.refresh_from_db()
        self.assertEqual(self.task.status, GenerationTask.STATUS_FAILED)
        self.assertEqual(self.task.stage, GenerationTask.STAGE_FAILED)
        self.assertIn('供应商超时', self.task.error_message)
        self.assertIsNotNone(self.task.finished_at)
```

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.GenerationRunnerTests -v 1`
Expected: FAIL — `ModuleNotFoundError: No module named 'generator.generation_runner'`

- [ ] **Step 3: 实现 llm_service 回调**

`generator/llm_service.py` 中 `generate_test_cases_with_skill` 签名改为：

```python
def generate_test_cases_with_skill(
    raw_text: str,
    attachment_text: str = '',
    skill_prompt: str = '',
    model: str = '',
    stage_callback=None,
) -> List[Dict]:
```

docstring 后补一行说明：`stage_callback: 可选回调，在解析模型响应前以 'parsing' 调用一次。`

在 `raw_cases = _extract_json_from_text(resp_text)` 之前插入：

```python
    if stage_callback:
        stage_callback('parsing')
```

- [ ] **Step 4: 实现执行器**

新建 `generator/generation_runner.py`：

```python
"""AI 生成用例的后台执行器（线程模式，与 test_manager/async_executor.py 一致）"""
import logging
import threading

from django.db import connection, transaction
from django.utils import timezone

from .llm_service import generate_test_cases_with_skill
from .models import GenerationTask, TestCase

logger = logging.getLogger(__name__)


class GenerationError(Exception):
    """生成任务失败（消息面向用户）"""


def start_generation_task(task_id):
    thread = threading.Thread(target=run_generation_task, args=(task_id,), daemon=True)
    thread.start()
    return thread


def run_generation_task(task_id, reset_connection=True):
    """执行生成任务；reset_connection=False 供测试在 TestCase 事务内同步调用"""
    if reset_connection:
        connection.close()

    try:
        task = GenerationTask.objects.select_related('requirement').get(id=task_id)
        req = task.requirement

        GenerationTask.objects.filter(id=task.id).update(
            status=GenerationTask.STATUS_RUNNING,
            stage=GenerationTask.STAGE_CALLING,
            started_at=timezone.now(),
        )

        llm_cases = generate_test_cases_with_skill(
            raw_text=req.raw_text.strip() if req.raw_text else '',
            attachment_text=req.attachment_text.strip() if req.attachment_text else '',
            skill_prompt=task.skill_prompt,
            model=task.model_value,
            stage_callback=lambda stage: GenerationTask.objects.filter(id=task_id).update(stage=stage),
        )

        if not llm_cases:
            raise GenerationError(
                f'技能「{task.skill_name}」未生成可用用例：模型未返回可解析的 JSON，'
                '请检查 API Key、换模型或调整技能提示词。'
            )

        GenerationTask.objects.filter(id=task.id).update(stage=GenerationTask.STAGE_SAVING)

        saved_count = 0
        with transaction.atomic():
            if task.clear_existing:
                req.testcase_set.filter(is_auto_generated=True).delete()
            existing_titles = set(req.testcase_set.values_list('title', flat=True))
            for case_data in llm_cases:
                title = case_data.get('title', '').strip()
                if not title or title in existing_titles:
                    continue
                existing_titles.add(title)
                try:
                    TestCase.objects.create(
                        requirement=req,
                        title=title,
                        preconditions=case_data.get('preconditions', ''),
                        steps=case_data.get('steps', []),
                        expected_result=case_data.get('expected_result', ''),
                        priority=case_data.get('priority', 'Medium'),
                        category=case_data.get('category', '功能测试'),
                        is_auto_generated=True,
                    )
                    saved_count += 1
                except Exception as exc:  # aqg: top-level boundary
                    logger.error('保存测试用例失败: %s | %s', title, exc)

        GenerationTask.objects.filter(id=task.id).update(
            status=GenerationTask.STATUS_SUCCESS,
            stage=GenerationTask.STAGE_DONE,
            cases_created=saved_count,
            finished_at=timezone.now(),
        )
        logger.info('AI 生成用例完成：需求 %s，新增 %s 条', req.id, saved_count)
    except Exception as exc:  # aqg: top-level boundary
        logger.exception('AI 生成用例失败：task %s', task_id)
        GenerationTask.objects.filter(id=task_id).update(
            status=GenerationTask.STATUS_FAILED,
            stage=GenerationTask.STAGE_FAILED,
            error_message=str(exc)[:2000],
            finished_at=timezone.now(),
        )
    finally:
        if reset_connection:
            connection.close()
```

- [ ] **Step 5: 测试通过**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.GenerationRunnerTests -v 1`
Expected: `Ran 5 tests ... OK`

---

### Task 3: 视图重写 + 状态接口 + 路由（TDD）

**Files:**
- Modify: `generator/views.py`（imports、`generate_cases` 重写、新增 `_reset_stale_generation_tasks` / `generation_status`、`requirement_detail` 上下文）
- Modify: `generator/urls.py`
- Test: `generator/tests.py`（改写 `GenerateCaseModelSelectionTests` 两个用例、追加 `GenerationAsyncViewTests`）

- [ ] **Step 1: 改写/新增测试**

把 `GenerateCaseModelSelectionTests` 中 `test_generate_cases_passes_selected_model_to_llm` 替换为：

```python
    @patch('generator.views.start_generation_task')
    def test_generate_cases_creates_async_task(self, mock_start):
        selected_model = f'{self.llm_config.id}:deepseek-v4-flash'
        response = self.client.post(
            reverse('generate_cases', args=[self.requirement.id]),
            {'skill': self.skill.id, 'clear': '0', 'model': selected_model},
        )

        self.assertEqual(response.status_code, 302)
        task = GenerationTask.objects.get(requirement=self.requirement)
        self.assertEqual(task.status, GenerationTask.STATUS_PENDING)
        self.assertEqual(task.model_value, selected_model)
        self.assertEqual(task.skill_prompt, '请优先覆盖回归场景')
        self.assertFalse(task.clear_existing)
        mock_start.assert_called_once_with(task.id)
```

`test_generate_cases_without_any_config_skips_llm` 改为：

```python
    @patch('generator.views.start_generation_task')
    def test_generate_cases_without_any_config_skips_task(self, mock_start):
        LLMConfig.objects.all().delete()
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('generate_cases', args=[self.requirement.id]),
            {'skill': self.skill.id, 'clear': '0', 'model': '1:whatever'},
        )

        self.assertEqual(response.status_code, 302)
        mock_start.assert_not_called()
        self.assertFalse(GenerationTask.objects.exists())
```

文件末尾追加：

```python
class GenerationAsyncViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='gen-view-user', password='pass123')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='GenView', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='异步需求', raw_text='用户可以登录',
        )
        self.skill = Skill.objects.create(
            name='异步技能', description='', prompt_text='生成用例',
        )
        self.llm_config = LLMConfig.objects.create(
            name='DS', provider='deepseek', api_key='sk-x',
            models=['deepseek-v4-flash'], is_default=True, created_by=self.user,
        )
        self.model_value = f'{self.llm_config.id}:deepseek-v4-flash'

    def _post(self):
        return self.client.post(
            reverse('generate_cases', args=[self.requirement.id]),
            {'skill': self.skill.id, 'clear': '0', 'model': self.model_value},
        )

    def _task(self, **kwargs):
        defaults = dict(
            requirement=self.requirement,
            skill_name='异步技能',
            skill_prompt='生成用例',
            model_label='DS · deepseek-v4-flash',
            model_value=self.model_value,
            created_by=self.user,
        )
        defaults.update(kwargs)
        return GenerationTask.objects.create(**defaults)

    @patch('generator.views.start_generation_task')
    def test_active_task_blocks_resubmit(self, mock_start):
        running = self._task(
            status=GenerationTask.STATUS_RUNNING,
            stage=GenerationTask.STAGE_CALLING,
            started_at=timezone.now(),
        )

        response = self._post()

        self.assertEqual(response.status_code, 302)
        mock_start.assert_not_called()
        self.assertEqual(GenerationTask.objects.filter(requirement=self.requirement).count(), 1)
        self.assertEqual(GenerationTask.objects.get(id=running.id).status, GenerationTask.STATUS_RUNNING)
        msgs = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any('正在生成用例中' in m for m in msgs))

    @patch('generator.views.start_generation_task')
    def test_stale_task_is_failed_and_new_task_created(self, mock_start):
        stale = self._task(
            status=GenerationTask.STATUS_RUNNING,
            stage=GenerationTask.STAGE_CALLING,
            started_at=timezone.now() - timedelta(seconds=GENERATION_STALE_SECONDS + 60),
        )

        response = self._post()

        self.assertEqual(response.status_code, 302)
        stale.refresh_from_db()
        self.assertEqual(stale.status, GenerationTask.STATUS_FAILED)
        self.assertIn('超时', stale.error_message)
        self.assertEqual(GenerationTask.objects.filter(requirement=self.requirement).count(), 2)
        mock_start.assert_called_once()

    def test_status_without_task(self):
        response = self.client.get(
            reverse('generation_status', args=[self.requirement.id]),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'exists': False})

    def test_status_running_task_payload(self):
        self._task(
            status=GenerationTask.STATUS_RUNNING,
            stage=GenerationTask.STAGE_PARSING,
            started_at=timezone.now() - timedelta(seconds=12),
        )

        data = self.client.get(reverse('generation_status', args=[self.requirement.id])).json()

        self.assertTrue(data['exists'])
        self.assertEqual(data['status'], 'running')
        self.assertEqual(data['stage_label'], '解析模型响应')
        self.assertGreaterEqual(data['elapsed_seconds'], 12)
        self.assertTrue(data['active'])
        self.assertFalse(data['stale'])

    def test_status_success_task_payload(self):
        self._task(
            status=GenerationTask.STATUS_SUCCESS,
            stage=GenerationTask.STAGE_DONE,
            cases_created=3,
        )

        data = self.client.get(reverse('generation_status', args=[self.requirement.id])).json()

        self.assertEqual(data['status'], 'success')
        self.assertEqual(data['cases_created'], 3)
        self.assertFalse(data['active'])

    def test_status_requires_login(self):
        self.client.logout()

        response = self.client.get(reverse('generation_status', args=[self.requirement.id]))

        self.assertEqual(response.status_code, 302)
```

`generator/tests.py` 顶部 imports 增加：`GenerationTask`、`GENERATION_STALE_SECONDS`（models 导入行）、`F` 无关；`get_messages` 已有。

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.GenerationAsyncViewTests -v 1`
Expected: FAIL — `NoReverseMatch: 'generation_status'` / `ImportError`

- [ ] **Step 3: 实现视图**

`generator/views.py` 顶部 imports 调整：

```python
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
```

```python
from .models import (
    Project, Requirement, TestCase, MCPServerConfig, MCPToolCallLog, Skill, LLMConfig,
    GenerationTask, GENERATION_STALE_SECONDS, GENERATION_FAILED_CARD_MINUTES,
)
from .generation_runner import start_generation_task
```

用以下代码整体替换原 `generate_cases`（原 `generator/views.py:784-860`）：

```python
def _reset_stale_generation_tasks(req):
    """把超时未完成的任务置为失败，避免线程崩溃后永久占用生成入口"""
    cutoff = timezone.now() - timedelta(seconds=GENERATION_STALE_SECONDS)
    filters = (
        Q(status=GenerationTask.STATUS_RUNNING, started_at__lt=cutoff)
        | Q(status=GenerationTask.STATUS_PENDING, created_at__lt=cutoff)
    )
    req.generation_tasks.filter(filters).update(
        status=GenerationTask.STATUS_FAILED,
        stage=GenerationTask.STAGE_FAILED,
        error_message='任务超时未完成，可能已中断，请重试',
        finished_at=timezone.now(),
    )


@login_required
@require_POST
def generate_cases(request, req_id):
    """提交生成任务：校验后异步执行，立即返回详情页"""
    req = get_object_or_404(Requirement, id=req_id)

    skill, skill_error = _resolve_generation_skill(request.POST.get('skill'))
    if not skill:
        messages.error(request, skill_error)
        return redirect('requirement_detail', req_id=req_id)

    model_config = resolve_llm_model(request.POST.get('model'))
    if model_config is None:
        messages.error(request, '尚未配置可用大模型，请先到「模型配置」页添加并启用')
        return redirect('requirement_detail', req_id=req_id)

    _reset_stale_generation_tasks(req)
    if req.generation_tasks.filter(
        status__in=[GenerationTask.STATUS_PENDING, GenerationTask.STATUS_RUNNING],
    ).exists():
        messages.info(request, '该需求正在生成用例中，请稍候')
        return redirect('requirement_detail', req_id=req_id)

    task = GenerationTask.objects.create(
        requirement=req,
        skill_name=skill.name,
        skill_prompt=skill.prompt_text,
        model_label=model_config['label'],
        model_value=model_config['value'],
        clear_existing=request.POST.get('clear', '0') == '1',
        created_by=request.user,
    )
    start_generation_task(task.id)
    messages.info(
        request,
        f'已提交生成任务（技能：{skill.name}，模型：{model_config["label"]}），完成后页面将自动刷新',
    )
    return redirect('requirement_detail', req_id=req_id)


@login_required
def generation_status(request, req_id):
    """生成任务最新状态（页面轮询）"""
    req = get_object_or_404(Requirement, id=req_id)
    task = req.generation_tasks.order_by('-id').first()
    if task is None:
        return JsonResponse({'exists': False})
    return JsonResponse({
        'exists': True,
        'status': task.status,
        'stage': task.stage,
        'stage_label': task.stage_label,
        'elapsed_seconds': task.elapsed_seconds,
        'cases_created': task.cases_created,
        'error_message': task.error_message,
        'active': task.is_active,
        'stale': task.is_stale,
    })
```

`requirement_detail` 视图的 render 上下文（`generator/views.py:690-699`）改为：

```python
    latest_generation = req.generation_tasks.order_by('-id').first()
    show_generation_card = False
    if latest_generation is not None:
        if latest_generation.is_active:
            show_generation_card = True
        elif (latest_generation.status == GenerationTask.STATUS_FAILED
              and latest_generation.finished_at
              and latest_generation.finished_at > timezone.now() - timedelta(
                  minutes=GENERATION_FAILED_CARD_MINUTES)):
            show_generation_card = True

    return render(request, 'generator/requirement_detail.html', {
        'requirement': req,
        'page_obj': page_obj,
        'total_cases': cases.count(),
        'page_size': page_size,
        'llm_model_options': get_llm_model_options(),
        'default_llm_model': (resolve_llm_model('') or {}).get('value', ''),
        'skills': skills,
        'default_skill_id': skills[0].id if skills else None,
        'latest_generation': latest_generation,
        'show_generation_card': show_generation_card,
        'generation_active': bool(latest_generation and latest_generation.is_active),
    })
```

- [ ] **Step 4: 加路由**

`generator/urls.py` 在「生成流水线」段追加：

```python
    path(
        'requirements/<int:req_id>/generation-status/',
        views.generation_status,
        name='generation_status',
    ),
```

- [ ] **Step 5: 测试通过**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator -v 1`
Expected: 全 OK（57 + 3 + 5 + 新增 6 = 71 个左右；已删除的旧同步用例不计）

---

### Task 4: 进度卡片 + 轮询（TDD）

**Files:**
- Modify: `templates/generator/requirement_detail.html`
- Test: `generator/tests.py`（追加 `GenerationProgressTemplateTests`）

- [ ] **Step 1: 写失败测试**

`generator/tests.py` 末尾追加：

```python
class GenerationProgressTemplateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='gen-tpl-user', password='pass123')
        self.project = Project.objects.create(name='GenTpl', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='模板需求', raw_text='内容',
        )
        self.client.force_login(self.user)

    def _task(self, **kwargs):
        defaults = dict(
            requirement=self.requirement,
            skill_name='模板技能',
            skill_prompt='生成用例',
            model_label='DS · m1',
            model_value='1:m1',
            created_by=self.user,
        )
        defaults.update(kwargs)
        return GenerationTask.objects.create(**defaults)

    def _page(self):
        return self.client.get(
            reverse('requirement_detail', args=[self.requirement.id]),
        ).content.decode('utf-8')

    def test_active_task_renders_progress_card_and_disables_button(self):
        self._task(
            status=GenerationTask.STATUS_RUNNING,
            stage=GenerationTask.STAGE_CALLING,
            started_at=timezone.now(),
        )

        html = self._page()

        self.assertIn('id="generation-progress"', html)
        self.assertIn('正在生成测试用例', html)
        self.assertIn('正在调用模型', html)
        self.assertIn('generation-status/', html)
        self.assertRegex(
            html, r'<button type="submit" class="btn btn-warning"[^>]*disabled',
        )

    def test_recent_failed_task_renders_error_card(self):
        self._task(
            status=GenerationTask.STATUS_FAILED,
            stage=GenerationTask.STAGE_FAILED,
            error_message='供应商超时',
            started_at=timezone.now() - timedelta(minutes=2),
            finished_at=timezone.now() - timedelta(minutes=1),
        )

        html = self._page()

        self.assertIn('生成失败', html)
        self.assertIn('供应商超时', html)
        self.assertNotRegex(
            html, r'<button type="submit" class="btn btn-warning"[^>]*disabled',
        )

    def test_old_failed_task_does_not_render_card(self):
        self._task(
            status=GenerationTask.STATUS_FAILED,
            stage=GenerationTask.STAGE_FAILED,
            error_message='很久以前',
            started_at=timezone.now() - timedelta(hours=2),
            finished_at=timezone.now() - timedelta(hours=1, minutes=30),
        )

        html = self._page()

        self.assertNotIn('id="generation-progress"', html)
```

- [ ] **Step 2: 运行确认失败**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.GenerationProgressTemplateTests -v 1`
Expected: FAIL — 断言找不到 `id="generation-progress"`

- [ ] **Step 3: 模板加卡片**

`templates/generator/requirement_detail.html` 在需求信息卡片 `</div>`（原第 97 行）之后、`<!-- 用例统计 -->` 之前插入：

```html
<!-- 生成进度卡片 -->
{% if show_generation_card %}
<div class="card mb-3" id="generation-progress"
     data-status-url="{% url 'generation_status' requirement.id %}">
  <div class="card-body">
    {% if generation_active %}
    <div class="d-flex align-items-center gap-3">
      <div class="spinner-border text-warning" role="status" aria-hidden="true"></div>
      <div>
        <div class="fw-semibold">正在生成测试用例…</div>
        <div class="text-muted small">
          <span class="generation-stage">{{ latest_generation.stage_label }}</span>
          · 已用时 <span class="generation-elapsed">{{ latest_generation.elapsed_seconds }}</span> 秒
          · 技能：{{ latest_generation.skill_name }}
          · 模型：{{ latest_generation.model_label }}
        </div>
        <div class="text-danger small generation-stale-hint" style="display: none;">
          任务可能已中断，可稍后重试
        </div>
      </div>
    </div>
    {% else %}
    <div class="d-flex align-items-start gap-3">
      <i class="bi bi-x-circle-fill text-danger fs-4"></i>
      <div>
        <div class="fw-semibold text-danger">生成失败</div>
        <div class="text-muted small mb-1">
          技能：{{ latest_generation.skill_name }} · 模型：{{ latest_generation.model_label }}
          · {{ latest_generation.finished_at|date:"m-d H:i" }}
        </div>
        <div class="small">{{ latest_generation.error_message }}</div>
        <div class="text-muted small mt-1">可调整技能或模型后重新生成。</div>
      </div>
    </div>
    {% endif %}
  </div>
</div>
{% endif %}
```

- [ ] **Step 4: 按钮禁用条件**

生成按钮（模板内 `<button type="submit" class="btn btn-warning" ...>`）条件改为：

```html
<button type="submit" class="btn btn-warning"
        {% if not skills or not llm_model_options or generation_active %}disabled{% endif %}>
```

- [ ] **Step 5: 轮询脚本**

模板末尾（`{% endblock %}` 之后）追加：

```html

{% block extra_js %}
{% if show_generation_card and generation_active %}
<script>
(function () {
  const card = document.getElementById('generation-progress');
  if (!card) return;
  const stageEl = card.querySelector('.generation-stage');
  const elapsedEl = card.querySelector('.generation-elapsed');
  const staleEl = card.querySelector('.generation-stale-hint');
  const timer = setInterval(function () {
    fetch(card.dataset.statusUrl, { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (data) {
        if (!data || !data.exists) { clearInterval(timer); return; }
        if (data.status === 'success' || data.status === 'failed') {
          clearInterval(timer);
          window.location.reload();
          return;
        }
        stageEl.textContent = data.stage_label;
        elapsedEl.textContent = data.elapsed_seconds;
        staleEl.style.display = data.stale ? '' : 'none';
      })
      .catch(function () { /* 网络抖动，下一轮重试 */ });
  }, 1500);
})();
</script>
{% endif %}
{% endblock %}
```

- [ ] **Step 6: 测试通过**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test generator.tests.GenerationProgressTemplateTests -v 1`
Expected: `Ran 3 tests ... OK`

---

### Task 5: 回归、实测与 AQG 收尾

**Files:**
- Modify: `.aqg/code-construction/async-generation.md`（补齐证据）

- [ ] **Step 1: 全量回归**

Run: `PYTHONIOENCODING=utf-8 venv/Scripts/python.exe manage.py test test_manager generator -v 1`
Expected: 仅 3 个已知环境错误（captcha 缺 pytest、2 个 ProductionDefaultsTests GBK stderr None）

- [ ] **Step 2: 9999 实测（真实浏览器行为模拟）**

1. 用 ORM 临时建一条假 Key 的 deepseek 配置（`sk-fake123456`，models=['deepseek-v4-flash']，is_default=True）。
2. 临时会话（`SessionStore` 写 `_auth_user_id`）→ POST `/llm/requirements/5/generate/`（skill 取库内启用技能，model 取 `1:deepseek-v4-flash`）。
3. 立即 `GET /llm/requirements/5/generation-status/`：应出现 `pending/running`。
4. 轮询至终态（假 Key 预计 failed，error 提示检查 Key）：确认 `error_message` 可读、页面 `generation-progress` 卡片渲染「生成失败」。
5. 清理：删除临时 GenerationTask、配置、会话；确认 `LLMConfig`/`GenerationTask` 计数归零。

- [ ] **Step 3: AQG 台账 + 检查**

补全 `.aqg/code-construction/async-generation.md`：6 步表（Behavior Lock 行写 `covers: R1, R2, R3`）、≥5 条异议（全路径 + 可执行 mitigation）、Behavior Contract（R1 任务状态机 / R2 无配置与失败保护 / R3 页面轮询）、W7 大 diff 确认（与未提交的 llm-page-config、面包屑改动叠加）。

```bash
export GIT_INDEX_FILE=.git/aqg-temp-index
git read-tree HEAD && git add generator/models.py generator/migrations/0008_generationtask.py generator/llm_service.py generator/generation_runner.py generator/views.py generator/urls.py generator/tests.py templates/generator/requirement_detail.html
source "$HOME/.deeppattern/agent-quality-gates/scripts/_aqg_context.sh"
AQG_AGENT=claude python "$aqg_root/skills/aqg-code-construction/scripts/aqg_construction_check.py" --mode staged --ledger .aqg/code-construction/async-generation.md
rm -f "$GIT_INDEX_FILE"
```
Expected: PASSED。

- [ ] **Step 4: 告知用户**

- 生成现在是异步：提交后立即返回，页面进度卡片自动刷新。
- 线程模式限制：重启进程会中断进行中的任务，提交入口会在 10 分钟后自动判死并允许重试。
- git 提交由用户执行。
