import io
import shutil
import tempfile
import urllib.parse
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from generator.forms import MCPToolCallForm
from generator.export_utils import export_to_excel
from generator.generation_runner import run_generation_task
from generator.llm_service import (
    _normalize_case,
    call_deepseek,
    generate_test_cases_with_skill,
    get_llm_model_options,
    resolve_llm_model,
    test_llm_config,
)
from generator.mcp_service import (
    MCPCallResult,
    MCPHttpClient,
    call_mcp_tool,
    list_mcp_tools,
)
from generator.models import (
    GENERATION_STALE_SECONDS,
    GenerationTask,
    LLMConfig,
    MCPServerConfig,
    Requirement,
    Skill,
    TestCase as CaseModel,
)
from generator.skills import SkillValidationError, parse_skill_markdown
from test_manager.model.models import Project


class MCPHttpServiceTests(TestCase):
    def setUp(self):
        self.server = MCPServerConfig(
            name='Remote MCP',
            service_url='https://example.com/mcp',
            token='token-123',
            timeout_seconds=10,
        )

    def _response(self, payload, headers=None, status_code=200):
        response = Mock()
        response.status_code = status_code
        response.headers = headers or {}
        response.text = '' if payload is None else __import__('json').dumps(payload)
        response.json.return_value = payload
        return response

    @patch('generator.mcp_service.requests.post')
    @patch('generator.mcp_service.requests.delete')
    def test_list_tools_uses_service_url_and_token(self, mock_delete, mock_post):
        mock_post.side_effect = [
            self._response({'jsonrpc': '2.0', 'id': 1, 'result': {'protocolVersion': '2025-06-18'}}, {'Mcp-Session-Id': 'sid-1'}),
            self._response(None, status_code=202),
            self._response({'jsonrpc': '2.0', 'id': 2, 'result': {'tools': [{'name': 'search'}]}}),
        ]

        result = list_mcp_tools(self.server)

        self.assertTrue(result.success)
        self.assertEqual(result.data['tools'][0]['name'], 'search')
        self.assertEqual(mock_post.call_args_list[0].args[0], 'https://example.com/mcp')
        headers = mock_post.call_args_list[2].kwargs['headers']
        self.assertEqual(headers['Authorization'], 'Bearer token-123')
        self.assertEqual(headers['Mcp-Session-Id'], 'sid-1')
        self.assertEqual(headers['MCP-Protocol-Version'], '2025-06-18')

    @patch('generator.mcp_service.requests.post')
    @patch('generator.mcp_service.requests.delete')
    def test_call_tool_returns_snippet_text(self, mock_delete, mock_post):
        mock_post.side_effect = [
            self._response({'jsonrpc': '2.0', 'id': 1, 'result': {'protocolVersion': '2025-06-18'}}),
            self._response(None, status_code=202),
            self._response({
                'jsonrpc': '2.0',
                'id': 2,
                'result': {
                    'content': [
                        {
                            'type': 'text',
                            'text': '```json\\n[{"title":"结果1","snippet":"第一段摘要"},{"title":"结果2","snippet":"第二段摘要"}]\\n```',
                        },
                        {'type': 'image', 'data': 'ignored'},
                    ],
                },
            }),
        ]

        result = call_mcp_tool(self.server, 'search', {'keyword': 'EasyTesting'})

        self.assertTrue(result.success)
        self.assertEqual(result.text, '第一段摘要 第二段摘要')
        self.assertEqual(result.markdown, '第一段摘要\n\n第二段摘要')

    @patch('generator.mcp_service.requests.post')
    def test_html_response_is_returned_as_readable_error(self, mock_post):
        response = Mock()
        response.status_code = 200
        response.headers = {'Content-Type': 'text/html'}
        response.text = '<!DOCTYPE html><html><body>404 Not Found</body></html>'
        response.json.side_effect = ValueError('not json')
        mock_post.return_value = response

        result = list_mcp_tools(self.server)

        self.assertFalse(result.success)
        self.assertIn('远程服务返回 HTML', result.error)


