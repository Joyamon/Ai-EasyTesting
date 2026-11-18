import datetime
import html as _html
import io
import json
import os
from uuid import UUID

import pytz
import requests
from django.conf import settings
from django.core import serializers
from django.db.models import Q, Count, F
from django.http import JsonResponse, HttpResponse, FileResponse, Http404, HttpResponseBadRequest
from django.utils import timezone
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from test_manager.async_executor import execute_test_case_async, execute_test_case_multiple_async, execute_test_suite_async
from test_manager.forms import ProjectForm, EnvironmentForm, TestCaseForm, TestSuiteForm, TestCaseGroupForm, \
    TestSuiteGroupForm, GenerateReportForm, ProjectCommonConfigForm
from test_manager.model.models import Project, TestCase, TestSuite, TestRun, TestReport, TestResult, Environment, \
    TestCaseGroup, TestSuiteGroup, TestSuiteCase, TestSuiteRun

from test_manager.utils.chart import generate_time_series_data
from test_manager.utils.ai_fill import AIFillError, AIFillUnavailable, generate_assertions
from test_manager.utils.curl_parser import CurlParseError, parse_curl
from test_manager.utils.dashboard_stats import get_dashboard_stats
from test_manager.utils.export import export_test_case
from test_manager.utils.preview_request import perform_preview_request, merge_temp_auth_headers
from test_manager.utils.httprunner_executor import execute_test_case, execute_test_suite
from test_manager.utils.notification import create_test_run_notification, create_test_suite_run_notification
from test_manager.utils.report_analysis import (
    annotate_report_metrics,
    report_list_summary,
    report_results_queryset,
    report_summary,
)
from test_manager.utils.run_export import export_run_results
from test_manager.views.common import paginate_queryset


def _get_accessible_test_case(request, pk):
    """非超级管理员只能操作自己创建的测试用例"""
    queryset = TestCase.objects.all()
    if not request.user.is_superuser:
        queryset = queryset.filter(created_by=request.user)
    return get_object_or_404(queryset, pk=pk)


def _pass_rate_payload(series):
    totals = [item['passed'] + item['failed'] + item['error'] for item in series]
    rates = [
        round(item['passed'] * 100.0 / total, 1) if total else None
        for item, total in zip(series, totals)
    ]
    return {
        'labels': [item['date'][5:] for item in series],
        'rates': rates,
        'totals': totals,
    }


@login_required
def dashboard(request):
    tz = pytz.timezone(settings.TIME_ZONE)

    daily_data = generate_time_series_data(mode='daily', tz=tz)
    monthly_data = generate_time_series_data(mode='monthly', tz=tz)
    yearly_data = generate_time_series_data(mode='yearly', tz=tz)

    stats = get_dashboard_stats()

    context = {
        'stats': stats,
        'api_pass_rate_data': _pass_rate_payload(stats['api']['pass_rate_30d']),
        'ui_pass_rate_data': _pass_rate_payload(stats['ui']['pass_rate_30d']),
        'daily_data_json': daily_data,
        'monthly_data_json': monthly_data,
        'yearly_data_json': yearly_data,
    }

    return render(request, 'test_manager/dashboard.html', context)


@login_required
def project_list(request):
    all_projects = Project.objects.all().order_by('-created_at')

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 10)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10

    projects = paginate_queryset(request, all_projects, per_page)

    return render(request, 'test_manager/project_list.html', {
        'projects': projects,
        'per_page': per_page
    })


@login_required
def project_create(request):
    if request.method == 'POST':
        form = ProjectForm(request.POST)
        if form.is_valid():
            project = form.save(commit=False)
            project.created_by = request.user
            project.save()
            messages.success(request, '项目创建成功')
            return redirect('project_detail', pk=project.pk)
    else:
        form = ProjectForm()

    return render(request, 'test_manager/project_form.html', {'form': form, 'title': '新增项目'})


@login_required
def project_detail(request, pk):
    project = get_object_or_404(Project, pk=pk)

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 5)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 5

    # 分页获取环境、测试用例、测试套件和测试运行
    all_environments = Environment.objects.filter(project=project)
    all_test_cases = TestCase.objects.filter(project=project)
    all_test_suites = TestSuite.objects.filter(project=project)
    all_test_runs = TestRun.objects.filter(project=project).order_by('-created_at')

    environments = paginate_queryset(request, all_environments, per_page)
    test_cases = paginate_queryset(request, all_test_cases, per_page)
    test_suites = paginate_queryset(request, all_test_suites, per_page)
    test_runs = paginate_queryset(request, all_test_runs, per_page)

    context = {
        'project': project,
        'environments': environments,
        'test_cases': test_cases,
        'test_suites': test_suites,
        'test_runs': test_runs,
        'per_page': per_page,
        'all_environments_count': all_environments.count(),
        'all_test_cases_count': all_test_cases.count(),
        'all_test_suites_count': all_test_suites.count(),
        'all_test_runs_count': all_test_runs.count(),
    }

    return render(request, 'test_manager/project_detail.html', context)


@login_required
def project_edit(request, pk):
    project = get_object_or_404(Project, pk=pk)

    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            form.save()
            messages.success(request, '项目更新成功')
            return redirect('project_detail', pk=project.pk)
    else:
        form = ProjectForm(instance=project)

    return render(request, 'test_manager/project_form.html', {'form': form, 'title': '编辑项目'})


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


@login_required
def project_delete(request, pk):
    # 删除项目时，检查该项目是否存在关联的测试用例、测试套件或测试运行
    project = get_object_or_404(Project, pk=pk)
    if project.test_runs.exists() or project.test_suites.exists() or project.test_cases.exists():
        messages.warning(request, '无法删除具有关联测试用例、测试套件或测试运行的项目')
        return redirect('project_list')
    if request.method == 'POST':
        project.delete()
        messages.success(request, '项目删除成功')
        return redirect('project_list')

    return render(request, 'test_manager/test_project_confirm_delete.html', {'project': project})


# Environment views
@login_required
def environment_list(request):
    project_id = request.GET.get('project')

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 10)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10

    if project_id:
        all_environments = Environment.objects.filter(project_id=project_id).order_by('-created_at')
        project = get_object_or_404(Project, pk=project_id)
        environments = paginate_queryset(request, all_environments, per_page)
        context = {
            'environments': environments,
            'project': project,
            'per_page': per_page,
            'total_count': all_environments.count()
        }
    else:
        all_environments = Environment.objects.all().order_by('-created_at')
        environments = paginate_queryset(request, all_environments, per_page)
        context = {
            'environments': environments,
            'per_page': per_page,
            'total_count': all_environments.count()
        }

    return render(request, 'test_manager/environment_list.html', context)


@login_required
def environment_create(request):
    project_id = request.GET.get('project')

    if request.method == 'POST':
        form = EnvironmentForm(request.POST)
        if form.is_valid():
            environment = form.save()
            messages.success(request, '新增环境成功')
            return redirect('environment_detail', pk=environment.pk)
    else:
        initial = {}
        if project_id:
            initial['project'] = project_id
        form = EnvironmentForm(initial=initial)

    return render(request, 'test_manager/environment_form.html', {'form': form, 'title': '新增环境'})


@login_required
def environment_detail(request, pk):
    environment = get_object_or_404(Environment, pk=pk)

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 5)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 5

    # 分页获取测试运行
    all_test_runs = environment.test_runs.all().order_by('-created_at')
    test_runs = paginate_queryset(request, all_test_runs, per_page)

    context = {
        'environment': environment,
        'test_runs': test_runs,
        'per_page': per_page,
        'total_test_runs': all_test_runs.count()
    }

    return render(request, 'test_manager/environment_detail.html', context)


@login_required
def environment_edit(request, pk):
    environment = get_object_or_404(Environment, pk=pk)

    if request.method == 'POST':
        form = EnvironmentForm(request.POST, instance=environment)
        if form.is_valid():
            form.save()
            messages.success(request, '编辑环境成功')
            return redirect('environment_detail', pk=environment.pk)
    else:
        form = EnvironmentForm(instance=environment)

    return render(request, 'test_manager/environment_form.html', {'form': form, 'title': '编辑环境'})


@login_required
@require_POST
def environment_toggle_debug(request, pk):
    environments = Environment.objects.select_related('project')
    if not request.user.is_superuser:
        environments = environments.filter(project__created_by=request.user)
    environment = environments.filter(pk=pk).first()
    if environment is None:
        return JsonResponse({'success': False, 'error': '环境不存在'}, status=404)
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': '无效的请求数据'}, status=400)

    environment.allow_debug_requests = bool(data.get('allow_debug', False))
    environment.save(update_fields=['allow_debug_requests'])
    return JsonResponse({'success': True, 'allow_debug_requests': environment.allow_debug_requests})


@login_required
def environment_delete(request, pk):
    # 删除环境时，检查该环境是否存在关联的测试运行
    environment = get_object_or_404(Environment, pk=pk)
    if environment.test_runs.exists():
        messages.warning(request, '不能删除关联测试运行的环境')
        return redirect('environment_list')
    if request.method == 'POST':
        environment.delete()
        messages.success(request, '环境删除成功')
        return redirect('environment_list')

    return render(request, 'test_manager/test_environment_confirm_delete.html', {'environment': environment})


