"""
视图层
实现：项目管理、需求管理、测试用例生成与管理的完整 CRUD 及生成流水线。
支持附件上传（doc/docx/xmind/pdf/txt/md/xlsx），通过 LLM 解析附件内容生成测试用例。
"""
import logging
import shutil
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages, auth
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse, HttpResponse
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator
from django.utils import timezone

from .forms import MCPServerConfigForm, MCPToolCallForm
from .models import (
    Project, Requirement, TestCase, MCPServerConfig, MCPToolCallLog, Skill, LLMConfig,
    GenerationTask, GENERATION_STALE_SECONDS, GENERATION_FAILED_CARD_MINUTES,
)
from .generation_runner import start_generation_task
from .skills import (
    SkillValidationError,
    extract_skill_package,
    parse_skill_markdown,
    read_skill_package,
)
from .llm_service import (
    generate_test_cases_with_skill,
    get_llm_model_options,
    list_provider_models,
    resolve_llm_model,
    test_llm_config,
)
from .mcp_service import call_mcp_tool, list_mcp_tools, test_mcp_server
from .export_utils import export_to_excel, export_to_markdown
from .attachment_parser import parse_attachment, truncate_content, SUPPORTED_EXTENSIONS

logger = logging.getLogger(__name__)

MAX_ATTACHMENT_SIZE = 20 * 1024 * 1024  # 单个附件上限 20MB
MAX_SKILL_SIZE = 100 * 1024  # 技能文件上限 100KB
MAX_SKILL_ZIP_SIZE = 5 * 1024 * 1024  # 技能包上限 5MB
SUPPORTED_SKILL_EXTENSIONS = ('.md', '.zip')

ATTACHMENT_TOO_LARGE_ERROR = (
    f'附件过大，单个文件不能超过 {MAX_ATTACHMENT_SIZE // (1024 * 1024)}MB'
)


# ─────────────────────────────────────────────
# 技能库
# ─────────────────────────────────────────────
@login_required
def skill_list(request):
    """技能库：上传、启停、删除、预览"""
    skills = Skill.objects.select_related('created_by').all()
    return render(request, 'generator/skill_list.html', {
        'skills': skills,
        'active_count': skills.filter(is_active=True).count(),
        'max_skill_size_kb': MAX_SKILL_SIZE // 1024,
    })


@login_required
@require_POST
def skill_upload(request):
    """上传 Markdown 技能文件或 zip 技能包"""
    uploaded_file = request.FILES.get('file')
    if not uploaded_file:
        messages.error(request, '请选择要上传的 Markdown 或 zip 技能文件')
        return redirect('skill_list')

    ext = Path(uploaded_file.name).suffix.lower()
    if ext not in SUPPORTED_SKILL_EXTENSIONS:
        messages.error(request, '仅支持 .md 或 .zip 格式的技能文件')
        return redirect('skill_list')

    package_bytes = None
    package_members = []
    if ext == '.md':
        if uploaded_file.size > MAX_SKILL_SIZE:
            messages.error(request, f'技能文件不能超过 {MAX_SKILL_SIZE // 1024}KB')
            return redirect('skill_list')
        try:
            text = uploaded_file.read().decode('utf-8-sig')
        except UnicodeDecodeError:
            messages.error(request, '技能文件需为 UTF-8 编码')
            return redirect('skill_list')
        markdown_name = uploaded_file.name
    else:
        if uploaded_file.size > MAX_SKILL_ZIP_SIZE:
            messages.error(request, f'技能包不能超过 {MAX_SKILL_ZIP_SIZE // (1024 * 1024)}MB')
            return redirect('skill_list')
        package_bytes = uploaded_file.read()
        try:
            text, package_members, markdown_name = read_skill_package(package_bytes)
        except SkillValidationError as exc:
            messages.error(request, str(exc))
            return redirect('skill_list')

    try:
        data = parse_skill_markdown(text, markdown_name)
    except SkillValidationError as exc:
        messages.error(request, str(exc))
        return redirect('skill_list')

    if Skill.objects.filter(name=data['name']).exists():
        messages.error(request, f'技能「{data["name"]}」已存在，请改名或先删除旧技能')
        return redirect('skill_list')

    package_dir = ''
    package_count = 0
    if package_bytes is not None:
        package_dir = f'skill_packages/{uuid.uuid4().hex}'
        try:
            package_count = extract_skill_package(package_bytes, Path(settings.MEDIA_ROOT) / package_dir)
        except SkillValidationError as exc:
            shutil.rmtree(Path(settings.MEDIA_ROOT) / package_dir, ignore_errors=True)
            messages.error(request, str(exc))
            return redirect('skill_list')

    try:
        Skill.objects.create(
            name=data['name'],
            description=data['description'],
            prompt_text=data['prompt_text'],
            source_filename=uploaded_file.name,
            package_file=uploaded_file if package_bytes is not None else None,
            package_dir=package_dir,
            package_file_count=package_count,
            created_by=request.user,
        )
    except IntegrityError:
        if package_dir:
            shutil.rmtree(Path(settings.MEDIA_ROOT) / package_dir, ignore_errors=True)
        messages.error(request, f'技能「{data["name"]}」已存在，请改名或先删除旧技能')
        return redirect('skill_list')

    messages.success(request, f'技能「{data["name"]}」已上传')
    return redirect('skill_list')


