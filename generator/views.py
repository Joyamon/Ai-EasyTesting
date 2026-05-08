"""
视图层
实现：项目管理、需求管理、测试用例生成与管理的完整 CRUD 及生成流水线。
"""
import json
import logging
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages, auth
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import JsonResponse, HttpResponse
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator

from .models import Project, Requirement, TestCase
from .rule_engine import parse_requirement_by_rules, extract_features
from .llm_service import generate_test_cases_with_llm
from .export_utils import export_to_excel, export_to_markdown

logger = logging.getLogger(__name__)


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
        return redirect('project_list')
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
        return redirect('project_detail', project_id=project.id)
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
        return redirect('project_list')
    return render(request, 'generator/confirm_delete.html', {
        'object': project,
        'back_url': 'project_list',
    })


# ─────────────────────────────────────────────
# 需求管理
# ─────────────────────────────────────────────
@login_required
def requirement_create(request, project_id):
    """新增需求"""
    project = get_object_or_404(Project, id=project_id)
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        raw_text = request.POST.get('raw_text', '').strip()
        if not raw_text:
            messages.error(request, '需求描述不能为空')
            return render(request, 'generator/requirement_form.html', {
                'project': project,
                'action': '新增需求',
            })
        # 提取功能特征
        features = extract_features(raw_text)
        req = Requirement.objects.create(
            project=project,
            title=title or '未命名需求',
            raw_text=raw_text,
            extracted_features=features,

        )
        messages.success(request, f'需求「{req.title}」已保存，可以开始生成测试用例。')
        return redirect('requirement_detail', req_id=req.id)
    return render(request, 'generator/requirement_form.html', {
        'project': project,
        'action': '新增需求',
    })


@login_required
def requirement_detail(request, req_id):
    """需求详情：显示功能点 + 用例列表"""
    req = get_object_or_404(Requirement, id=req_id)
    cases = req.testcase_set.all()

    # 分页：支持自定义每页条数，默认 20
    page_size = int(request.GET.get('page_size', 20))
    page_size = min(max(page_size, 10), 100)  # 限制范围 [10, 100]
    paginator = Paginator(cases, page_size)
    page_number = int(request.GET.get('page', 1))
    page_number = min(max(page_number, 1), paginator.num_pages)
    page_obj = paginator.get_page(page_number)

    return render(request, 'generator/requirement_detail.html', {
        'requirement': req,
        'page_obj': page_obj,
        'total_cases': cases.count(),
        'features': req.extracted_features,
        'page_size': page_size,
    })


@login_required
def requirement_edit(request, req_id):
    """编辑需求"""
    req = get_object_or_404(Requirement, id=req_id)
    if request.method == 'POST':
        req.title = request.POST.get('title', '').strip() or req.title
        req.raw_text = request.POST.get('raw_text', '').strip() or req.raw_text
        req.extracted_features = extract_features(req.raw_text)
        req.save()
        messages.success(request, '需求已更新')
        return redirect('requirement_detail', req_id=req.id)
    return render(request, 'generator/requirement_form.html', {
        'project': req.project,
        'requirement': req,
        'action': '编辑需求',
    })


@login_required
def requirement_delete(request, req_id):
    """删除需求"""
    req = get_object_or_404(Requirement, id=req_id)
    project_id = req.project_id
    if request.method == 'POST':
        req.delete()
        messages.success(request, '需求已删除')
        return redirect('project_detail', project_id=project_id)
    return render(request, 'generator/confirm_delete.html', {
        'object': req,
        'back_url': 'project_detail',
        'back_id': project_id,
    })


# ─────────────────────────────────────────────
# 测试用例生成流水线
# ─────────────────────────────────────────────
@login_required
def generate_cases(request, req_id):
    """
    生成测试用例流水线：
    1. 规则引擎生成基础用例
    2. LLM 补充智能用例
    3. 合并去重，保存到数据库
    """
    req = get_object_or_404(Requirement, id=req_id)

    # 获取生成模式：rule_only / llm_only / both
    mode = request.GET.get('mode', 'both')

    # 删除已有自动生成的用例（避免重复）
    clear = request.GET.get('clear', '0') == '1'
    if clear:
        req.testcase_set.filter(is_auto_generated=True).delete()

    rule_cases = []
    llm_cases = []

    if mode in ('rule_only', 'both'):
        rule_cases = parse_requirement_by_rules(req.raw_text)

    if mode in ('llm_only', 'both'):
        llm_cases = generate_test_cases_with_llm(req.raw_text, rule_cases)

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

    messages.success(request, f'生成完成！规则引擎: {len(rule_cases)} 条，LLM: {len(llm_cases)} 条，新增保存: {saved_count} 条。')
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