class MCPToolCallFormTests(TestCase):
    def test_arguments_json_is_parsed_as_dict(self):
        form = MCPToolCallForm(data={
            'tool_name': 'search',
            'arguments_json': '{"keyword": "EasyTesting"}',
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['arguments_json'], {'keyword': 'EasyTesting'})


class MCPToolCallViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass123')
        self.server = MCPServerConfig.objects.create(
            name='Remote MCP',
            service_url='https://example.com/mcp',
            timeout_seconds=10,
            created_by=self.user,
        )

    @patch('generator.views.call_mcp_tool')
    def test_call_tool_response_includes_markdown_text(self, mock_call_tool):
        mock_call_tool.return_value = MCPCallResult(
            success=True,
            data={'content': [{'type': 'text', 'text': '# 查询结果'}]},
            text='查询结果',
            markdown='# 查询结果',
            duration_ms=12,
        )
        self.client.force_login(self.user)

        response = self.client.post(reverse('mcp_server_call_tool', args=[self.server.id]), {
            'tool_name': 'search',
            'arguments_json': '{"keyword": "EasyTesting"}',
        })

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['message'], '查询结果')
        self.assertEqual(payload['markdown'], '# 查询结果')
        self.assertEqual(payload['data']['content'][0]['text'], '# 查询结果')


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
        self.assertIsNone(resolve_llm_model('999:whatever'))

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


class GenerateCaseModelSelectionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='case-user', password='pass123')
        self.project = Project.objects.create(
            name='LLM Project',
            description='',
            created_by=self.user,
        )
        self.requirement = Requirement.objects.create(
            project=self.project,
            title='登录需求',
            raw_text='用户输入正确账号密码后可以登录系统',
        )
        self.skill = Skill.objects.create(
            name='默认技能', description='', prompt_text='请优先覆盖回归场景',
        )
        self.llm_config = LLMConfig.objects.create(
            name='DS',
            provider='deepseek',
            api_key='sk-x',
            models=['deepseek-v4-flash', 'deepseek-v4-pro'],
            is_default=True,
            created_by=self.user,
        )

    def test_requirement_detail_shows_skill_selector(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('requirement_detail', args=[self.requirement.id]))

        self.assertContains(response, 'name="skill"')
        self.assertContains(response, '默认技能')
        self.assertNotContains(response, 'name="mode"')
        self.assertNotContains(response, '识别到的功能点')

    def test_requirement_detail_shows_model_selector(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('requirement_detail', args=[self.requirement.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="model"')
        self.assertContains(response, f'{self.llm_config.id}:deepseek-v4-flash')
        self.assertContains(response, f'{self.llm_config.id}:deepseek-v4-pro')

    @patch('generator.views.start_generation_task')
    def test_generate_cases_creates_async_task(self, mock_start):
        self.client.force_login(self.user)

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


class GenerateCasesMethodTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='method-user', password='pass123')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='Method', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='方法校验', raw_text='用户可以登录',
        )
        Skill.objects.create(name='方法技能', description='', prompt_text='生成用例')

    def test_get_is_rejected(self):
        response = self.client.get(reverse('generate_cases', args=[self.requirement.id]))
        self.assertEqual(response.status_code, 405)

    @patch('generator.views.generate_test_cases_with_skill', return_value=[])
    def test_post_is_accepted(self, mock_generate):
        response = self.client.post(
            reverse('generate_cases', args=[self.requirement.id]),
            {'clear': '0'},
        )
        self.assertEqual(response.status_code, 302)


class AttachmentSizeLimitTests(TestCase):
    MAX_SIZE = 8

    def setUp(self):
        self.user = User.objects.create_user(username='upload-user', password='pass123')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='Upload', created_by=self.user)

    def test_oversized_requirement_attachment_is_rejected(self):
        upload = SimpleUploadedFile('big.txt', b'x' * 9, content_type='text/plain')
        with patch('generator.views.MAX_ATTACHMENT_SIZE', self.MAX_SIZE, create=True):
            response = self.client.post(
                reverse('requirement_create', args=[self.project.id]),
                {'title': '超大附件', 'attachment': upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Requirement.objects.filter(title='超大附件').exists())

    def test_oversized_parse_attachment_returns_400(self):
        upload = SimpleUploadedFile('big.txt', b'x' * 9, content_type='text/plain')
        with patch('generator.views.MAX_ATTACHMENT_SIZE', self.MAX_SIZE, create=True):
            response = self.client.post(reverse('parse_attachment'), {'attachment': upload})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])


