"""
视图层
实现：项目管理、需求管理、测试用例生成与管理的完整 CRUD 及生成流水线。
支持附件上传（doc/docx/xmind/pdf/txt/md/xlsx），通过 LLM 解析附件内容生成测试用例。
"""
import logging
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages, auth
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import JsonResponse, HttpResponse
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator
from django.utils import timezone

from .forms import MCPServerConfigForm, MCPToolCallForm
from .models import Project, Requirement, TestCase, MCPServerConfig, MCPToolCallLog
from .rule_engine import parse_requirement_by_rules, extract_features
from .llm_service import (
    generate_test_cases_with_llm,
    generate_test_cases_from_attachment,
    get_llm_model_options,
    resolve_llm_model,
)
from .mcp_service import call_mcp_tool, list_mcp_tools, test_mcp_server
from .export_utils import export_to_excel, export_to_markdown
from .attachment_parser import parse_attachment, truncate_content, SUPPORTED_EXTENSIONS

logger = logging.getLogger(__name__)

MAX_ATTACHMENT_SIZE = 20 * 1024 * 1024  # 单个附件上限 20MB

ATTACHMENT_TOO_LARGE_ERROR = (
    f'附件过大，单个文件不能超过 {MAX_ATTACHMENT_SIZE // (1024 * 1024)}MB'
)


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

        # 特征提取（优先文本，附件作补充）
        combined_text = raw_text or attachment_text
        features = extract_features(combined_text)

        req = Requirement.objects.create(
            project=project,
            title=title or (uploaded_file.name if uploaded_file else '未命名需求'),
            raw_text=raw_text,
            extracted_features=features,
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

    return render(request, 'generator/requirement_detail.html', {
        'requirement': req,
        'page_obj': page_obj,
        'total_cases': cases.count(),
        'features': req.extracted_features,
        'page_size': page_size,
        'llm_model_options': get_llm_model_options(),
        'default_llm_model': resolve_llm_model().get('value'),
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

        combined_text = req.raw_text or req.attachment_text
        req.extracted_features = extract_features(combined_text) if combined_text else {}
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
@login_required
@require_POST
def generate_cases(request, req_id):
    """
    生成测试用例流水线：
    1. 规则引擎生成基础用例（基于需求文本）
    2. LLM 补充智能用例（文本描述 + 附件内容双通道）
    3. 合并去重，保存到数据库
    """
    req = get_object_or_404(Requirement, id=req_id)

    # 获取生成模式：rule_only / llm_only / both
    mode = request.POST.get('mode', 'both')
    if mode not in ('rule_only', 'llm_only', 'both'):
        mode = 'both'
    model_config = resolve_llm_model(request.POST.get('model'))

    # 删除已有自动生成的用例（避免重复）
    clear = request.POST.get('clear', '0') == '1'
    if clear:
        req.testcase_set.filter(is_auto_generated=True).delete()

    # 决定用于生成的文本来源
    # 优先级：文本描述 > 附件解析内容
    text_for_rule = req.raw_text.strip() if req.raw_text else ''
    attachment_content = req.attachment_text.strip() if req.attachment_text else ''

    rule_cases = []
    llm_cases = []

    if mode in ('rule_only', 'both'):
        # 规则引擎只使用文本描述（关键词匹配）
        source_text = text_for_rule or attachment_content
        if source_text:
            rule_cases = parse_requirement_by_rules(source_text)

    if mode in ('llm_only', 'both'):
        # LLM 同时接收文本描述和附件内容
        llm_cases = generate_test_cases_with_llm(
            raw_text=text_for_rule,
            rule_cases=rule_cases,
            attachment_text=attachment_content,
            model=model_config['value'],
        )

    # 合并去重（按标题）
    existing_titles = set(req.testcase_set.values_list('title', flat=True))
    saved_count = 0

    for case_data in rule_cases + llm_cases:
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
        except Exception as e:
            logger.error('保存测试用例失败: %s | %s', title, e)

    source_info = '文本描述'
    if attachment_content and not text_for_rule:
        source_info = f'附件「{req.attachment_name}」'
    elif attachment_content and text_for_rule:
        source_info = f'文本描述 + 附件「{req.attachment_name}」'

    model_info = f'，模型：{model_config["label"]}' if mode in ('llm_only', 'both') else ''
    messages.success(
        request,
        f'生成完成！来源：{source_info}，规则引擎：{len(rule_cases)} 条，'
        f'LLM：{len(llm_cases)} 条{model_info}，新增保存：{saved_count} 条。'
    )
    return redirect('requirement_detail', req_id=req_id)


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