@login_required
@require_POST
def skill_toggle(request, skill_id):
    """启用/停用技能"""
    skill = get_object_or_404(Skill, id=skill_id)
    skill.is_active = not skill.is_active
    skill.save(update_fields=['is_active', 'updated_at'])
    messages.success(request, f'技能「{skill.name}」已{"启用" if skill.is_active else "停用"}')
    return redirect('skill_list')


@login_required
@require_POST
def skill_delete(request, skill_id):
    """删除技能，并清理技能包文件与解包目录"""
    skill = get_object_or_404(Skill, id=skill_id)
    name = skill.name

    if skill.package_dir:
        target = (Path(settings.MEDIA_ROOT) / skill.package_dir).resolve()
        packages_root = (Path(settings.MEDIA_ROOT) / 'skill_packages').resolve()
        if packages_root in target.parents:
            shutil.rmtree(target, ignore_errors=True)
    if skill.package_file:
        skill.package_file.delete(save=False)

    skill.delete()
    messages.success(request, f'技能「{name}」已删除')
    return redirect('skill_list')


# ─────────────────────────────────────────────
# 模型配置
# ─────────────────────────────────────────────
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
    return {
        'name': name, 'provider': provider, 'api_key': api_key,
        'base_url': base_url, 'models': models,
    }


@login_required
def llm_config_list(request):
    configs = LLMConfig.objects.order_by('-is_default', 'id')
    return render(request, 'generator/llm_config_list.html', {
        'configs': configs,
        'providers': LLMConfig.PROVIDER_CHOICES,
    })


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


# ─────────────────────────────────────────────
# 首页
# ─────────────────────────────────────────────
@login_required
def index(request):
    """系统首页：统计数据 + 最近项目"""
    projects = Project.objects.all()[:5]
    total_projects = Project.objects.count()
    total_requirements = Requirement.objects.count()
    total_cases = TestCase.objects.count()
    ctx = {
        'projects': projects,
        'total_projects': total_projects,
        'total_requirements': total_requirements,
        'total_cases': total_cases,
    }
    return render(request, 'generator/index.html', ctx)


# ─────────────────────────────────────────────
# MCP 管理
# ─────────────────────────────────────────────
@login_required
def mcp_server_list(request):
    """MCP 服务配置列表"""
    servers = MCPServerConfig.objects.all()
    return render(request, 'generator/mcp_server_list.html', {
        'servers': servers,
        'active_count': servers.filter(is_active=True).count(),
    })


@login_required
def mcp_server_create(request):
    """新增 MCP 服务配置"""
    if request.method == 'POST':
        form = MCPServerConfigForm(request.POST)
        if form.is_valid():
            server = form.save(commit=False)
            server.created_by = request.user
            server.save()
            messages.success(request, 'MCP 配置已创建')
            return redirect('mcp_server_detail', server_id=server.id)
    else:
        form = MCPServerConfigForm()

    return render(request, 'generator/mcp_server_form.html', {
        'form': form,
        'title': '新增 MCP 配置',
    })