class LlmNormalizationBoundaryTests(TestCase):
    def setUp(self):
        self.config = LLMConfig.objects.create(
            name='DS', provider='deepseek', api_key='sk-x',
            models=['deepseek-v4-flash'], is_default=True,
        )

    @patch('generator.llm_service.call_llm')
    def test_non_dict_entries_are_skipped(self, mock_call):
        mock_call.return_value = '["bad", {"title": "正常用例"}]'

        cases = generate_test_cases_with_skill(
            '用户登录', skill_prompt='生成用例', model=f'{self.config.id}:deepseek-v4-flash',
        )

        self.assertEqual([case['title'] for case in cases], ['正常用例'])


class MCPTimeoutBoundaryTests(TestCase):
    def test_non_numeric_timeout_falls_back_to_default(self):
        server = MCPServerConfig(
            name='Bad Timeout',
            service_url='https://example.com/mcp',
            timeout_seconds='abc',
        )

        client = MCPHttpClient(server)

        self.assertEqual(client.timeout, 30)


class SkillMarkdownParsingTests(TestCase):
    def test_frontmatter_name_and_description_are_parsed(self):
        text = '---\nname: 边界值优先\ndescription: 侧重边界\n---\n\n请优先覆盖边界值。'

        data = parse_skill_markdown(text, 'skill.md')

        self.assertEqual(data['name'], '边界值优先')
        self.assertEqual(data['description'], '侧重边界')
        self.assertEqual(data['prompt_text'], '请优先覆盖边界值。')

    def test_missing_frontmatter_uses_filename_stem(self):
        data = parse_skill_markdown('直接输出用例。', '我的技能.md')

        self.assertEqual(data['name'], '我的技能')
        self.assertEqual(data['prompt_text'], '直接输出用例。')

    def test_empty_body_is_rejected(self):
        with self.assertRaises(SkillValidationError):
            parse_skill_markdown('---\nname: 空技能\n---\n   ', 'empty.md')

    def test_name_is_truncated_to_model_limit(self):
        data = parse_skill_markdown('正文', 'x' * 200 + '.md')

        self.assertLessEqual(len(data['name']), 100)


class SkillLibraryViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='skill-user', password='pass123')
        self.client.force_login(self.user)

    def _upload(self, filename, content, content_type='text/markdown'):
        return self.client.post(reverse('skill_upload'), {
            'file': SimpleUploadedFile(filename, content.encode('utf-8'), content_type=content_type),
        })

    def test_upload_markdown_creates_skill(self):
        response = self._upload('edge.md', '---\nname: 边界优先\ndescription: 边界\n---\n先测边界。')

        self.assertEqual(response.status_code, 302)
        skill = Skill.objects.get(name='边界优先')
        self.assertEqual(skill.prompt_text, '先测边界。')
        self.assertEqual(skill.source_filename, 'edge.md')
        self.assertTrue(skill.is_active)

    def test_upload_rejects_non_markdown(self):
        response = self._upload('skill.txt', '正文')

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Skill.objects.exists())

    def test_upload_rejects_empty_body(self):
        response = self._upload('empty.md', '---\nname: 空\n---\n')

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Skill.objects.exists())

    def test_upload_rejects_duplicate_name(self):
        Skill.objects.create(name='重复技能', prompt_text='已有')
        self._upload('dup.md', '---\nname: 重复技能\n---\n新的正文')

        self.assertEqual(Skill.objects.filter(name='重复技能').count(), 1)

    def test_upload_rejects_oversized_file(self):
        with patch('generator.views.MAX_SKILL_SIZE', 10, create=True):
            self._upload('big.md', 'x' * 11)

        self.assertFalse(Skill.objects.exists())

    def test_toggle_flips_is_active(self):
        skill = Skill.objects.create(name='可切换', prompt_text='正文')

        self.client.post(reverse('skill_toggle', args=[skill.id]))
        skill.refresh_from_db()
        self.assertFalse(skill.is_active)

    def test_delete_removes_skill(self):
        skill = Skill.objects.create(name='待删除', prompt_text='正文')

        self.client.post(reverse('skill_delete', args=[skill.id]))

        self.assertFalse(Skill.objects.filter(id=skill.id).exists())