@login_required
def test_case_list(request):
    project_id = request.GET.get('project')
    group_id = request.GET.get('group')
    search_query = request.GET.get('search', '')

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 10)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10

    if project_id:
        project = get_object_or_404(Project, pk=project_id)

        # 构建查询条件
        query = Q(project=project)

        # 如果指定了分组，则只显示该分组下的测试用例
        if group_id:
            group = get_object_or_404(TestCaseGroup, pk=group_id)
            query &= Q(group=group)

            # 获取当前分组的所有子分组
            child_groups = TestCaseGroup.objects.filter(project=project, parent=group)
        else:
            # 获取项目的所有顶级分组
            child_groups = TestCaseGroup.objects.filter(project=project, parent=None)

        # 如果有搜索查询，添加搜索条件
        if search_query:
            query &= (Q(name__icontains=search_query) |
                      Q(description__icontains=search_query) |
                      Q(request_url__icontains=search_query))

        all_test_cases = TestCase.objects.filter(query,test_type='api').select_related('project', 'group').order_by('-created_at')
        test_cases = paginate_queryset(request, all_test_cases, per_page)

        context = {
            'test_cases': test_cases,
            'project': project,
            'current_group': group if group_id else None,
            'child_groups': child_groups,
            'per_page': per_page,
            'total_count': all_test_cases.count(),
            'search_query': search_query
        }
    else:
        # 构建查询条件
        query = Q()

        # 如果有搜索查询，添加搜索条件
        if search_query:
            query &= (Q(name__icontains=search_query) |
                      Q(description__icontains=search_query) |
                      Q(request_url__icontains=search_query))

        all_test_cases = TestCase.objects.filter(query,test_type='api').select_related('project', 'group').order_by('-created_at')
        test_cases = paginate_queryset(request, all_test_cases, per_page)

        context = {
            'test_cases': test_cases,
            'per_page': per_page,
            'total_count': all_test_cases.count(),
            'search_query': search_query
        }

    return render(request, 'test_manager/test_case_list.html', context)


def _common_config_counts(project):
    """项目公共配置数量；无项目或数据异常时返回 0。"""
    if project is None:
        return 0, 0
    headers = project.common_headers if isinstance(project.common_headers, dict) else {}
    rules = project.common_validation_rules if isinstance(project.common_validation_rules, list) else []
    return len(headers), len(rules)


def _debug_environments(project):
    """项目下允许试运行的环境；无项目时返回空列表。"""
    if project is None:
        return []
    return list(
        Environment.objects.filter(project=project, allow_debug_requests=True).order_by('name')
    )


def _user_debug_environments(user):
    """当前用户可见的、允许试运行的环境（模板按所选项目过滤）。"""
    qs = Environment.objects.filter(allow_debug_requests=True).select_related('project')
    if not user.is_superuser:
        qs = qs.filter(project__created_by=user)
    return list(qs.order_by('project__name', 'name'))


@login_required
@require_POST
def test_case_parse_curl(request):
    try:
        payload = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': '无效的请求数据'}, status=400)

    try:
        result = parse_curl(payload.get('command') or '')
    except CurlParseError as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=400)

    return JsonResponse({'success': True, **result})


@login_required
@require_POST
def test_case_preview_request(request):
    try:
        payload = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': '无效的请求数据'}, status=400)

    environments = Environment.objects.select_related('project')
    if not request.user.is_superuser:
        environments = environments.filter(project__created_by=request.user)
    environment = environments.filter(pk=payload.get('environment')).first()
    if environment is None or not environment.allow_debug_requests:
        return JsonResponse({'success': False, 'error': '该环境未开启调试请求'}, status=403)

    request_url = (payload.get('request_url') or '').strip()
    if not request_url:
        return JsonResponse({'success': False, 'error': '请先填写请求 URL'}, status=400)

    headers = merge_temp_auth_headers(
        payload.get('request_headers') or {},
        cookie=payload.get('auth_cookie'),
        token=payload.get('auth_token'),
    )

    try:
        result = perform_preview_request(
            environment,
            (payload.get('request_method') or 'GET').upper(),
            request_url,
            headers,
            payload.get('request_body'),
            payload.get('request_body_format') or 'json',
        )
    except requests.RequestException as exc:
        return JsonResponse({'success': False, 'error': f'请求失败：{exc}'}, status=400)

    return JsonResponse({'success': True, **result})


@login_required
@require_POST
def test_case_ai_fill(request):
    try:
        payload = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': '无效的请求数据'}, status=400)

    if not (payload.get('request_url') or '').strip():
        return JsonResponse({'success': False, 'error': '请先填写请求 URL'}, status=400)

    try:
        result = generate_assertions(payload, payload.get('response_sample') or '')
    except AIFillUnavailable as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=400)
    except AIFillError as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=400)

    return JsonResponse({'success': True, **result})


@login_required
def test_case_create(request):
    project_id = request.GET.get('project')

    if request.method == 'POST':
        form = TestCaseForm(request.POST)
        if form.is_valid():
            test_case = form.save(commit=False)
            test_case.created_by = request.user
            test_case.save()
            messages.success(request, '测试用例新增成功')
            return redirect('test_case_detail', pk=test_case.pk)
    else:
        initial = {}
        if project_id:
            initial['project'] = project_id
        form = TestCaseForm(initial=initial)

    # GET 时 form.instance.project 尚未设置（initial 只影响渲染），按 project_id 查询
    form_project = form.instance.project if form.instance.project_id else None
    if form_project is None and project_id:
        try:
            form_project = Project.objects.filter(pk=project_id).first()
        except (ValueError, TypeError):
            form_project = None
    common_headers_count, common_rules_count = _common_config_counts(form_project)
    return render(request, 'test_manager/test_case_form.html', {
        'form': form,
        'title': '新增测试用例',
        'common_headers_count': common_headers_count,
        'common_rules_count': common_rules_count,
        'form_project': form_project,
        'debug_environments': _user_debug_environments(request.user),
    })


@login_required
def test_case_detail(request, pk):
    test_case = get_object_or_404(TestCase, pk=pk)

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 10)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10

    # 分页获取测试结果
    all_test_results = TestResult.objects.filter(test_case=test_case).order_by('-created_at')
    test_results = paginate_queryset(request, all_test_results, per_page)

    context = {
        'test_case': test_case,
        'test_results': test_results,
        'per_page': per_page,
        'total_results': all_test_results.count()
    }

    return render(request, 'test_manager/test_case_detail.html', context)


@login_required
def test_case_edit(request, pk):
    test_case = get_object_or_404(TestCase, pk=pk)

    if request.method == 'POST':
        form = TestCaseForm(request.POST, instance=test_case)
        if form.is_valid():
            form.save()
            messages.success(request, '测试用例更新成功')
            return redirect('test_case_detail', pk=test_case.pk)
    else:
        form = TestCaseForm(instance=test_case)

    common_headers_count, common_rules_count = _common_config_counts(getattr(form.instance, 'project', None))
    return render(request, 'test_manager/test_case_form.html', {
        'form': form,
        'title': '编辑测试用例',
        'common_headers_count': common_headers_count,
        'common_rules_count': common_rules_count,
        'form_project': getattr(form.instance, 'project', None),
        'debug_environments': _user_debug_environments(request.user),
    })


@login_required
@require_POST
def test_case_skip_update(request, pk):
    try:
        test_case = _get_accessible_test_case(request, pk)
        data = json.loads(request.body)
        test_case.skip_test = bool(data.get('skip', False))
        test_case.save(update_fields=['skip_test'])
        return JsonResponse({'success': True})
    except TestCase.DoesNotExist:
        return JsonResponse({'success': False, 'error': '测试用例不存在'}, status=404)
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({'success': False, 'error': '无效的请求数据'}, status=400)


@login_required
@require_POST
def test_case_copy(request, pk):
    test_case = _get_accessible_test_case(request, pk)
    new_test_case = TestCase.objects.create(
        name=test_case.name,
        description=test_case.description,
        project=test_case.project,
        group=test_case.group,
        request_method=test_case.request_method,
        request_url=test_case.request_url,
        request_headers=test_case.request_headers,
        request_body=test_case.request_body,
        request_body_format=test_case.request_body_format,
        expected_status_code=test_case.expected_status_code,
        validation_rules=test_case.validation_rules,
        extract_params=test_case.extract_params,
        skip_test=test_case.skip_test,
        created_by=request.user
    )
    messages.success(request, f'复制成功: {new_test_case.name}')
    return redirect('test_case_list')


@login_required
@require_POST
def test_case_delete(request, pk):
    test_case = _get_accessible_test_case(request, pk)
    name = test_case.name
    test_case.delete()
    messages.success(request, f'删除成功: {name}')
    return redirect('test_case_list')


@login_required
def test_case_export(request):
    # 导出测试用例，支持查询参数过滤
    from django.db.models import Q

    cases = TestCase.objects.all()
    if not request.user.is_superuser:
        cases = cases.filter(created_by=request.user)

    # 支持查询参数过滤
    project_id = request.GET.get('project_id')
    group_id = request.GET.get('group_id')
    name = request.GET.get('name')

    if project_id:
        cases = cases.filter(project_id=project_id)
    if group_id:
        cases = cases.filter(group_id=group_id)
    if name:
        cases = cases.filter(name__icontains=name)

    return export_test_case(cases)


@login_required
def test_case_run(request, pk):
    test_case = get_object_or_404(TestCase, pk=pk)
    # 判断是否需要跳过
    if test_case.skip_test:
        messages.warning(request, '测试用例已标记跳过，将不再执行')
        return redirect('test_case_list')
    if request.method == 'POST':
        environment_id = request.POST.get('environment')
        if not environment_id:
            messages.error(request, '请先选择环境')
            return redirect('test_case_detail', pk=test_case.pk)

        environment = get_object_or_404(Environment, pk=environment_id)

        test_run = TestRun.objects.create(
            name=f"Single run: {test_case.name}",
            project=test_case.project,
            environment=environment,
            status='running',
            start_time=timezone.now(),
            created_by=request.user
        )
        # 多次执行放在同一个后台线程中顺序完成，避免并发改写同一个 TestRun
        execute_test_case_multiple_async(
            test_case=test_case,
            environment=environment,
            test_run=test_run,
            user=request.user,
            execute_test_case_func=execute_test_case,
            times=test_case.times,
        )

        messages.success(
            request,
            f'测试用例执行已开始。您可以在测试运行详情页中查看结果'
        )
        return redirect('test_run_detail', pk=test_run.pk)

    environments = Environment.objects.filter(project=test_case.project)
    return render(request, 'test_manager/test_case_run.html', {'test_case': test_case, 'environments': environments})