@login_required
def mcp_server_edit(request, server_id):
    """编辑 MCP 服务配置"""
    server = get_object_or_404(MCPServerConfig, id=server_id)
    if request.method == 'POST':
        form = MCPServerConfigForm(request.POST, instance=server)
        if form.is_valid():
            form.save()
            messages.success(request, 'MCP 配置已更新')
            return redirect('mcp_server_detail', server_id=server.id)
    else:
        form = MCPServerConfigForm(instance=server)

    return render(request, 'generator/mcp_server_form.html', {
        'form': form,
        'server': server,
        'title': '编辑 MCP 配置',
    })


@login_required
def mcp_server_delete(request, server_id):
    """删除 MCP 服务配置"""
    server = get_object_or_404(MCPServerConfig, id=server_id)
    if request.method == 'POST':
        server.delete()
        messages.success(request, 'MCP 配置已删除')
        return redirect('mcp_server_list')
    return render(request, 'generator/confirm_delete.html', {
        'object': server,
        'back_url': 'mcp_server_list',
    })


@login_required
def mcp_server_detail(request, server_id):
    """MCP 服务详情与工具调用"""
    server = get_object_or_404(MCPServerConfig, id=server_id)
    call_form = MCPToolCallForm()
    logs = server.call_logs.select_related('created_by')[:10]
    return render(request, 'generator/mcp_server_detail.html', {
        'server': server,
        'call_form': call_form,
        'logs': logs,
    })


@login_required
@require_POST
def mcp_server_test(request, server_id):
    """测试 MCP 服务连接"""
    server = get_object_or_404(MCPServerConfig, id=server_id)
    result = test_mcp_server(server)
    server.last_tested_at = timezone.now()
    server.last_test_success = result.success
    server.last_test_message = result.text if result.success else result.error
    server.save(update_fields=['last_tested_at', 'last_test_success', 'last_test_message'])

    return JsonResponse({
        'success': result.success,
        'message': result.text if result.success else result.error,
        'markdown': result.markdown,
        'duration_ms': result.duration_ms,
        'data': result.data,
    }, status=200 if result.success else 400)


@login_required
@require_POST
def mcp_server_tools(request, server_id):
    """获取 MCP 工具列表"""
    server = get_object_or_404(MCPServerConfig, id=server_id)
    result = list_mcp_tools(server)
    return JsonResponse({
        'success': result.success,
        'message': result.text if result.success else result.error,
        'duration_ms': result.duration_ms,
        'tools': result.data.get('tools', []),
    }, status=200 if result.success else 400)


@login_required
@require_POST
def mcp_server_call_tool(request, server_id):
    """调用 MCP 工具"""
    server = get_object_or_404(MCPServerConfig, id=server_id)
    form = MCPToolCallForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'success': False, 'error': form.errors}, status=400)

    tool_name = form.cleaned_data['tool_name'].strip()
    arguments = form.cleaned_data['arguments_json']
    result = call_mcp_tool(server, tool_name, arguments)

    MCPToolCallLog.objects.create(
        server=server,
        tool_name=tool_name,
        arguments=arguments,
        success=result.success,
        response_data=result.data,
        response_text=result.text,
        error_message=result.error,
        duration_ms=result.duration_ms,
        created_by=request.user,
    )

    return JsonResponse({
        'success': result.success,
        'message': result.text if result.success else result.error,
        'markdown': result.markdown,
        'duration_ms': result.duration_ms,
        'data': result.data,
    }, status=200 if result.success else 400)


# ─────────────────────────────────────────────
# 登录 / 登出
# ─────────────────────────────────────────────
# def login_view(request):
#     """用户登录"""
#     if request.user.is_authenticated:
#         return redirect('index')
#     if request.method == 'POST':
#         username = request.POST.get('username', '').strip()
#         password = request.POST.get('password', '')
#         next_url = request.POST.get('next', '') or reverse('index')
#         user = auth.authenticate(request, username=username, password=password)
#         if user:
#             auth.login(request, user)
#             return redirect(next_url)
#         messages.error(request, '用户名或密码错误')
#     next_url = request.GET.get('next', reverse('index'))
#     return render(request, 'generator/login.html', {'next': next_url})


# def logout_view(request):
#     """用户登出"""
#     auth.logout(request)
#     messages.success(request, '已退出登录')
#     return redirect('login')


# ─────────────────────────────────────────────
# 项目管理
# ─────────────────────────────────────────────
@login_required
def project_list(request):
    """项目列表"""
    projects = Project.objects.all()
    return render(request, 'generator/project_list.html', {'projects': projects})