class LLMConfigModelTests(TestCase):
    def test_masked_api_key_shows_head_and_tail(self):
        config = LLMConfig(name='DS', provider='deepseek', api_key='sk-abcdef1234567890')
        self.assertEqual(config.masked_api_key, 'sk-a****7890')

    def test_masked_api_key_hides_short_key(self):
        config = LLMConfig(name='Q', provider='qwen', api_key='abc123')
        self.assertEqual(config.masked_api_key, '****')


class SkillPackageUploadTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media_root)
        self.override.enable()
        self.user = User.objects.create_user(username='package-user', password='pass123')
        self.client.force_login(self.user)

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)

    def _zip_bytes(self, files):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        return buffer.getvalue()

    def _upload_zip(self, files, filename='skill.zip'):
        return self.client.post(reverse('skill_upload'), {
            'file': SimpleUploadedFile(filename, self._zip_bytes(files), content_type='application/zip'),
        })

    def test_zip_with_skill_md_and_assets_creates_skill(self):
        response = self._upload_zip({
            'SKILL.md': '---\nname: 包技能\ndescription: 带资源\n---\n请覆盖接口异常。',
            'assets/demo.txt': 'demo',
            'references/notes.md.txt': 'notes',
        })

        self.assertEqual(response.status_code, 302)
        skill = Skill.objects.get(name='包技能')
        self.assertEqual(skill.prompt_text, '请覆盖接口异常。')
        self.assertTrue(skill.package_dir)
        self.assertEqual(skill.package_file_count, 3)
        package_root = Path(self.media_root) / skill.package_dir
        self.assertTrue((package_root / 'assets' / 'demo.txt').exists())
        self.assertTrue(skill.package_file.name.startswith('skill_packages/'))

    def test_nested_skill_md_is_accepted(self):
        self._upload_zip({
            'pkg/SKILL.md': '---\nname: 嵌套技能\n---\n嵌套正文',
            'pkg/assets/a.txt': 'a',
        })

        self.assertTrue(Skill.objects.filter(name='嵌套技能').exists())

    def test_nested_skill_md_with_other_markdown_uses_skill_md(self):
        self._upload_zip({
            'pkg/SKILL.md': '---\nname: 嵌套多文档技能\n---\n来自嵌套 SKILL 的正文',
            'pkg/references/guide.md': '# 参考资料',
            'pkg/examples/demo.md': '# 示例',
        })

        skill = Skill.objects.get(name='嵌套多文档技能')
        self.assertEqual(skill.prompt_text, '来自嵌套 SKILL 的正文')

    def test_macosx_resource_fork_markdown_is_ignored(self):
        self._upload_zip({
            'pkg/SKILL.md': '---\nname: 压缩工具包技能\n---\n正文',
            '__MACOSX/pkg/._SKILL.md': 'junk',
            'pkg/references/guide.md': '# 参考',
        })

        skill = Skill.objects.get(name='压缩工具包技能')
        self.assertEqual(skill.package_file_count, 2)
        self.assertFalse((Path(self.media_root) / skill.package_dir / '__MACOSX').exists())

    def test_zip_without_markdown_is_rejected(self):
        self._upload_zip({'readme.txt': 'no markdown'})

        self.assertFalse(Skill.objects.exists())

    def test_multiple_markdown_without_skill_md_is_rejected(self):
        response = self._upload_zip({'a.md': '---\nname: A\n---\n正文A', 'b.md': '---\nname: B\n---\n正文B'})

        self.assertFalse(Skill.objects.exists())
        self.assertRedirects(response, reverse('skill_list'))
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any('a.md' in m and 'b.md' in m for m in messages))

    def test_zip_slip_entry_is_rejected(self):
        self._upload_zip({'SKILL.md': '---\nname: 恶意包\n---\n正文', '../evil.txt': 'x'})

        self.assertFalse(Skill.objects.exists())
        self.assertFalse((Path(self.media_root).parent / 'evil.txt').exists())

    def test_oversized_zip_is_rejected(self):
        with patch('generator.views.MAX_SKILL_ZIP_SIZE', 10, create=True):
            self._upload_zip({'SKILL.md': '---\nname: 超大\n---\n' + 'x' * 200})

        self.assertFalse(Skill.objects.exists())

    def test_delete_removes_package_directory(self):
        self._upload_zip({'SKILL.md': '---\nname: 待删除包\n---\n正文', 'a.txt': 'a'})
        skill = Skill.objects.get(name='待删除包')
        package_root = Path(self.media_root) / skill.package_dir
        self.assertTrue(package_root.exists())

        self.client.post(reverse('skill_delete', args=[skill.id]))

        self.assertFalse(package_root.exists())
        self.assertFalse(Skill.objects.filter(name='待删除包').exists())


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


class SkillGenerationValidationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='gen-skill-user', password='pass123')
        self.client.force_login(self.user)
        self.project = Project.objects.create(name='Skill Project', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='技能需求', raw_text='用户可以登录',
        )

    @patch('generator.views.generate_test_cases_with_skill')
    def test_no_active_skill_skips_llm(self, mock_generate):
        Skill.objects.create(name='停用技能', prompt_text='正文', is_active=False)

        response = self.client.post(
            reverse('generate_cases', args=[self.requirement.id]), {'clear': '0'},
        )

        self.assertEqual(response.status_code, 302)
        mock_generate.assert_not_called()

    @patch('generator.views.generate_test_cases_with_skill')
    def test_disabled_skill_selected_is_rejected(self, mock_generate):
        disabled = Skill.objects.create(name='停用技能2', prompt_text='正文', is_active=False)

        self.client.post(
            reverse('generate_cases', args=[self.requirement.id]),
            {'skill': disabled.id, 'clear': '0'},
        )

        mock_generate.assert_not_called()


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
             'expected_result': '通过', 'priority': 'P2', 'category': '功能测试'},
            {'title': '用例B', 'preconditions': '', 'steps': ['步骤1'],
             'expected_result': '通过', 'priority': 'P1', 'category': '功能测试'},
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
        self.requirement.testcase_set.create(
            title='旧用例', steps=['旧'], expected_result='旧', is_auto_generated=True,
        )
        self.task.clear_existing = True
        self.task.save(update_fields=['clear_existing'])
        mock_generate.return_value = [
            {'title': '新用例', 'preconditions': '', 'steps': ['新'],
             'expected_result': '通过', 'priority': 'P2', 'category': '功能测试'},
        ]

        run_generation_task(self.task.id, reset_connection=False)

        titles = set(self.requirement.testcase_set.values_list('title', flat=True))
        self.assertEqual(titles, {'新用例'})

    @patch('generator.generation_runner.generate_test_cases_with_skill')
    def test_clear_existing_keeps_old_cases_when_llm_empty(self, mock_generate):
        self.requirement.testcase_set.create(
            title='旧用例', steps=['旧'], expected_result='旧', is_auto_generated=True,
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



class GenerationProgressTemplateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='gen-tpl-user', password='pass123')
        self.project = Project.objects.create(name='GenTpl', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='模板需求', raw_text='内容',
        )
        Skill.objects.create(name='模板技能', description='', prompt_text='生成用例')
        LLMConfig.objects.create(
            name='DS', provider='deepseek', api_key='sk-x',
            models=['m1'], is_default=True, created_by=self.user,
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
            html, r'<button type="submit" class="btn btn-sm btn-warning"[^>]*disabled',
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
            html, r'<button type="submit" class="btn btn-sm btn-warning"[^>]*disabled',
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


class ExportFilenameTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='export-user', password='pass123')
        self.project = Project.objects.create(name='Export', created_by=self.user)
        self.requirement = Requirement.objects.create(
            project=self.project, title='商标排查SPU', raw_text='内容',
        )
        self.requirement.testcase_set.create(
            title='用例A', steps=['步骤'], expected_result='通过',
        )

    def _filename_header(self, response):
        return response['Content-Disposition']

    def test_excel_filename_uses_requirement_title(self):
        header = self._filename_header(export_to_excel(self.requirement.id))

        expected = "filename*=UTF-8''" + urllib.parse.quote('商标排查SPU测试用例.xlsx')
        self.assertIn(expected, header)

    def test_filename_sanitizes_illegal_chars(self):
        self.requirement.title = 'A/B\\C'
        self.requirement.save(update_fields=['title'])

        header = self._filename_header(export_to_excel(self.requirement.id))

        self.assertIn("filename*=UTF-8''" + urllib.parse.quote('A_B_C测试用例.xlsx'), header)
        self.assertNotIn('%2F', header)

    def test_blank_title_falls_back(self):
        self.requirement.title = '   '
        self.requirement.save(update_fields=['title'])

        header = self._filename_header(export_to_excel(self.requirement.id))

        self.assertIn("filename*=UTF-8''" + urllib.parse.quote('未命名需求测试用例.xlsx'), header)

    def test_requirement_page_offers_only_excel_export(self):
        self.client.login(username='export-user', password='pass123')

        html = self.client.get(
            reverse('requirement_detail', args=[self.requirement.id]),
        ).content.decode()

        self.assertIn('导出 Excel', html)
        self.assertNotIn('导出 Markdown', html)
        self.assertNotIn('/export/markdown/', html)