# Test Suite views
@login_required
def test_suite_list(request):
    project_id = request.GET.get('project')
    group_id = request.GET.get('group')
    search_query = request.GET.get('search', '')

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 10)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10

    # 初始化查询条件
    query = Q()

    if project_id:
        project = get_object_or_404(Project, pk=project_id)
        # 添加项目条件
        query &= Q(project=project)

        # 如果指定了分组，则只显示该分组下的测试套件
        if group_id:
            group = get_object_or_404(TestSuiteGroup, pk=group_id)
            query &= Q(group=group)

            # 获取当前分组的所有子分组
            child_groups = TestSuiteGroup.objects.filter(project=project, parent=group)
        else:
            # 获取项目的所有顶级分组
            child_groups = TestSuiteGroup.objects.filter(project=project, parent=None)

        # 如果有搜索查询，添加搜索条件
        if search_query:
            query &= (Q(name__icontains=search_query) |
                      Q(description__icontains=search_query))

        # 应用查询条件
        all_test_suites = TestSuite.objects.filter(query).select_related('project', 'group').order_by('-created_at')
        test_suites = paginate_queryset(request, all_test_suites, per_page)

        context = {
            'test_suites': test_suites,
            'project': project,
            'current_group': group if group_id else None,
            'child_groups': child_groups,
            'per_page': per_page,
            'total_count': all_test_suites.count(),
            'search_query': search_query
        }
    else:
        # 如果有搜索查询，添加搜索条件
        if search_query:
            query &= (Q(name__icontains=search_query) |
                      Q(description__icontains=search_query))

        all_test_suites = TestSuite.objects.filter(query).select_related('project', 'group').order_by('-created_at')
        test_suites = paginate_queryset(request, all_test_suites, per_page)

        context = {
            'test_suites': test_suites,
            'per_page': per_page,
            'total_count': all_test_suites.count(),
            'search_query': search_query
        }

    return render(request, 'test_manager/test_suite_list.html', context)


@login_required
def test_suite_create(request):
    project_id = request.GET.get('project')

    if request.method == 'POST':
        form = TestSuiteForm(request.POST)
        if form.is_valid():
            test_suite = form.save(commit=False)
            test_suite.created_by = request.user
            test_suite.save()
            messages.success(request, '测试套件创建成功')
            return redirect('test_suite_detail', pk=test_suite.pk)
    else:
        initial = {}
        if project_id:
            initial['project'] = project_id
        form = TestSuiteForm(initial=initial)

    return render(request, 'test_manager/test_suite_form.html', {'form': form, 'title': '新增测试套件'})


@login_required
def test_suite_detail(request, pk):
    test_suite = get_object_or_404(TestSuite, pk=pk)

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 10)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10

    # 分页获取测试用例和测试运行
    all_test_suite_cases = TestSuiteCase.objects.filter(test_suite=test_suite).order_by('order')
    all_test_runs = TestRun.objects.filter(test_suite=test_suite).order_by('-created_at')

    test_suite_cases = paginate_queryset(request, all_test_suite_cases, per_page)
    test_runs = paginate_queryset(request, all_test_runs, per_page)

    # 获取项目中的所有测试用例，而不仅仅是未添加到套件的测试用例
    project_test_cases = TestCase.objects.filter(project=test_suite.project)

    # 获取项目中的所有测试用例分组（预取用例，避免循环 N+1）
    test_case_groups = TestCaseGroup.objects.filter(
        project=test_suite.project
    ).prefetch_related('test_cases')

    # 获取每个分组下的测试用例（复用预取缓存，不触发额外 SQL）
    grouped_test_cases = {}
    for group in test_case_groups:
        group_test_cases = group.test_cases.all()
        if group_test_cases.exists():
            grouped_test_cases[group.id] = {
                'group': group,
                'test_cases': group_test_cases
            }

    # 获取未分组的测试用例
    ungrouped_test_cases = TestCase.objects.filter(project=test_suite.project, group__isnull=True)

    # 获取已添加到测试套件的测试用例ID列表
    added_test_case_ids = TestSuiteCase.objects.filter(test_suite=test_suite).values_list('test_case_id', flat=True)

    # 获取项目的所有环境
    environments = Environment.objects.filter(project=test_suite.project)

    context = {
        'test_suite': test_suite,
        'test_suite_cases': test_suite_cases,
        'test_runs': test_runs,
        'project_test_cases': project_test_cases,
        'grouped_test_cases': grouped_test_cases,
        'ungrouped_test_cases': ungrouped_test_cases,
        'added_test_case_ids': list(added_test_case_ids),
        'environments': environments,
        'per_page': per_page,
        'total_cases': all_test_suite_cases.count(),
        'total_runs': all_test_runs.count()
    }

    return render(request, 'test_manager/test_suite_detail.html', context)


@login_required
def test_suite_edit(request, pk):
    test_suite = get_object_or_404(TestSuite, pk=pk)

    if request.method == 'POST':
        form = TestSuiteForm(request.POST, instance=test_suite)
        if form.is_valid():
            form.save()
            messages.success(request, '更新测试套件成功')
            return redirect('test_suite_detail', pk=test_suite.pk)
    else:
        form = TestSuiteForm(instance=test_suite)

    return render(request, 'test_manager/test_suite_form.html', {'form': form, 'title': '编辑测试套件'})


@login_required
def test_suite_run(request, pk):
    """
    异步执行测试套件
    """
    test_suite = get_object_or_404(TestSuite, pk=pk)

    if request.method == 'POST':
        environment_id = request.POST.get('environment')
        if not environment_id:
            messages.error(request, '请先选择一个环境')
            return redirect('test_suite_detail', pk=test_suite.pk)

        environment = get_object_or_404(Environment, pk=environment_id)

        # 获取每个测试用例的环境设置（非法参数直接跳过，避免 500）
        case_environments = {}
        for key, value in request.POST.items():
            if not key.startswith('case_environment_') or not value:
                continue
            try:
                case_id = int(key.replace('case_environment_', '', 1))
                environment_id_for_case = int(value)
            except (TypeError, ValueError):
                continue
            case_environments[case_id] = environment_id_for_case

        # 获取测试套件中的所有测试用例，并判断是否有活跃用例
        test_suite_cases = TestSuiteCase.objects.filter(test_suite=test_suite).select_related('test_case')

        # 检查测试套件是否为空
        if not test_suite_cases.exists():
            messages.warning(request, '测试套件为空，请先添加测试用例')
            return redirect('test_suite_detail', pk=test_suite.pk)

        # 统计活跃和跳过的测试用例
        active_cases = []
        skipped_cases = []

        for suite_case in test_suite_cases:
            test_case = suite_case.test_case
            if test_case.skip_test:
                skipped_cases.append({
                    'id': test_case.id,
                    'name': test_case.name,
                    'order': suite_case.order
                })
            else:
                active_cases.append({
                    'id': test_case.id,
                    'order': suite_case.order
                })

        # 如果所有用例都被跳过，则提示用户
        if len(active_cases) == 0:
            messages.warning(
                request,
                '测试套件中的所有测试用例都已设置为跳过执行，没有可执行的测试用例'
            )
            return redirect('test_suite_detail', pk=test_suite.pk)

        # 创建测试运行记录
        test_run = TestRun.objects.create(
            name=request.POST.get('name', f"Suite run: {test_suite.name}"),
            project=test_suite.project,
            test_suite=test_suite,
            environment=environment,
            status='running',  # 初始状态为运行中
            start_time=timezone.now(),
            created_by=request.user
        )

        # 为跳过的用例创建测试运行用例记录（状态为skipped）
        for skipped_case in skipped_cases:
            TestResult.objects.create(
                test_run=test_run,
                test_case_id=skipped_case['id'],
                environment=environment,
                status='skipped',
                skip_reason='用例标记为跳过执行'

            )

        # 准备异步执行的用例列表（只包含活跃用例）
        active_case_ids = [case['id'] for case in active_cases]
        # 异步执行测试套件（只执行活跃用例）
        execute_test_suite_async(
            test_suite=test_suite,
            environment=environment,
            case_environments=case_environments,
            test_run=test_run,
            user=request.user,
            execute_test_suite_func=execute_test_suite,
            active_case_ids=active_case_ids  # 新增参数，只执行这些用例
        )

        # 如果有跳过的用例，在消息中提示用户
        if skipped_cases:
            skipped_count = len(skipped_cases)
            active_count = len(active_cases)
            messages.info(
                request,
                f'测试套件开始执行。{active_count}个用例将执行，{skipped_count}个用例已跳过'
            )
        else:
            messages.success(
                request,
                f'测试套件已开始执行。您可以在测试运行详情页中查看结果'
            )

        return redirect('test_run_detail', pk=test_run.pk)

    # GET 请求处理
    environments = Environment.objects.filter(project=test_suite.project)

    # 获取测试套件用例，并标注哪些用例将被跳过
    test_suite_cases = TestSuiteCase.objects.filter(
        test_suite=test_suite
    ).select_related('test_case').order_by('order')

    # 为每个用例添加是否跳过的标记
    for suite_case in test_suite_cases:
        suite_case.will_skip = suite_case.test_case.skip_test

    return render(request, 'test_manager/test_suite_run.html', {
        'test_suite': test_suite,
        'environments': environments,
        'test_suite_cases': test_suite_cases,
        'skipped_count': sum(1 for sc in test_suite_cases if sc.test_case.skip_test)
    })


@login_required
@require_POST
def test_suite_delete(request, pk):
    test_suite = get_object_or_404(TestSuite, pk=pk)
    name = str(test_suite)
    test_suite.delete()
    messages.success(request, f'测试套件{name}删除成功')
    return redirect("test_suite_list")


# Test Run views
@login_required
def test_run_list(request):
    project_id = request.GET.get('project')

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 10)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10

    if project_id:
        all_test_runs = TestRun.objects.filter(project_id=project_id).order_by('-created_at')
        project = get_object_or_404(Project, pk=project_id)
        test_runs = paginate_queryset(request, all_test_runs, per_page)
        context = {
            'test_runs': test_runs,
            'project': project,
            'per_page': per_page,
            'total_count': all_test_runs.count()

        }
    else:
        all_test_runs = TestRun.objects.all().order_by('-created_at')
        test_runs = paginate_queryset(request, all_test_runs, per_page)
        context = {
            'test_runs': test_runs,
            'per_page': per_page,
            'total_count': all_test_runs.count()
        }

    return render(request, 'test_manager/test_run_list.html', context)