@login_required
def project_create(request):
    """创建项目"""
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        if not name:
            messages.error(request, '项目名称不能为空')
            return render(request, 'generator/project_form.html', {'action': '新建项目'})
        project = Project.objects.create(name=name, description=description,created_by_id=request.user.id)
        messages.success(request, f'项目「{project.name}」创建成功！')
        return redirect('llm_project_list')
    return render(request, 'generator/project_form.html', {'action': '新建项目'})


@login_required
def project_detail(request, project_id):
    """项目详情：需求列表"""
    project = get_object_or_404(Project, id=project_id)
    requirements = project.requirement_set.all()
    return render(request, 'generator/project_detail.html', {
        'project': project,
        'requirements': requirements,
    })


@login_required
def project_edit(request, project_id):
    """编辑项目"""
    project = get_object_or_404(Project, id=project_id)
    if request.method == 'POST':
        project.name = request.POST.get('name', '').strip() or project.name
        project.description = request.POST.get('description', '').strip()
        project.save()
        messages.success(request, '项目信息已更新')
        return redirect('llm_project_detail', project_id=project.id)
    return render(request, 'generator/project_form.html', {
        'action': '编辑项目',
        'project': project,
    })


@login_required
def project_delete(request, project_id):
    """删除项目"""
    project = get_object_or_404(Project, id=project_id)
    if request.method == 'POST':
        name = project.name
        project.delete()
        messages.success(request, f'项目「{name}」已删除')
        return redirect('llm_project_list')
    return render(request, 'generator/confirm_delete.html', {
        'object': project,
        'back_url': 'llm_project_list',
    })


# ─────────────────────────────────────────────
# 需求管理
# ─────────────────────────────────────────────
@login_required
def requirement_create(request, project_id):
    """新增需求（支持附件上传）"""
    project = get_object_or_404(Project, id=project_id)
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        raw_text = request.POST.get('raw_text', '').strip()
        uploaded_file = request.FILES.get('attachment')

        # 附件解析
        attachment_text = ''
        attachment_name = ''
        if uploaded_file:
            if uploaded_file.size > MAX_ATTACHMENT_SIZE:
                messages.error(request, ATTACHMENT_TOO_LARGE_ERROR)
                return render(request, 'generator/requirement_form.html', {
                    'project': project, 'action': '新增需求',
                })
            ext = '.' + uploaded_file.name.rsplit('.', 1)[-1].lower() if '.' in uploaded_file.name else ''
            if ext not in SUPPORTED_EXTENSIONS:
                messages.error(request, f'不支持的附件格式：{ext}，支持：{", ".join(SUPPORTED_EXTENSIONS)}')
                return render(request, 'generator/requirement_form.html', {
                    'project': project, 'action': '新增需求',
                })
            try:
                file_bytes = uploaded_file.read()
                attachment_text = parse_attachment(file_bytes, uploaded_file.name)
                attachment_name = uploaded_file.name
                uploaded_file.seek(0)  # 重置指针以便保存
            except Exception as e:
                messages.error(request, f'附件解析失败：{e}')
                return render(request, 'generator/requirement_form.html', {
                    'project': project, 'action': '新增需求',
                })

        # 如果没有文本描述也没有附件，报错
        if not raw_text and not attachment_text:
            messages.error(request, '需求描述或附件至少填写一项')
            return render(request, 'generator/requirement_form.html', {
                'project': project, 'action': '新增需求',
            })

        req = Requirement.objects.create(
            project=project,
            title=title or (uploaded_file.name if uploaded_file else '未命名需求'),
            raw_text=raw_text,
            attachment_text=attachment_text,
            attachment_name=attachment_name,
        )
        # 保存附件文件
        if uploaded_file:
            uploaded_file.seek(0)
            req.attachment.save(uploaded_file.name, uploaded_file, save=True)

        messages.success(request, f'需求「{req.title}」已保存，可以开始生成测试用例。')
        return redirect('requirement_detail', req_id=req.id)

    return render(request, 'generator/requirement_form.html', {
        'project': project,
        'action': '新增需求',
        'supported_extensions': ', '.join(sorted(SUPPORTED_EXTENSIONS)),
    })