class PriorityChoicesTests(TestCase):
    def test_priority_choices_use_p0_to_p4(self):
        self.assertEqual(
            [value for value, _ in CaseModel.PRIORITY_CHOICES],
            ['P0', 'P1', 'P2', 'P3', 'P4'],
        )
        self.assertEqual(CaseModel._meta.get_field('priority').default, 'P2')

    def test_normalize_case_maps_priority_values(self):
        self.assertEqual(_normalize_case({'title': 'A', 'priority': 'P0'})['priority'], 'P0')
        self.assertEqual(_normalize_case({'title': 'A', 'priority': 'p4'})['priority'], 'P4')
        self.assertEqual(_normalize_case({'title': 'A', 'priority': '高'})['priority'], 'P1')
        self.assertEqual(_normalize_case({'title': 'A', 'priority': 'low'})['priority'], 'P3')
        self.assertEqual(_normalize_case({'title': 'A', 'priority': '未知'})['priority'], 'P2')


class RequirementDetailPaginationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='pager-user', password='pass123')
        self.project = Project.objects.create(name='分页项目', created_by=self.user)
        self.requirement = Requirement.objects.create(project=self.project, title='分页需求')
        CaseModel.objects.bulk_create([
            CaseModel(requirement=self.requirement, title=f'用例 {i}', expected_result='通过')
            for i in range(25)
        ])
        self.client.force_login(self.user)

    def _get_page(self, **params):
        return self.client.get(
            reverse('requirement_detail', args=[self.requirement.id]), params,
        ).context['page_obj']

    def test_defaults_to_twenty_per_page(self):
        page_obj = self._get_page()

        self.assertEqual(page_obj.paginator.per_page, 20)
        self.assertEqual(len(page_obj.object_list), 20)

    def test_honors_per_page_query_param(self):
        page_obj = self._get_page(per_page=10)

        self.assertEqual(page_obj.paginator.per_page, 10)
        self.assertEqual(len(page_obj.object_list), 10)

    def test_invalid_per_page_falls_back_to_default(self):
        page_obj = self._get_page(per_page='abc')

        self.assertEqual(page_obj.paginator.per_page, 20)