@login_required
def test_run_detail(request, pk):
    test_run = get_object_or_404(TestRun, pk=pk)

    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 10)
    status = request.GET.get('status', '')
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10

    # 统计必须基于全部结果，不能受状态筛选影响
    stats = TestResult.objects.filter(test_run=test_run).aggregate(
        total=Count('id'),
        passed=Count('id', filter=Q(status='passed')),
        failed=Count('id', filter=Q(status='failed')),
        error=Count('id', filter=Q(status='error')),
        skipped=Count('id', filter=Q(status='skipped')),
    )
    total_tests = stats['total']
    passed_tests = stats['passed']
    failed_tests = stats['failed']
    error_tests = stats['error']
    skipped_tests = stats['skipped']

    # 分页获取测试结果（状态筛选只影响列表，不影响统计）
    all_test_results = TestResult.objects.filter(test_run=test_run)
    if status:
        all_test_results = all_test_results.filter(status=status)
    test_results = paginate_queryset(request, all_test_results, per_page)

    context = {
        'test_run': test_run,
        'test_results': test_results,
        'total_tests': total_tests,
        'passed_tests': passed_tests,
        'failed_tests': failed_tests,
        'error_tests': error_tests,
        'skipped_tests': skipped_tests,
        'per_page': per_page,
        'total_results': total_tests,
    }

    return render(request, 'test_manager/test_run_detail.html', context)


@login_required
def test_run_export_results(request, pk):
    test_run = get_object_or_404(TestRun, pk=pk)

    fmt = request.GET.get('format', 'json')
    if fmt not in ('json', 'csv', 'html'):
        return HttpResponseBadRequest('不支持的导出格式')

    status = request.GET.get('status', 'all')
    results = test_run.test_results.select_related('test_case').order_by('id')
    if status in ('passed', 'failed', 'error'):
        results = results.filter(status=status)

    include_details = request.GET.get('details', '1') not in ('0', 'false')
    return export_run_results(test_run, results, fmt, include_details)


@login_required
def test_run_delete(request, pk):
    test_run = get_object_or_404(TestRun, pk=pk)
    if request.method == 'POST':
        test_run.delete()
        messages.success(request, '测试运行删除成功')
        return redirect('test_run_list')
    return render(request, 'test_manager/test_run_confirm_delete.html', {'test_run': test_run})


def is_admin(request, user):
    """检查用户是否是管理员"""
    if user.is_superuser:
        return True
    messages.error(request, '您不是管理员，无法访问此页面。')
    return False


# 测试用例分组视图
@login_required
def test_case_group_list(request):
    project_id = request.GET.get('project')

    if project_id:
        project = get_object_or_404(Project, pk=project_id)
        # 获取顶级分组
        root_groups = TestCaseGroup.objects.filter(project=project, parent=None).order_by('name')
        context = {
            'project': project,
            'root_groups': root_groups,
        }
    else:
        # 获取所有项目的顶级分组
        projects = Project.objects.all()
        project_groups = []
        for project in projects:
            root_groups = TestCaseGroup.objects.filter(project=project, parent=None).order_by('name')
            if root_groups.exists():
                project_groups.append({
                    'project': project,
                    'root_groups': root_groups,
                })

        context = {
            'project_groups': project_groups,
            'projects': projects,
        }

    return render(request, 'test_manager/test_case_group_list.html', context)


@login_required
def test_case_group_create(request):
    project_id = request.GET.get('project')
    parent_id = request.GET.get('parent')

    if not project_id:
        messages.error(request, '项目id不能为空')
        return redirect('project_list')

    project = get_object_or_404(Project, pk=project_id)

    if request.method == 'POST':
        form = TestCaseGroupForm(request.POST, project_id=project_id)
        if form.is_valid():
            group = form.save(commit=False)
            group.created_by = request.user
            group.save()
            messages.success(request, '测试分组已创建！')
            return redirect('test_case_group_list')
    else:
        initial = {'project': project}
        if parent_id:
            parent = get_object_or_404(TestCaseGroup, pk=parent_id)
            initial['parent'] = parent

        form = TestCaseGroupForm(initial=initial, project_id=project_id)

    return render(request, 'test_manager/test_case_group_form.html', {
        'form': form,
        'title': '新增测试用例分组',
        'project': project,
    })


@login_required
def test_case_group_edit(request, pk):
    group = get_object_or_404(TestCaseGroup, pk=pk)
    project = group.project

    if request.method == 'POST':
        form = TestCaseGroupForm(request.POST, instance=group, project_id=project.id)
        if form.is_valid():
            form.save()
            messages.success(request, '测试分组已更新！')
            return redirect('test_case_group_list')
    else:
        form = TestCaseGroupForm(instance=group, project_id=project.id)

    return render(request, 'test_manager/test_case_group_form.html', {
        'form': form,
        'title': '编辑测试用例分组',
        'project': project,
        'group': group,
    })


@login_required
@require_POST
def test_case_group_delete(request, pk):
    group = get_object_or_404(TestCaseGroup, pk=pk)

    # 检查是否有子分组或测试用例
    if TestCaseGroup.objects.filter(parent=group).exists() or TestCase.objects.filter(group=group).exists():
        messages.warning(request, '无法删除带有子组或测试用例的组。')
    else:
        group.delete()
        messages.success(request, '测试分组已删除！')

    return redirect('test_case_group_list')


# 测试套件分组视图
@login_required
def test_suite_group_list(request):
    project_id = request.GET.get('project')

    if project_id:
        project = get_object_or_404(Project, pk=project_id)
        # 获取顶级分组
        root_groups = TestSuiteGroup.objects.filter(project=project, parent=None).order_by('name')
        context = {
            'project': project,
            'root_groups': root_groups,
        }
    else:
        # 获取所有项目的顶级分组
        projects = Project.objects.all()
        project_groups = []
        for project in projects:
            root_groups = TestSuiteGroup.objects.filter(project=project, parent=None).order_by('name')
            if root_groups.exists():
                project_groups.append({
                    'project': project,
                    'root_groups': root_groups,
                })

        context = {
            'project_groups': project_groups,
            'projects': projects,
        }

    return render(request, 'test_manager/test_suite_group_list.html', context)


@login_required
def test_suite_group_create(request):
    project_id = request.GET.get('project')
    parent_id = request.GET.get('parent')

    if not project_id:
        messages.error(request, '项目id不能为空')
        return redirect('project_list')

    project = get_object_or_404(Project, pk=project_id)

    if request.method == 'POST':
        form = TestSuiteGroupForm(request.POST, project_id=project_id)
        if form.is_valid():
            group = form.save(commit=False)
            group.created_by = request.user
            group.save()
            messages.success(request, '测试套件分组已创建！')
            return redirect('test_suite_group_list')
    else:
        initial = {'project': project}
        if parent_id:
            parent = get_object_or_404(TestSuiteGroup, pk=parent_id)
            initial['parent'] = parent

        form = TestSuiteGroupForm(initial=initial, project_id=project_id)

    return render(request, 'test_manager/test_suite_group_form.html', {
        'form': form,
        'title': '创建测试套件分组',
        'project': project,
    })


@login_required
def test_suite_group_edit(request, pk):
    group = get_object_or_404(TestSuiteGroup, pk=pk)
    project = group.project

    if request.method == 'POST':
        form = TestSuiteGroupForm(request.POST, instance=group, project_id=project.id)
        if form.is_valid():
            form.save()
            messages.success(request, '测试套件分组已更新！')
            return redirect('test_suite_group_list')
    else:
        form = TestSuiteGroupForm(instance=group, project_id=project.id)

    return render(request, 'test_manager/test_suite_group_form.html', {
        'form': form,
        'title': '编辑测试套件分组',
        'project': project,
        'group': group,
    })


@login_required
@require_POST
def test_suite_group_delete(request, pk):
    group = get_object_or_404(TestSuiteGroup, pk=pk)

    # 检查是否有子分组或测试套件
    if TestSuiteGroup.objects.filter(parent=group).exists() or TestSuite.objects.filter(group=group).exists():
        messages.warning(request, '无法删除带有子组或测试套件的组。')
    else:
        group.delete()
        messages.success(request, '测试套件分组已删除！')

    return redirect('test_suite_group_list')


# 获取测试用例分组数据的API
@login_required
def get_test_case_groups_data(request, project_id):
    """获取项目的测试用例分组数据，用于前端展示"""
    project = get_object_or_404(Project, pk=project_id)

    # 获取所有分组
    groups = TestCaseGroup.objects.filter(project=project)

    # 构建分组树
    group_tree = []
    group_dict = {}

    # 先创建所有分组的字典
    for group in groups:
        group_data = {
            'id': group.id,
            'name': group.name,
            'parent_id': group.parent_id,
            'children': [],
            'test_cases': []
        }
        group_dict[group.id] = group_data

    # 构建分组树
    for group_id, group_data in group_dict.items():
        if group_data['parent_id'] is None:
            # 顶级分组
            group_tree.append(group_data)
        else:
            # 子分组
            parent_data = group_dict.get(group_data['parent_id'])
            if parent_data:
                parent_data['children'].append(group_data)

    # 获取每个分组下的测试用例
    for group in groups:
        test_cases = TestCase.objects.filter(project=project, group=group)
        group_data = group_dict.get(group.id)
        if group_data:
            for test_case in test_cases:
                group_data['test_cases'].append({
                    'id': test_case.id,
                    'name': test_case.name,
                    'method': test_case.request_method,
                    'url': test_case.request_url
                })

    # 获取未分组的测试用例
    ungrouped_test_cases = TestCase.objects.filter(project=project, group__isnull=True)
    ungrouped_data = {
        'id': 0,
        'name': 'Ungrouped',
        'parent_id': None,
        'children': [],
        'test_cases': []
    }

    for test_case in ungrouped_test_cases:
        ungrouped_data['test_cases'].append({
            'id': test_case.id,
            'name': test_case.name,
            'method': test_case.request_method,
            'url': test_case.request_url
        })

    # 如果有未分组的测试用例，添加到结果中
    if ungrouped_data['test_cases']:
        group_tree.append(ungrouped_data)

    return JsonResponse({
        'groups': group_tree
    })


