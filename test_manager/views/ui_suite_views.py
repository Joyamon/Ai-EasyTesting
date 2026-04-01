"""
UI 测试套件视图
"""
import json
import logging

from asgiref.sync import async_to_sync
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import models as db_models
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from test_manager.model.models import Project, TestCase
from test_manager.model.ui_models import (
    UITestResult,
    UITestSuite,
    UITestSuiteCase,
)

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# 套件 CRUD
# ──────────────────────────────────────────────

@login_required
def ui_suite_list(request):
    """UI 测试套件列表"""
    project_id = request.GET.get('project')
    search_query = request.GET.get('search', '')

    queryset = UITestSuite.objects.select_related('project', 'created_by').order_by('-created_at')

    if project_id:
        queryset = queryset.filter(project_id=project_id)

    if search_query:
        queryset = queryset.filter(name__icontains=search_query)

    paginator = Paginator(queryset, 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    projects = Project.objects.all().order_by('name')
    current_project = None
    if project_id:
        current_project = get_object_or_404(Project, pk=project_id)

    return render(request, 'test_manager/ui_test/ui_suite_list.html', {
        'page_obj': page_obj,
        'suites': page_obj,
        'projects': projects,
        'current_project': current_project,
        'search_query': search_query,
    })


@login_required
def ui_suite_create(request):
    """创建 UI 测试套件"""
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        project_id = request.POST.get('project_id')
        description = request.POST.get('description', '').strip()

        if not name or not project_id:
            messages.error(request, '套件名称和所属项目为必填项')
            projects = Project.objects.all().order_by('name')
            return render(request, 'test_manager/ui_test/ui_suite_form.html', {
                'projects': projects,
                'form_data': request.POST,
                'current_project': None,
            })

        project = get_object_or_404(Project, pk=project_id)
        suite = UITestSuite.objects.create(
            name=name,
            project=project,
            description=description,
            created_by=request.user,
        )
        messages.success(request, f'UI 测试套件「{suite.name}」创建成功')
        return redirect('ui_suite_detail', pk=suite.pk)

    project_id = request.GET.get('project')
    projects = Project.objects.all().order_by('name')
    current_project = None
    if project_id:
        current_project = get_object_or_404(Project, pk=project_id)

    return render(request, 'test_manager/ui_test/ui_suite_form.html', {
        'projects': projects,
        'current_project': current_project,
        'form_data': {},
    })


@login_required
def ui_suite_detail(request, pk):
    """UI 测试套件详情"""
    suite = get_object_or_404(UITestSuite.objects.select_related('project', 'created_by'), pk=pk)
    suite_cases = (
        UITestSuiteCase.objects
        .filter(ui_test_suite=suite)
        .select_related('test_case')
        .order_by('order')
    )

    # 套件内已有用例的 id（用于排除已添加）
    existing_case_ids = suite_cases.values_list('test_case_id', flat=True)
    # 同项目下可添加的 UI 用例
    available_cases = (
        TestCase.objects
        .filter(project=suite.project, test_type='ui')
        .exclude(pk__in=existing_case_ids)
        .order_by('name')
    )

    return render(request, 'test_manager/ui_test/ui_suite_detail.html', {
        'suite': suite,
        'suite_cases': suite_cases,
        'available_cases': available_cases,
    })


@login_required
def ui_suite_edit(request, pk):
    """编辑 UI 测试套件基本信息"""
    suite = get_object_or_404(UITestSuite, pk=pk)

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        project_id = request.POST.get('project_id')

        if not name or not project_id:
            messages.error(request, '套件名称和所属项目为必填项')
        else:
            suite.name = name
            suite.description = description
            suite.project = get_object_or_404(Project, pk=project_id)
            suite.save()
            messages.success(request, f'套件「{suite.name}」已更新')
            return redirect('ui_suite_detail', pk=suite.pk)

    projects = Project.objects.all().order_by('name')
    return render(request, 'test_manager/ui_test/ui_suite_form.html', {
        'suite': suite,
        'projects': projects,
        'current_project': suite.project,
    })


@login_required
def ui_suite_delete(request, pk):
    """删除 UI 测试套件"""
    suite = get_object_or_404(UITestSuite, pk=pk)
    if request.method == 'POST':
        suite_name = suite.name
        suite.delete()
        messages.success(request, f'UI 测试套件「{suite_name}」已删除')
        return redirect('ui_suite_list')

    return render(request, 'test_manager/ui_test/ui_suite_confirm_delete.html', {'suite': suite})


# ──────────────────────────────────────────────
# 套件内用例管理（AJAX）
# ──────────────────────────────────────────────

@login_required
@require_http_methods(['POST'])
def ui_suite_add_case(request, pk):
    """向套件中添加 UI 测试用例"""
    suite = get_object_or_404(UITestSuite, pk=pk)
    try:
        data = json.loads(request.body)
        case_id = data.get('case_id')
        test_case = get_object_or_404(TestCase, pk=case_id, test_type='ui', project=suite.project)

        # 计算最大顺序号
        max_order = (
            UITestSuiteCase.objects.filter(ui_test_suite=suite)
            .aggregate(m=db_models.Max('order'))['m'] or 0
        )
        suite_case, created = UITestSuiteCase.objects.get_or_create(
            ui_test_suite=suite,
            test_case=test_case,
            defaults={'order': max_order + 1},
        )
        if not created:
            return JsonResponse({'success': False, 'error': '该用例已在套件中'}, status=400)

        return JsonResponse({
            'success': True,
            'suite_case_id': suite_case.pk,
            'order': suite_case.order,
            'case_name': test_case.name,
        })
    except Exception as e:
        logger.exception("ui_suite_add_case error")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@require_http_methods(['POST'])
def ui_suite_remove_case(request, pk, suite_case_id):
    """从套件中移除 UI 测试用例"""
    suite = get_object_or_404(UITestSuite, pk=pk)
    suite_case = get_object_or_404(UITestSuiteCase, pk=suite_case_id, ui_test_suite=suite)
    suite_case.delete()
    return JsonResponse({'success': True})


@login_required
@require_http_methods(['POST'])
def ui_suite_reorder_cases(request, pk):
    """重新排序套件内的用例"""
    suite = get_object_or_404(UITestSuite, pk=pk)
    try:
        data = json.loads(request.body)
        case_orders = data.get('orders', [])  # [{suite_case_id, order}, ...]

        for item in case_orders:
            UITestSuiteCase.objects.filter(
                pk=item['suite_case_id'], ui_test_suite=suite
            ).update(order=item['order'])

        return JsonResponse({'success': True})
    except Exception as e:
        logger.exception("ui_suite_reorder_cases error")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


# ──────────────────────────────────────────────
# 套件执行
# ──────────────────────────────────────────────

@ensure_csrf_cookie
@login_required
@require_http_methods(['GET', 'POST'])
def ui_suite_run(request, pk):
    """执行 UI 测试套件（顺序执行所有用例）"""
    from test_manager.automation.executors.ui_executors import UITestExecutor

    suite = get_object_or_404(UITestSuite.objects.select_related('project'), pk=pk)

    if request.method == 'POST':
        try:
            data = json.loads(request.body) if request.body else {}
            headless = data.get('headless', True)
            slow_mo = data.get('slow_mo', 0)

            suite_cases = (
                UITestSuiteCase.objects
                .filter(ui_test_suite=suite)
                .select_related('test_case')
                .order_by('order')
            )

            if not suite_cases.exists():
                return JsonResponse({'success': False, 'error': '套件中没有任何用例'}, status=400)

            suite_start_time = timezone.now()
            total = suite_cases.count()
            passed = failed = error_count = 0
            results = []

            for idx, suite_case in enumerate(suite_cases, 1):
                test_case = suite_case.test_case
                logger.info(f"[UI套件] 执行用例 {idx}/{total}: {test_case.name}")

                try:
                    executor = UITestExecutor(
                        test_case=test_case,
                        environment=None,
                        headless=headless,
                        slow_mo=slow_mo,
                    )
                    result = async_to_sync(executor.execute)()

                    status = result.get('status', 'error')
                    page_metrics = result.get('page_metrics', {})

                    # 更新用例运行次数
                    test_case.run_count += 1
                    test_case.save(update_fields=['run_count'])

                    if status == 'passed':
                        passed += 1
                    elif status == 'failed':
                        failed += 1
                    else:
                        error_count += 1

                    # 创建 UI 测试结果，直接关联 ui_test_suite
                    ui_result = UITestResult.objects.create(
                        ui_test_suite=suite,
                        test_case=test_case,
                        environment=None,
                        status=status,
                        duration=result.get('duration', 0),
                        steps_executed=result.get('steps_executed', 0),
                        steps_passed=result.get('steps_passed', 0),
                        steps_failed=result.get('steps_failed', 0),
                        error_message=result.get('error_message', ''),
                        screenshots=result.get('screenshots', []),
                        step_details=result.get('step_details', []),
                        execution_source='web_suite',  # Web界面-套件
                        suite_start_time=suite_start_time,
                        suite_end_time=timezone.now(),
                        suite_total_cases=total,
                        suite_passed_cases=passed,
                        suite_failed_cases=failed,
                        created_by=request.user,
                    )

                    # 更新性能数据
                    if page_metrics:
                        ui_result.page_load_time = page_metrics.get('page_load_time')
                        ui_result.first_contentful_paint = page_metrics.get('first_contentful_paint')
                        ui_result.largest_contentful_paint = page_metrics.get('largest_contentful_paint')
                        ui_result.save()

                    results.append({
                        'case_id': test_case.pk,
                        'case_name': test_case.name,
                        'status': status,
                        'duration': round(result.get('duration', 0), 2),
                        'ui_result_id': ui_result.pk,
                    })

                except Exception as e:
                    logger.exception(f"用例 {test_case.name} 执行异常")
                    error_count += 1

                    # 异常用例也创建记录
                    UITestResult.objects.create(
                        ui_test_suite=suite,
                        test_case=test_case,
                        environment=None,
                        status='error',
                        error_message=str(e),
                        suite_start_time=suite_start_time,
                        suite_end_time=timezone.now(),
                        suite_total_cases=total,
                        suite_passed_cases=passed,
                        suite_failed_cases=failed,
                        created_by=request.user,
                    )

                    results.append({
                        'case_id': test_case.pk,
                        'case_name': test_case.name,
                        'status': 'error',
                        'error': str(e),
                    })

            # 套件执行完成后，统一更新所有结果的汇总数据
            suite_end_time = timezone.now()
            suite_status = 'passed' if (failed == 0 and error_count == 0) else 'failed'
            UITestResult.objects.filter(
                ui_test_suite=suite,
                suite_start_time=suite_start_time,
            ).update(
                suite_end_time=suite_end_time,
                suite_total_cases=total,
                suite_passed_cases=passed,
                suite_failed_cases=failed + error_count,
            )

            return JsonResponse({
                'success': True,
                'ui_test_suite_id': suite.pk,
                'summary': {
                    'total': total,
                    'passed': passed,
                    'failed': failed,
                    'error': error_count,
                    'status': suite_status,
                },
                'results': results,
            })

        except Exception as e:
            logger.exception("ui_suite_run unexpected error")
            return JsonResponse({'success': False, 'error': str(e)}, status=500)

    # GET：渲染执行页面
    suite_cases = (
        UITestSuiteCase.objects
        .filter(ui_test_suite=suite)
        .select_related('test_case')
        .order_by('order')
    )
    return render(request, 'test_manager/ui_test/ui_suite_run.html', {
        'suite': suite,
        'suite_cases': suite_cases,
    })
