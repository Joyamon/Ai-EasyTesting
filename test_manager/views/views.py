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