@login_required
def requirement_detail(request, req_id):
    """需求详情：显示功能点 + 用例列表"""
    req = get_object_or_404(Requirement, id=req_id)
    cases = req.testcase_set.all()

    # 分页：支持自定义每页条数，默认 20
    try:
        page_size = int(request.GET.get('page_size', 20))
    except (TypeError, ValueError):
        page_size = 20
    page_size = min(max(page_size, 10), 100)  # 限制范围 [10, 100]
    paginator = Paginator(cases, page_size)
    try:
        page_number = int(request.GET.get('page', 1))
    except (TypeError, ValueError):
        page_number = 1
    page_number = min(max(page_number, 1), paginator.num_pages)
    page_obj = paginator.get_page(page_number)

    skills = list(_active_skills())
    latest_generation = req.generation_tasks.order_by('-id').first()
    show_generation_card = False
    if latest_generation is not None:
        if latest_generation.is_active:
            show_generation_card = True
        elif (
            latest_generation.status == GenerationTask.STATUS_FAILED
            and latest_generation.finished_at
            and latest_generation.finished_at > timezone.now() - timedelta(
                minutes=GENERATION_FAILED_CARD_MINUTES
            )
        ):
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


@login_required
def requirement_edit(request, req_id):
    """编辑需求（支持更换附件）"""
    req = get_object_or_404(Requirement, id=req_id)
    if request.method == 'POST':
        req.title = request.POST.get('title', '').strip() or req.title
        req.raw_text = request.POST.get('raw_text', '').strip()
        uploaded_file = request.FILES.get('attachment')

        if uploaded_file:
            if uploaded_file.size > MAX_ATTACHMENT_SIZE:
                messages.error(request, ATTACHMENT_TOO_LARGE_ERROR)
                return render(request, 'generator/requirement_form.html', {
                    'project': req.project, 'requirement': req, 'action': '编辑需求',
                })
            ext = '.' + uploaded_file.name.rsplit('.', 1)[-1].lower() if '.' in uploaded_file.name else ''
            if ext not in SUPPORTED_EXTENSIONS:
                messages.error(request, f'不支持的附件格式：{ext}')
                return render(request, 'generator/requirement_form.html', {
                    'project': req.project, 'requirement': req, 'action': '编辑需求',
                })
            try:
                file_bytes = uploaded_file.read()
                req.attachment_text = parse_attachment(file_bytes, uploaded_file.name)
                req.attachment_name = uploaded_file.name
                uploaded_file.seek(0)
                req.attachment.save(uploaded_file.name, uploaded_file, save=False)
            except Exception as e:
                messages.error(request, f'附件解析失败：{e}')
                return render(request, 'generator/requirement_form.html', {
                    'project': req.project, 'requirement': req, 'action': '编辑需求',
                })

        req.save()
        messages.success(request, '需求已更新')
        return redirect('requirement_detail', req_id=req.id)
    return render(request, 'generator/requirement_form.html', {
        'project': req.project,
        'requirement': req,
        'action': '编辑需求',
        'supported_extensions': ', '.join(sorted(SUPPORTED_EXTENSIONS)),
    })


@login_required
def requirement_delete(request, req_id):
    """删除需求"""
    req = get_object_or_404(Requirement, id=req_id)
    project_id = req.project_id
    if request.method == 'POST':
        req.delete()
        messages.success(request, '需求已删除')
        return redirect('llm_project_detail', project_id=project_id)
    return render(request, 'generator/confirm_delete.html', {
        'object': req,
        'back_url': 'llm_project_detail',
        'project_id': project_id,
    })


# ─────────────────────────────────────────────
# 测试用例生成流水线
# ─────────────────────────────────────────────
def _active_skills():
    return Skill.objects.filter(is_active=True).order_by('id')


def _resolve_generation_skill(skill_id):
    """返回 (skill, error)：未指定时用默认技能，指定了则必须是启用状态"""
    skill_id = (skill_id or '').strip()
    if skill_id:
        skill = Skill.objects.filter(id=skill_id, is_active=True).first() if skill_id.isdigit() else None
        if not skill:
            return None, '所选技能不存在或已停用，请到技能库检查'
        return skill, ''

    skill = _active_skills().first()
    if not skill:
        return None, '还没有可用技能，请先到技能库上传并启用一个 Markdown 技能'
    return skill, ''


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