REPORT_SORT_OPTIONS = [
    ('-created_at', '生成时间（新→旧）'),
    ('created_at', '生成时间（旧→新）'),
    ('name', '名称（A→Z）'),
    ('-pass_rate', '通过率（高→低）'),
    ('pass_rate', '通过率（低→高）'),
]


def _parse_date(value):
    try:
        return datetime.datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


@login_required
def test_report_list(request):
    """测试报告列表页面"""
    project_id = request.GET.get('project', '')
    report_type = request.GET.get('report_type', '')
    report_format = request.GET.get('report_format', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    search_query = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', '-created_at')

    reports = TestReport.objects.select_related(
        'project', 'test_run', 'test_suite_run', 'created_by'
    )

    if project_id.isdigit():
        reports = reports.filter(project_id=project_id)
    if report_type in dict(TestReport.REPORT_TYPE_CHOICES):
        reports = reports.filter(report_type=report_type)
    if report_format in dict(TestReport.REPORT_FORMAT_CHOICES):
        reports = reports.filter(report_format=report_format)

    parsed_from = _parse_date(date_from)
    if parsed_from:
        reports = reports.filter(created_at__date__gte=parsed_from)
    parsed_to = _parse_date(date_to)
    if parsed_to:
        reports = reports.filter(created_at__date__lte=parsed_to)

    if search_query:
        reports = reports.filter(
            Q(name__icontains=search_query) | Q(description__icontains=search_query)
        )

    reports = annotate_report_metrics(reports)
    summary = report_list_summary(reports)

    sort_map = {
        '-created_at': F('created_at').desc(),
        'created_at': F('created_at').asc(),
        'name': F('name').asc(),
        '-pass_rate': F('pass_rate').desc(nulls_last=True),
        'pass_rate': F('pass_rate').asc(nulls_last=True),
    }
    valid_sort = sort if sort in sort_map else '-created_at'
    reports = reports.order_by(sort_map[valid_sort], 'pk')

    page_obj = paginate_queryset(request, reports, per_page=10)
    for report in page_obj.object_list:
        report.pass_rate_percent = (
            round(report.pass_rate * 100, 1) if report.pass_rate is not None else None
        )
        duration = None
        if report.test_run_id and report.test_run:
            duration = report.test_run.duration
        elif report.test_suite_run_id and report.test_suite_run:
            duration = report.test_suite_run.duration
        report.duration_display = f'{duration:.2f} 秒' if duration is not None else '—'

    context = {
        'page_obj': page_obj,
        'projects': Project.objects.all(),
        'summary': summary,
        'selected_project': project_id,
        'report_type': report_type,
        'report_format': report_format,
        'date_from': date_from,
        'date_to': date_to,
        'search_query': search_query,
        'sort': valid_sort,
        'sort_options': REPORT_SORT_OPTIONS,
    }

    return render(request, 'test_manager/test_report_list.html', context)


@login_required
def test_report_detail(request, pk):
    """测试报告详情页面"""
    report = get_object_or_404(
        TestReport.objects.select_related(
            'project', 'test_run', 'test_run__environment',
            'test_suite_run', 'test_suite_run__environment', 'created_by',
        ),
        pk=pk,
    )
    results_qs = report_results_queryset(report)
    summary = report_summary(report, results_qs)

    result_status = request.GET.get('result_status', '')
    result_q = request.GET.get('result_q', '').strip()
    detail_results = results_qs
    if result_status in ('passed', 'failed', 'error', 'skipped'):
        detail_results = detail_results.filter(status=result_status)
    if result_q:
        detail_results = detail_results.filter(test_case__name__icontains=result_q)
    detail_results = detail_results.order_by('id')
    result_page = paginate_queryset(request, detail_results, per_page=20)

    active_tab = request.GET.get('tab', 'overview')
    if active_tab not in ('overview', 'results', 'raw'):
        active_tab = 'overview'

    report_content = None
    pdf_url = None
    if report.report_format == 'html':
        report_content = report.content
    elif report.report_format == 'json':
        try:
            report_content = json.dumps(
                json.loads(report.content), indent=2, ensure_ascii=False, default=str
            )
        except (TypeError, ValueError):
            report_content = report.content
    elif report.report_format == 'pdf':
        pdf_url = report.pdf_file.url if report.pdf_file else None
    else:
        report_content = report.content

    context = {
        'report': report,
        'summary': summary,
        'result_page': result_page,
        'result_status': result_status,
        'result_q': result_q,
        'status_options': [
            ('', '全部状态'),
            ('passed', '通过'),
            ('failed', '失败'),
            ('error', '错误'),
            ('skipped', '跳过'),
        ],
        'active_tab': active_tab,
        'report_content': report_content,
        'pdf_url': pdf_url,
        'content_length': len(report.content or ''),
    }

    return render(request, 'test_manager/test_report_detail.html', context)


@login_required
def test_report_delete(request, pk):
    """删除测试报告"""
    report = get_object_or_404(TestReport, pk=pk)

    if request.method == 'POST':
        project_id = report.project.id
        report.delete()
        messages.success(request, f'测试报告 "{report.name}" 已成功删除')
        return redirect('test_report_list')

    return render(request, 'test_manager/test_report_confirm_delete.html', {'report': report})


def _build_results_workbook(report, results_qs):
    """把报告关联的用例结果导出为 openpyxl 工作簿。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '用例明细'

    headers = ['序号', '用例名称', '请求方法', '请求URL', '状态', '状态码', '响应时间(ms)', '错误摘要']
    if report.report_type == 'test_suite_run':
        headers.insert(4, '所属运行')
    sheet.append(headers)

    header_fill = PatternFill(start_color='2F5496', end_color='2F5496', fill_type='solid')
    for cell in sheet[1]:
        cell.font = Font(color='FFFFFF', bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')

    status_labels = {'passed': '通过', 'failed': '失败', 'error': '错误', 'skipped': '跳过'}
    for index, result in enumerate(results_qs.order_by('id'), start=1):
        row = [
            index,
            result.test_case.name,
            result.test_case.request_method,
            result.test_case.request_url,
            status_labels.get(result.status, result.status),
            result.response_status_code,
            result.response_time,
            result.error_message or '',
        ]
        if report.report_type == 'test_suite_run':
            row.insert(4, result.test_run.name)
        sheet.append(row)

    widths = [8, 28, 10, 40, 10, 10, 14, 40]
    if report.report_type == 'test_suite_run':
        widths.insert(4, 22)
    for column_index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(column_index)].width = width
    sheet.freeze_panes = 'A2'
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = 's'
            cell.alignment = Alignment(vertical='top', wrap_text=True)

    return workbook


def _download_filename(report, extension):
    base = os.path.splitext(report.name)[0]
    base = base.replace('\r', ' ').replace('\n', ' ').strip() or 'report'
    return f'{base}.{extension}'


@login_required
def test_report_download(request, pk, fmt):
    """下载报告原文或导出用例明细。"""
    report = get_object_or_404(
        TestReport.objects.select_related('project', 'test_run', 'test_suite_run'),
        pk=pk,
    )
    fmt = (fmt or '').lower()

    if fmt in ('html', 'json'):
        if report.report_format != fmt or not report.content:
            raise Http404('报告内容不存在')
        content_type = (
            'text/html; charset=utf-8' if fmt == 'html'
            else 'application/json; charset=utf-8'
        )
        return FileResponse(
            io.BytesIO(report.content.encode('utf-8')),
            as_attachment=True,
            filename=_download_filename(report, fmt),
            content_type=content_type,
        )

    if fmt == 'pdf':
        if report.report_format != 'pdf' or not report.pdf_file:
            raise Http404('PDF 文件不存在')
        try:
            pdf_handle = report.pdf_file.open('rb')
        except FileNotFoundError:
            raise Http404('PDF 文件不存在') from None
        return FileResponse(
            pdf_handle,
            as_attachment=True,
            filename=_download_filename(report, 'pdf'),
            content_type='application/pdf',
        )

    if fmt == 'xlsx':
        if not (report.test_run_id or report.test_suite_run_id):
            raise Http404('报告未关联测试运行')
        workbook = _build_results_workbook(report, report_results_queryset(report))
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return FileResponse(
            buffer,
            as_attachment=True,
            filename=_download_filename(report, 'xlsx'),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    raise Http404('未知下载格式')


def _generate_pdf_from_html(html_content: str, title: str = "Test Report") -> bytes:
    """
    使用 Playwright 将 HTML 内容渲染为 PDF。
    返回 PDF 字节数据。
    - 使用 sync_playwright，chromium 内核
    - A4 纸，横向，留白 10mm
    - 渲染超时 30s，失败返回空 bytes
    """
    import logging
    logger = logging.getLogger(__name__)

    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        logger.error(f"Playwright 未安装: {e}")
        return b''

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
            ])
            page = browser.new_page()
            page.set_content(html_content, timeout=30_000)
            page.bring_to_front()

            pdf_bytes = page.pdf(
                format='A4',
                landscape=True,
                margin={
                    'top': '10mm',
                    'bottom': '10mm',
                    'left': '10mm',
                    'right': '10mm',
                },
                print_background=True,
                display_header_footer=True,
                header_template='<div></div>',
                footer_template=(
                    '<div style="font-size:9px;width:100%;text-align:center;color:#888;">'
                    '<span class="title"></span>'
                    '&nbsp;&nbsp;|&nbsp;&nbsp;'
                    '<span>第 <span class="pageNumber"></span> / <span class="totalPages"></span> 页</span>'
                    '</div>'
                ),
            )
            browser.close()
            return pdf_bytes
    except Exception as e:
        logger.error(f"PDF 生成失败: {e}")
        return b''


def _report_result_stats(results):
    """统计测试结果各状态数量及通过率。"""
    stats = {'passed': 0, 'failed': 0, 'error': 0, 'skipped': 0}
    for r in results:
        stats[r.status] = stats.get(r.status, 0) + 1
    total = len(results)
    stats['total'] = total
    stats['pass_rate'] = f"{stats['passed'] / total * 100:.1f}%" if total else '—'
    return stats


def _build_report_json(test_run, results, stats):
    """构建 JSON 格式报告内容字典。"""
    env = test_run.environment
    payload = {
        'id': str(test_run.id),
        'name': test_run.name,
        'project': {'id': str(test_run.project.id), 'name': test_run.project.name},
        'environment': {
            'id': str(env.id) if env else None,
            'name': env.name if env else None,
            'base_url': env.base_url if env else None,
        },
        'status': test_run.status,
        'start_time': test_run.start_time.isoformat() if test_run.start_time else None,
        'end_time': test_run.end_time.isoformat() if test_run.end_time else None,
        'duration': test_run.duration,
        'statistics': stats,
        'results': [],
    }
    if test_run.test_suite:
        payload['test_suite'] = {
            'id': str(test_run.test_suite.id),
            'name': test_run.test_suite.name,
        }
    for result in results:
        tc = result.test_case
        item = {
            'id': str(result.id),
            'status': result.status,
            'response_status_code': result.response_status_code,
            'response_time': result.response_time,
            'test_case': {
                'id': str(tc.id),
                'name': tc.name,
                'request_method': tc.request_method,
                'request_url': tc.request_url,
            },
        }
        if result.response_headers:
            item['response_headers'] = result.response_headers
        if result.response_body:
            item['response_body'] = result.response_body
        if result.request_headers:
            item['request_headers'] = result.request_headers
        if result.request_body:
            item['request_body'] = result.request_body
        if result.error_message:
            item['error_message'] = result.error_message
        if result.skip_reason:
            item['skip_reason'] = result.skip_reason
        payload['results'].append(item)
    return payload


def _code_block(label, raw_text, block_id):
    """渲染一个带标签、行号、浅色代码风格的折叠区块（防 XSS）。"""
    esc = _html.escape
    # 在 iframe 内用浅色主题（兼容 sandbox）
    highlighted = _highlight_json(raw_text)
    return f"""
<div class="code-section" id="cs-{block_id}">
  <div class="code-header">
    <span class="code-label">{esc(label)}</span>
    <button class="code-toggle" data-target="cb-{block_id}" onclick="_toggle(this)">
      <span class="toggle-icon">▶</span> 展开
    </button>
  </div>
  <div class="code-body" id="cb-{block_id}">
    <div class="code-wrapper">
      <pre class="code-pre"><code class="code-content">{highlighted}</code></pre>
    </div>
  </div>
</div>"""


def _highlight_json(text):
    """
    纯前端简单 JSON 语法高亮（在 srcdoc sandbox 内运行）。
    对 JSON 中的字符串、键名、数字、布尔值、null 做着色，返回含 HTML 标签的安全字符串。
    """
    esc = _html.escape
    if not text:
        return '<span class="c-nul">无数据</span>'
    # 匹配策略：先匹配字符串（会吞掉里面的所有内容），再匹配非字符串片段
    # 这里直接用 DOM 思路：标红字符串、标蓝键名、标绿数字/布尔/空
    parts = []
    i = 0
    while i < len(text):
        if text[i] in ' \t\n\r':
            parts.append(text[i])
            i += 1
        elif text[i] == '"':
            # 读取字符串
            j = i + 1
            while j < len(text):
                if text[j] == '\\':
                    j += 2
                elif text[j] == '"':
                    j += 1
                    break
                else:
                    j += 1
            s = text[i:j]
            # 判断是 key 还是 value（key 后面紧跟 :）
            k = j
            while k < len(text) and text[k] in ' \t\n\r':
                k += 1
            is_key = k < len(text) and text[k] == ':'
            cls = 'c-key' if is_key else 'c-str'
            parts.append(f'<span class="{cls}">{esc(s)}</span>')
            i = j
        elif text[i:i+4] == 'true':
            parts.append('<span class="c-kw">true</span>')
            i += 4
        elif text[i:i+5] == 'false':
            parts.append('<span class="c-kw">false</span>')
            i += 5
        elif text[i:i+4] == 'null':
            parts.append('<span class="c-nul">null</span>')
            i += 4
        elif text[i] in '[]{}:,':
            parts.append(f'<span class="c-punc">{esc(text[i])}</span>')
            i += 1
        else:
            # 数字
            j = i
            while j < len(text) and text[j] not in ' \t\n\r[]{}:,':
                j += 1
            parts.append(f'<span class="c-num">{esc(text[i:j])}</span>')
            i = j
    return ''.join(parts)


def _build_report_html(test_run, results, stats):
    """构建 HTML 格式报告内容（对动态数据 HTML 转义，防 XSS）。"""
    esc = _html.escape
    env = test_run.environment
    duration_str = f"{test_run.duration:.2f} 秒" if test_run.duration is not None else '—'

    meta_rows = (
        f"<tr><th>项目</th><td>{esc(test_run.project.name)}</td></tr>"
        f"<tr><th>环境</th><td>{esc(env.name) if env else '—'}</td></tr>"
        f"<tr><th>状态</th><td><span class='badge s-{esc(test_run.status)}'>{esc(test_run.status)}</span></td></tr>"
        f"<tr><th>开始时间</th><td>{test_run.start_time or '—'}</td></tr>"
        f"<tr><th>结束时间</th><td>{test_run.end_time or '—'}</td></tr>"
        f"<tr><th>持续时间</th><td>{duration_str}</td></tr>"
    )
    if test_run.test_suite:
        meta_rows += f"<tr><th>测试套件</th><td>{esc(test_run.test_suite.name)}</td></tr>"

    stat_cards = (
        f"<div class='scard total'><div class='snum'>{stats['total']}</div><div>总计</div></div>"
        f"<div class='scard passed'><div class='snum'>{stats['passed']}</div><div>通过</div></div>"
        f"<div class='scard failed'><div class='snum'>{stats['failed']}</div><div>失败</div></div>"
        f"<div class='scard error'><div class='snum'>{stats['error']}</div><div>错误</div></div>"
        f"<div class='scard skipped'><div class='snum'>{stats['skipped']}</div><div>跳过</div></div>"
        f"<div class='scard rate'><div class='snum'>{stats['pass_rate']}</div><div>通过率</div></div>"
    )

    result_items = []
    for idx, result in enumerate(results, 1):
        tc = result.test_case
        uid = f"{test_run.id}-{result.id}"
        req_hdrs_raw = json.dumps(result.request_headers, indent=2, ensure_ascii=False) if result.request_headers else ''
        req_body_raw = json.dumps(result.request_body, indent=2, ensure_ascii=False) if result.request_body else ''
        resp_hdrs_raw = json.dumps(result.response_headers, indent=2, ensure_ascii=False) if result.response_headers else ''
        resp_body_raw = json.dumps(result.response_body, indent=2, ensure_ascii=False) if result.response_body else ''
        resp_time_str = f"{result.response_time:.1f} ms" if result.response_time is not None else '—'
        status_cls = esc(result.status)

        error_sec = (
            f"<div class='code-section error-sec'>"
            f"<div class='code-header err-header'><span class='code-label'>错误信息</span></div>"
            f"<div class='code-body'><div class='code-wrapper'>"
            f"<pre class='code-pre err-pre'><code class='code-content c-err'>{esc(result.error_message)}</code></pre>"
            f"</div></div></div>"
            if result.error_message else ''
        )
        skip_sec = (
            f"<div class='code-section skip-sec'>"
            f"<div class='code-header skip-header'><span class='code-label'>跳过原因</span></div>"
            f"<div class='code-body'><div class='code-wrapper'>"
            f"<pre class='code-pre skip-pre'><code class='code-content c-skip'>{esc(result.skip_reason)}</code></pre>"
            f"</div></div></div>"
            if result.skip_reason else ''
        )

        result_items.append(f"""
<div class="tresult sborder-{status_cls}">
  <div class="rheader">
    <span class="rindex">#{idx}</span>
    <strong class="rname">{esc(tc.name)}</strong>
    <span class="badge s-{status_cls}">{esc(result.status)}</span>
    <span class="rmethod">{esc(tc.request_method)} {esc(tc.request_url)}</span>
  </div>
  <div class="rmeta">响应码 <strong>{result.response_status_code or '—'}</strong>&nbsp;&nbsp;耗时 <strong>{resp_time_str}</strong></div>
  {_code_block('请求头', req_hdrs_raw, f'{uid}-rh')}
  {_code_block('请求体', req_body_raw, f'{uid}-rb')}
  {_code_block('响应头', resp_hdrs_raw, f'{uid}-rsh')}
  {_code_block('响应体', resp_body_raw, f'{uid}-rsb')}
  {error_sec}{skip_sec}
</div>""")

    return f"""<div class="treport">
<h1 class="rtitle">{esc(test_run.name)} — 测试运行报告</h1>
<div class="rmeta2"><table class="meta-tbl"><tbody>{meta_rows}</tbody></table></div>
<div class="stat-row">{stat_cards}</div>
<h2 class="rsh2">测试结果</h2>
{''.join(result_items)}
<style>
  .treport{{font-family:'Segoe UI',Arial,sans-serif;max-width:1200px;margin:0 auto;padding:24px;color:#e8e8e8}}
  .rtitle{{font-size:1.35rem;font-weight:700;margin:0 0 16px;color:#fff}}
  .rmeta2{{background:#1e1e1e;border:1px solid #333;border-radius:8px;padding:14px 16px;margin-bottom:16px}}
  .meta-tbl{{width:100%;border-collapse:collapse}}
  .meta-tbl th{{text-align:left;padding:3px 14px 3px 0;color:#888;font-weight:500;white-space:nowrap;font-size:.82rem;width:80px}}
  .meta-tbl td{{padding:3px 0;font-size:.85rem}}
  .stat-row{{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:24px}}
  .scard{{flex:1;min-width:70px;text-align:center;padding:12px 6px;border-radius:8px;font-size:.8rem;color:#1e1e1e;font-weight:600}}
  .scard.total{{background:#1e4d7b}}.scard.passed{{background:#1d6a42}}.scard.failed{{background:#8b2635}}
  .scard.error{{background:#7a5e00}}.scard.skipped{{background:#3c3c3c;color:#aaa}}.scard.rate{{background:#134b60}}
  .snum{{font-size:1.7rem;font-weight:800;line-height:1.1}}
  .rsh2{{font-size:1.05rem;font-weight:600;margin:0 0 14px;color:#ccc;border-bottom:1px solid #333;padding-bottom:8px}}
  .tresult{{background:#1a1a1a;border:1px solid #2a2a2a;border-radius:10px;padding:16px;margin-bottom:14px;border-left:4px solid #555}}
  .sborder-passed{{border-left-color:#2ea043}}.sborder-failed{{border-left-color:#f85149}}.sborder-error{{border-left-color:#d29922}}
  .sborder-skipped{{border-left-color:#6e7681}}
  .rheader{{display:flex;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap}}
  .rindex{{color:#555;font-size:.75rem}}
  .rname{{font-size:.95rem;color:#e6edf3}}
  .rmethod{{margin-left:auto;font-size:.78rem;font-family:'Cascadia Code','Fira Code',monospace;color:#79c0ff;word-break:break-all;max-width:60%}}
  .rmeta{{font-size:.8rem;color:#8b949e;margin-bottom:12px}}
  .code-section{{margin-top:8px;border-radius:6px;overflow:hidden;border:1px solid #333}}
  .code-header{{display:flex;align-items:center;justify-content:space-between;padding:6px 12px;background:#252526;border-bottom:1px solid #333}}
  .code-label{{font-size:.76rem;font-weight:600;color:#ccc}}
  .code-toggle{{background:none;border:none;color:#8b949e;cursor:pointer;font-size:.76rem;padding:2px 6px;border-radius:4px}}
  .code-toggle:hover{{background:#333;color:#ccc}}
  .toggle-icon{{font-size:.65rem;margin-right:3px;transition:transform .15s;display:inline-block}}
  .code-toggle.open .toggle-icon{{transform:rotate(90deg)}}
  .code-body{{display:none;background:#0d1117}}
  .code-body.open{{display:block}}
  .code-wrapper{{overflow-x:auto}}
  .code-pre{{margin:0;padding:12px 14px;font-size:.8rem;line-height:1.6;font-family:'Cascadia Code','Fira Code','Consolas',monospace;white-space:pre}}
  .code-content{{color:#c9d1d9}}
  .c-key{{color:#79c0ff}}.c-str{{color:#a5d6ff}}.c-kw{{color:#ff7b72}}.c-nul{{color:#6e7681;font-style:italic}}
  .c-num{{color:#d2a8ff}}.c-punc{{color:#8b949e}}
  .err-sec{{border-color:#5c1e1e}}.err-header{{background:#2d1515;border-color:#5c1e1e}}.err-pre{{color:#ffa198;background:#160a0a}}
  .skip-sec{{border-color:#2d2d2d}}.skip-header{{background:#1e1e1e;border-color:#2d2d2d}}.skip-pre{{color:#aaa;background:#141414}}
  .badge{{padding:2px 9px;border-radius:12px;font-size:.75rem;font-weight:600}}
  .s-passed{{background:#1d6a42;color:#56d364}}.s-failed{{background:#8b2635;color:#ffa198}}
  .s-error{{background:#7a5e00;color:#e3b341}}.s-skipped{{background:#2d333b;color:#adbac7}}
</style>
<script>
  function _toggle(btn){{
    var body=document.getElementById(btn.getAttribute('data-target'));
    var isOpen=body.classList.toggle('open');
    btn.classList.toggle('open',isOpen);
    btn.innerHTML='<span class="toggle-icon">▶</span> '+(isOpen?'收起':'展开');
  }}
</script>
</div>"""


@login_required
def generate_test_run_report(request, pk):
    """从测试运行生成测试报告"""
    test_run = get_object_or_404(
        TestRun.objects.select_related('project', 'environment', 'test_suite'),
        pk=pk,
    )

    if request.method == 'POST':
        form = GenerateReportForm(request.POST)
        if form.is_valid():
            fmt = form.cleaned_data['report_format']

            # 一次性拉取所有结果，消除 N+1
            results = list(
                test_run.test_results.select_related('test_case').all()
            )
            stats = _report_result_stats(results)

            if fmt == 'json':
                report_content = json.dumps(
                    _build_report_json(test_run, results, stats),
                    indent=2, ensure_ascii=False, default=str,
                )
                report_content_str = report_content
            elif fmt == 'pdf':
                # PDF 格式：HTML 内容存入 content，PDF 文件存入 pdf_file
                report_content_str = _build_report_html(test_run, results, stats)
                report_content = None  # PDF 格式 content 字段可留空或存 HTML 供预览
            else:
                report_content = _build_report_html(test_run, results, stats)
                report_content_str = report_content

            report = TestReport(
                name=form.cleaned_data['name'],
                description=form.cleaned_data['description'],
                project=test_run.project,
                report_type='test_run',
                report_format=fmt,
                test_run=test_run,
                created_by=request.user,
                content=report_content_str or '',
            )

            if fmt == 'pdf':
                pdf_bytes = _generate_pdf_from_html(report_content_str, title=form.cleaned_data['name'])
                if pdf_bytes:
                    import io
                    from django.core.files.base import ContentFile
                    safe_name = "".join(
                        c if c.isalnum() or c in ('_', '-') else '_'
                        for c in form.cleaned_data['name']
                    )[:50]
                    report.pdf_file.save(
                        f"{safe_name}.pdf",
                        ContentFile(pdf_bytes),
                        save=False,
                    )
                else:
                    # PDF 生成失败时回退为 HTML，避免详情页无内容可展示
                    report.report_format = 'html'
                    messages.warning(request, 'PDF 生成失败，报告已保存为 HTML 格式。')

            report.save()
            messages.success(request, f'测试报告 "{report.name}" 已成功生成')
            return redirect('test_report_detail', pk=report.pk)
    else:
        default_name = f"{test_run.name} - 测试报告 - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}"
        form = GenerateReportForm(initial={'name': default_name, 'report_format': 'html'})

    return render(request, 'test_manager/generate_test_report.html', {
        'form': form,
        'test_run': test_run,
    })


@login_required
def generate_test_suite_run_report(request, pk):
    """从测试套件运行生成测试报告"""
    test_suite_run = get_object_or_404(TestSuiteRun, pk=pk)
    test_suite = test_suite_run.test_suite
    test_suite_name = test_suite.name if test_suite else '未关联测试套件'

    if request.method == 'POST':
        form = GenerateReportForm(request.POST)
        if form.is_valid():
            # 创建测试报告
            report = TestReport(
                name=form.cleaned_data['name'],
                description=form.cleaned_data['description'],
                project=test_suite_run.project,
                report_type='test_suite_run',
                report_format=form.cleaned_data['report_format'],
                test_suite_run=test_suite_run,
                created_by=request.user,
            )

            # 计算持续时间（如果可能）
            duration = None
            if test_suite_run.start_time and test_suite_run.end_time:
                duration = (test_suite_run.end_time - test_suite_run.start_time).total_seconds()

            # 生成报告内容
            if form.cleaned_data['report_format'] == 'json':
                # 生成JSON格式的报告
                content = {
                    'id': str(test_suite_run.id),
                    'test_suite': {
                        'id': str(test_suite_run.test_suite_id),
                        'name': test_suite_name,
                    },
                    'environment': {
                        'id': str(test_suite_run.environment.id),
                        'name': test_suite_run.environment.name,
                        'base_url': test_suite_run.environment.base_url,
                    },
                    'status': test_suite_run.status,
                    'start_time': test_suite_run.start_time.isoformat() if test_suite_run.start_time else None,
                    'end_time': test_suite_run.end_time.isoformat() if test_suite_run.end_time else None,
                    'duration': duration,
                    'test_runs': []
                }

                # 添加测试运行
                for test_run in test_suite_run.test_runs.all():
                    # 计算测试运行的持续时间（如果可能）
                    run_duration = None
                    if test_run.start_time and test_run.end_time:
                        run_duration = (test_run.end_time - test_run.start_time).total_seconds()

                    run_data = {
                        'id': str(test_run.id),
                        'name': test_run.name,
                        'status': test_run.status,
                        'start_time': test_run.start_time.isoformat() if test_run.start_time else None,
                        'end_time': test_run.end_time.isoformat() if test_run.end_time else None,
                        'duration': run_duration,
                        'results': []
                    }

                    # 添加测试结果
                    for result in test_run.test_results.all():
                        result_data = {
                            'id': str(result.id),
                            'status': result.status,
                            'response_status_code': result.response_status_code,
                            'response_time': result.response_time,
                            'test_case': {
                                'id': str(result.test_case.id),
                                'name': result.test_case.name,
                                'request_method': result.test_case.request_method,
                                'request_url': result.test_case.request_url,
                            }
                        }

                        if hasattr(result, 'error_message') and result.error_message:
                            result_data['error_message'] = result.error_message

                        run_data['results'].append(result_data)

                    content['test_runs'].append(run_data)

                # 计算统计信息
                total_runs = len(content['test_runs'])
                passed_runs = sum(1 for run in content['test_runs'] if run['status'] == 'completed')
                failed_runs = sum(1 for run in content['test_runs'] if run['status'] == 'failed')
                error_runs = sum(1 for run in content['test_runs'] if
                                 run['status'] not in ['completed', 'failed', 'pending', 'running'])

                content['summary'] = {
                    'total': total_runs,
                    'passed': passed_runs,
                    'failed': failed_runs,
                    'error': error_runs,
                    'success_rate': f"{(passed_runs / total_runs * 100) if total_runs > 0 else 0:.2f}%"
                }

                report.content = json.dumps(content, indent=2)
            else:
                # 生成HTML格式的报告
                # 计算统计信息
                total_runs = test_suite_run.test_runs.count()
                passed_runs = test_suite_run.test_runs.filter(status='completed').count()
                failed_runs = test_suite_run.test_runs.filter(status='failed').count()
                error_runs = test_suite_run.test_runs.exclude(
                    status__in=['completed', 'failed', 'pending', 'running']).count()
                success_rate = (passed_runs / total_runs * 100) if total_runs > 0 else 0

                html_content = f"""
                <div class="test-report">
                    <h1>{_html.escape(test_suite_name)} - 测试套件运行报告</h1>
                    <div class="report-meta">
                        <p><strong>测试套件:</strong> {_html.escape(test_suite_name)}</p>
                        <p><strong>环境:</strong> {_html.escape(test_suite_run.environment.name)}</p>
                        <p><strong>状态:</strong> <span class="status-{test_suite_run.status.lower()}">{test_suite_run.status}</span></p>
                        <p><strong>开始时间:</strong> {test_suite_run.start_time}</p>
                        <p><strong>结束时间:</strong> {test_suite_run.end_time}</p>
                """

                # 只有在有开始和结束时间时才显示持续时间
                if duration is not None:
                    html_content += f"""
                        <p><strong>持续时间:</strong> {duration} 秒</p>
                    """

                html_content += f"""
                    </div>

                    <div class="summary">
                        <h2>测试摘要</h2>
                        <div class="summary-stats">
                            <div class="stat">
                                <div class="stat-value">{total_runs}</div>
                                <div class="stat-label">总计</div>
                            </div>
                            <div class="stat stat-success">
                                <div class="stat-value">{passed_runs}</div>
                                <div class="stat-label">通过</div>
                            </div>
                            <div class="stat stat-failure">
                                <div class="stat-value">{failed_runs}</div>
                                <div class="stat-label">失败</div>
                            </div>
                            <div class="stat stat-error">
                                <div class="stat-value">{error_runs}</div>
                                <div class="stat-label">错误</div>
                            </div>
                            <div class="stat">
                                <div class="stat-value">{success_rate:.2f}%</div>
                                <div class="stat-label">成功率</div>
                            </div>
                        </div>
                    </div>

                    <h2>测试用例结果</h2>
                    <table class="test-cases-table">
                        <thead>
                            <tr>
                                <th>测试用例</th>
                                <th>方法</th>
                                <th>URL</th>
                                <th>状态</th>
                                <th>持续时间</th>
                            </tr>
                        </thead>
                        <tbody>
                """

                for test_run in test_suite_run.test_runs.all():
                    # 计算测试运行的持续时间（如果可能）
                    run_duration = None
                    if test_run.start_time and test_run.end_time:
                        run_duration = (test_run.end_time - test_run.start_time).total_seconds()

                    # 获取第一个测试结果（如果有）
                    first_result = test_run.test_results.first()

                    if first_result:
                        html_content += f"""
                        <tr class="test-case-row status-{test_run.status.lower()}">
                            <td>{_html.escape(first_result.test_case.name)}</td>
                            <td>{_html.escape(first_result.test_case.request_method)}</td>
                            <td>{_html.escape(first_result.test_case.request_url)}</td>
                            <td><span class="status-badge status-{test_run.status.lower()}">{test_run.status}</span></td>
                            <td>{run_duration} 秒</td>
                        </tr>
                        <tr class="test-case-details">
                            <td colspan="5">
                                <div class="details-content">
                        """

                        for result in test_run.test_results.all():
                            html_content += f"""
                                    <div class="result-item">
                                        <h4>响应详情</h4>
                                        <p><strong>状态码:</strong> {result.response_status_code}</p>
                            """

                            # 只有在有响应时间时才显示
                            if result.response_time is not None:
                                html_content += f"""
                                        <p><strong>响应时间:</strong> {result.response_time} 毫秒</p>
                                """

                            html_content += f"""
                                        <div class="collapsible">
                                            <h5>请求头</h5>
                                            <pre>{_html.escape(json.dumps(result.request_headers, indent=2, default=str)) if hasattr(result, 'request_headers') and result.request_headers else '无数据'}</pre>
                                        </div>

                                        <div class="collapsible">
                                            <h5>请求体</h5>
                                            <pre>{_html.escape(str(result.request_body)) if hasattr(result, 'request_body') and result.request_body else '无数据'}</pre>
                                        </div>

                                        <div class="collapsible">
                                            <h5>响应头</h5>
                                            <pre>{_html.escape(json.dumps(result.response_headers, indent=2, default=str)) if hasattr(result, 'response_headers') and result.response_headers else '无数据'}</pre>
                                        </div>

                                        <div class="collapsible">
                                            <h5>响应体</h5>
                                            <pre>{_html.escape(str(result.response_body)) if hasattr(result, 'response_body') and result.response_body else '无数据'}</pre>
                                        </div>

                                        {f'<div class="error-message"><h5>错误信息</h5><pre>{_html.escape(result.error_message)}</pre></div>' if hasattr(result, 'error_message') and result.error_message else ''}
                                    </div>
                            """

                        html_content += """
                                </div>
                            </td>
                        </tr>
                        """

                html_content += """
                        </tbody>
                    </table>
                </div>
                <style>
                    .test-report {
                        font-family: Arial, sans-serif;
                        max-width: 1200px;
                        margin: 0 auto;
                        padding: 20px;
                    }
                    .report-meta {
                        background-color: #f5f5f5;
                        padding: 15px;
                        border-radius: 5px;
                        margin-bottom: 20px;
                    }
                    .summary {
                        margin-bottom: 30px;
                    }
                    .summary-stats {
                        display: flex;
                        justify-content: space-between;
                        flex-wrap: wrap;
                        gap: 15px;
                        margin-top: 15px;
                    }
                    .stat {
                        background-color: #f5f5f5;
                        border-radius: 5px;
                        padding: 15px;
                        text-align: center;
                        flex: 1;
                        min-width: 100px;
                    }
                    .stat-value {
                        font-size: 24px;
                        font-weight: bold;
                        margin-bottom: 5px;
                    }
                    .stat-label {
                        font-size: 14px;
                        color: #666;
                    }
                    .stat-success {
                        background-color: #e6f7e6;
                    }
                    .stat-success .stat-value {
                        color: #2e7d32;
                    }
                    .stat-failure {
                        background-color: #fde9e8;
                    }
                    .stat-failure .stat-value {
                        color: #c62828;
                    }
                    .stat-error {
                        background-color: #fff3e0;
                    }
                    .stat-error .stat-value {
                        color: #e65100;
                    }
                    .test-cases-table {
                        width: 100%;
                        border-collapse: collapse;
                        margin-top: 20px;
                    }
                    .test-cases-table th, .test-cases-table td {
                        padding: 10px;
                        text-align: left;
                        border-bottom: 1px solid #ddd;
                    }
                    .test-cases-table th {
                        background-color: #f5f5f5;
                        font-weight: bold;
                    }
                    .test-case-row {
                        cursor: pointer;
                    }
                    .test-case-row:hover {
                        background-color: #f9f9f9;
                    }
                    .test-case-row.status-completed {
                        background-color: #f0fff0;
                    }
                    .test-case-row.status-failed {
                        background-color: #fff0f0;
                    }
                    .test-case-row.status-error {
                        background-color: #fffaf0;
                    }
                    .status-badge {
                        display: inline-block;
                        padding: 3px 8px;
                        border-radius: 3px;
                        font-size: 12px;
                        font-weight: bold;
                    }
                    .status-badge.status-completed {
                        background-color: #e6f7e6;
                        color: #2e7d32;
                    }
                    .status-badge.status-failed {
                        background-color: #fde9e8;
                        color: #c62828;
                    }
                    .status-badge.status-error {
                        background-color: #fff3e0;
                        color: #e65100;
                    }
                    .test-case-details {
                        display: none;
                    }
                    .details-content {
                        padding: 15px;
                        background-color: #f9f9f9;
                    }
                    .result-item {
                        margin-bottom: 15px;
                        padding-bottom: 15px;
                        border-bottom: 1px solid #eee;
                    }
                    .result-item:last-child {
                        margin-bottom: 0;
                        padding-bottom: 0;
                        border-bottom: none;
                    }
                    .collapsible {
                        margin-top: 10px;
                    }
                    .collapsible h5 {
                        cursor: pointer;
                        background-color: #eee;
                        padding: 8px;
                        border-radius: 3px;
                        margin: 0;
                    }
                    .collapsible pre {
                        background-color: #f5f5f5;
                        padding: 10px;
                        border-radius: 3px;
                        overflow-x: auto;
                        white-space: pre-wrap;
                        margin-top: 5px;
                    }
                    .status-pass, .status-success, .status-completed, .status-passed {
                        color: green;
                        font-weight: bold;
                    }
                    .status-fail, .status-failure, .status-error, .status-failed {
                        color: red;
                        font-weight: bold;
                    }
                    .error-message {
                        background-color: #ffeeee;
                        padding: 10px;
                        border-radius: 3px;
                        margin-top: 10px;
                    }
                    .error-message h5 {
                        color: red;
                        margin-top: 0;
                    }
                </style>
                <script>
                    document.addEventListener('DOMContentLoaded', function() {
                        // 折叠/展开详情
                        const testCaseRows = document.querySelectorAll('.test-case-row');
                        testCaseRows.forEach(function(row) {
                            row.addEventListener('click', function() {
                                const detailsRow = this.nextElementSibling;
                                detailsRow.style.display = 
                                    detailsRow.style.display === 'table-row' ? 'none' : 'table-row';
                            });
                        });

                        // 折叠/展开可折叠内容
                        const collapsibles = document.querySelectorAll('.collapsible h5');
                        collapsibles.forEach(function(collapsible) {
                            collapsible.addEventListener('click', function(e) {
                                e.stopPropagation();
                                this.nextElementSibling.style.display = 
                                    this.nextElementSibling.style.display === 'none' ? 'block' : 'none';
                            });
                            // 初始隐藏
                            collapsible.nextElementSibling.style.display = 'none';
                        });
                    });
                </script>
                """

                report.content = html_content

            report.save()
            messages.success(request, f'测试报告 "{report.name}" 已成功生成')
            return redirect('test_report_detail', pk=report.pk)
    else:
        # 默认报告名称
        default_name = f"{test_suite_name} - 测试报告 - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}"
        form = GenerateReportForm(initial={'name': default_name, 'report_format': 'html'})

    return render(request, 'test_manager/generate_test_report.html', {
        'form': form,
        'test_suite_run': test_suite_run,
    })