# ─────────────────────────────────────────────
# 测试用例管理
# ─────────────────────────────────────────────
@login_required
def case_create(request, req_id):
    """手动新增测试用例"""
    req = get_object_or_404(Requirement, id=req_id)
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        if not title:
            messages.error(request, '用例标题不能为空')
            return render(request, 'generator/case_form.html', {'requirement': req, 'action': '新增用例'})
        steps_raw = request.POST.get('steps', '').strip()
        steps = [s.strip() for s in steps_raw.split('\n') if s.strip()]
        TestCase.objects.create(
            requirement=req,
            title=title,
            preconditions=request.POST.get('preconditions', '').strip(),
            steps=steps,
            expected_result=request.POST.get('expected_result', '').strip(),
            priority=request.POST.get('priority', 'Medium'),
            category=request.POST.get('category', '功能测试'),
            is_auto_generated=False,
        )
        messages.success(request, '测试用例已新增')
        return redirect('requirement_detail', req_id=req_id)
    return render(request, 'generator/case_form.html', {
        'requirement': req,
        'action': '新增用例',
        'priorities': TestCase.PRIORITY_CHOICES,
        'categories': TestCase.CATEGORY_CHOICES,
    })


@login_required
def case_edit(request, case_id):
    """编辑测试用例"""
    case = get_object_or_404(TestCase, id=case_id)
    if request.method == 'POST':
        case.title = request.POST.get('title', '').strip() or case.title
        case.preconditions = request.POST.get('preconditions', '').strip()
        steps_raw = request.POST.get('steps', '').strip()
        case.steps = [s.strip() for s in steps_raw.split('\n') if s.strip()]
        case.expected_result = request.POST.get('expected_result', '').strip()
        case.priority = request.POST.get('priority', case.priority)
        case.category = request.POST.get('category', case.category)
        case.save()
        messages.success(request, '用例已更新')
        return redirect('requirement_detail', req_id=case.requirement_id)
    return render(request, 'generator/case_form.html', {
        'case': case,
        'requirement': case.requirement,
        'action': '编辑用例',
        'priorities': TestCase.PRIORITY_CHOICES,
        'categories': TestCase.CATEGORY_CHOICES,
    })


@login_required
def case_delete(request, case_id):
    """删除测试用例"""
    case = get_object_or_404(TestCase, id=case_id)
    req_id = case.requirement_id
    page = request.GET.get('page', 1)
    if request.method == 'POST':
        case.delete()
        messages.success(request, '用例已删除')
    return redirect(f'{reverse("requirement_detail", args=[req_id])}?page={page}')


# ─────────────────────────────────────────────
# 导出
# ─────────────────────────────────────────────
@login_required
def export_excel_view(request, req_id):
    """导出 Excel"""
    return export_to_excel(req_id)


@login_required
def export_markdown_view(request, req_id):
    """导出 Markdown"""
    return export_to_markdown(req_id)


# ─────────────────────────────────────────────
# 附件解析（AJAX 接口）
# ─────────────────────────────────────────────
@login_required
@require_POST
def parse_attachment_view(request):
    """
    AJAX 接口：上传并解析附件，返回提取的文本内容。
    前端可用此接口实时预览附件解析结果，再决定是否保存。

    Request: multipart/form-data, 字段 'attachment'
    Response: JSON { success, filename, char_count, preview, full_text }
    """
    uploaded_file = request.FILES.get('attachment')
    if not uploaded_file:
        return JsonResponse({'success': False, 'error': '未上传文件'}, status=400)

    filename = uploaded_file.name
    ext = '.' + filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''

    if ext not in SUPPORTED_EXTENSIONS:
        return JsonResponse({
            'success': False,
            'error': f'不支持的文件格式：{ext}，支持格式：{", ".join(sorted(SUPPORTED_EXTENSIONS))}'
        }, status=400)

    if uploaded_file.size > MAX_ATTACHMENT_SIZE:
        return JsonResponse({
            'success': False,
            'error': ATTACHMENT_TOO_LARGE_ERROR,
        }, status=400)

    try:
        file_bytes = uploaded_file.read()
        text = parse_attachment(file_bytes, filename)
        truncated = truncate_content(text, max_chars=8000)
        preview = text[:500] + ('...' if len(text) > 500 else '')

        return JsonResponse({
            'success': True,
            'filename': filename,
            'char_count': len(text),
            'preview': preview,
            'full_text': truncated,
        })
    except Exception as e:
        logger.error('附件解析失败 [%s]: %s', filename, e)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)
