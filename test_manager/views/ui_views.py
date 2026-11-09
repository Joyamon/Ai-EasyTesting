from django.shortcuts import redirect
from test_manager.async_executor import execute_ui_test_case_async
from django.core.paginator import Paginator
from django.db import models, transaction
from test_manager.model.ui_models import UITestStep, UITestResult
from test_manager.model.models import Project, TestCase, TestRun, Environment
import logging
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods, require_POST
import json
from django.shortcuts import get_object_or_404, render
from django.contrib.auth.decorators import login_required

logger = logging.getLogger(__name__)


@login_required
def ui_test_case_list(request):
    """UI 测试用例列表"""
    queryset = TestCase.objects.all().order_by('-created_at').filter(test_type='ui')
    project_id = request.GET.get('project')
    search_query = request.GET.get('search', '')

    if project_id:
        queryset = queryset.filter(project_id=project_id)

    if search_query:
        queryset = queryset.filter(name__icontains=search_query)

    paginator = Paginator(queryset, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    projects = Project.objects.all()
    current_project = None
    if project_id:
        current_project = get_object_or_404(Project, id=project_id)

    context = {
        'page_obj': page_obj,
        'test_cases': page_obj,
        'projects': projects,
        'current_project': current_project,
        'search_query': search_query,
    }
    return render(request, 'test_manager/ui_test/ui_test_case_list.html', context)


@login_required
def ui_test_case_create(request):
    """创建 UI 测试用例"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            test_case = TestCase.objects.create(
                name=data.get('name'),
                project_id=data.get('project_id'),
                description=data.get('description', ''),
                target_url=data.get('url', ''),
                browser_type=data.get('browser_type', 'chromium'),
                created_by=request.user,
                test_type='ui',
            )

            return JsonResponse({'success': True, 'id': test_case.id})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=400)

    projects = Project.objects.all()
    context = {'projects': projects}
    return render(request, 'test_manager/ui_test/ui_test_case_form.html', context)


@login_required
def ui_test_case_detail(request, pk):
    """UI 测试用例详情"""
    test_case = get_object_or_404(TestCase, pk=pk)
    steps = test_case.ui_steps.all().order_by('step_number')  # 使用默认反向关系名

    context = {
        'test_case': test_case,
        'steps': steps,
    }
    return render(request, 'test_manager/ui_test/ui_test_case_detail.html', context)


@login_required
def ui_test_case_edit(request, pk):
    """编辑 UI 测试用例"""
    test_case = get_object_or_404(TestCase, pk=pk)

    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            test_case.name = data.get('name', test_case.name)
            test_case.description = data.get('description', test_case.description)
            test_case.target_url = data.get('url', test_case.target_url)
            test_case.browser_type = data.get('browser_type', test_case.browser_type)
            test_case.save()
            return JsonResponse({'success': True})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=400)

    projects = Project.objects.all()
    context = {
        'test_case': test_case,
        'projects': projects,
    }
    return render(request, 'test_manager/ui_test/ui_test_case_form.html', context)


@login_required
def ui_test_case_delete(request, pk):
    """删除 UI 测试用例"""
    test_case = get_object_or_404(TestCase, pk=pk)
    if request.method == 'POST':
        test_case.delete()
        return redirect('ui_test_case_list')

    context = {'test_case': test_case}
    return render(request, 'test_manager/ui_test/ui_test_case_confirm_delete.html', context)


@login_required
def ui_test_step_add(request, test_case_id):
    """添加 UI 测试步骤"""
    test_case = get_object_or_404(TestCase, pk=test_case_id)

    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            # 获取当前最大的 step_number
            max_order_dict = UITestStep.objects.filter(test_case=test_case).aggregate(
                max_step=models.Max('step_number')
            )
            max_step = max_order_dict.get('max_step')
            next_step_number = (max_step + 1) if max_step is not None else 1

            step = UITestStep.objects.create(
                test_case=test_case,
                step_number=next_step_number,
                action_type=data.get('action'),
                action_value=data.get('value', ''),
                element_selector=data.get('locator_value'),
                selector_type=data.get('locator_type'),
                description=data.get('description', '')
            )
            return JsonResponse({
                'success': True,
                'id': step.id,
                'step_number': step.step_number
            })
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=400)

    context = {
        'test_case': test_case,
        'action_choices': UITestStep.ACTION_TYPES,
        'locator_choices': UITestStep.SELECTOR_TYPES,
    }
    return render(request, 'test_manager/ui_test/ui_test_step_form.html', context)


@login_required
def ui_test_step_edit(request, step_id):
    """编辑 UI 测试步骤"""
    step = get_object_or_404(UITestStep, pk=step_id)

    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            step.action_type = data.get('action', step.action_type)
            step.element_selector = data.get('locator_value', step.element_selector)
            step.selector_type = data.get('locator_type', step.selector_type)
            step.action_value = data.get('value', step.action_value)
            step.description = data.get('description', step.description)
            step.save()
            return JsonResponse({'success': True})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=400)

    context = {
        'step': step,
        'action_choices': UITestStep.ACTION_TYPES,
        'locator_choices': UITestStep.SELECTOR_TYPES,
    }
    return render(request, 'test_manager/ui_test/ui_test_step_form.html', context)


@login_required
def ui_test_step_delete(request, step_id):
    """删除 UI 测试步骤"""
    step = get_object_or_404(UITestStep, pk=step_id)
    if request.method == 'POST':
        step.delete()
        return JsonResponse({'success': True})

    return JsonResponse({'error': '不支持此请求方法'}, status=405)


@require_http_methods(["GET", "POST"])
@ensure_csrf_cookie
@login_required
def ui_test_run(request, pk):
    """执行 UI 测试用例（后台线程执行，请求立即返回运行 ID）"""
    from django.utils import timezone as tz

    test_case = get_object_or_404(TestCase, pk=pk)

    if request.method == 'POST':
        try:
            data = json.loads(request.body) if request.body else {}
            headless = data.get('headless', False)
            slow_mo = data.get('slow_mo', 0)
            environment_id = data.get('environment')

            environment = None
            if environment_id:
                environment = get_object_or_404(Environment, id=environment_id)

            test_run = TestRun.objects.create(
                name=test_case.name,
                project=test_case.project,
                environment=environment,
                start_time=tz.now(),
                created_by=request.user,
                status='running'
            )

            execute_ui_test_case_async(
                test_case_id=test_case.pk,
                environment_id=environment.pk if environment else None,
                test_run_id=test_run.pk,
                user_id=request.user.pk,
                headless=headless,
                slow_mo=slow_mo,
            )

            return JsonResponse({
                'success': True,
                'async': True,
                'test_run_id': test_run.id,
            })

        except TestCase.DoesNotExist:
            return JsonResponse({'success': False, 'error': '测试用例不存在'}, status=404)
        except Exception as e:
            logger.exception("Unexpected error")
            return JsonResponse({'success': False, 'error': str(e)}, status=500)

    # GET 请求：渲染页面
    environments = Environment.objects.filter(project=test_case.project)
    ui_steps = test_case.ui_steps.all().order_by('step_number')
    context = {
        'test_case': test_case,
        'environments': environments,
        'steps': ui_steps,  # 保持与模板一致的变量名
    }

    return render(request, 'test_manager/ui_test/ui_test_run_list.html', context)


@login_required
def ui_test_run_status(request, test_run_id):
    """查询单个 UI 用例的后台执行状态（供前端轮询）"""
    queryset = TestRun.objects.all()
    if not request.user.is_superuser:
        queryset = queryset.filter(created_by=request.user)
    test_run = get_object_or_404(queryset, pk=test_run_id)

    ui_result = (
        UITestResult.objects
        .filter(test_run=test_run)
        .order_by('-id')
        .first()
    )
    done = test_run.status != 'running'

    payload = {
        'success': True,
        'done': done,
        'status': test_run.status,
        'result_id': ui_result.pk if ui_result else None,
        'error': test_run.error_message if done and not ui_result else '',
    }
    if ui_result:
        payload['result'] = {
            'status': ui_result.status,
            'steps_executed': ui_result.steps_executed,
            'steps_passed': ui_result.steps_passed,
            'steps_failed': ui_result.steps_failed,
            'duration': round(ui_result.duration or 0, 2),
            'success_rate': round(
                (ui_result.steps_passed / ui_result.steps_executed) * 100, 2
            ) if ui_result.steps_executed else 0,
            'error_message': ui_result.error_message,
            'screenshots': ui_result.screenshots,
        }
    return JsonResponse(payload)


@login_required
def ui_test_run_detail(request, run_id):
    test_run = get_object_or_404(UITestResult, pk=run_id)
    steps = test_run.test_case.ui_steps.all().order_by('step_number')

    # 处理截图数据
    raw_screenshots = test_run.screenshots
    processed_screenshots = []

    if raw_screenshots:
        if isinstance(raw_screenshots, list):
            screenshots_list = raw_screenshots
        elif isinstance(raw_screenshots, str):
            try:
                screenshots_list = json.loads(raw_screenshots)
                if not isinstance(screenshots_list, list):
                    screenshots_list = [screenshots_list]
            except (json.JSONDecodeError, TypeError):
                screenshots_list = [raw_screenshots] if raw_screenshots else []
        else:
            screenshots_list = []

        # 清理路径，保留相对于 MEDIA_ROOT 的路径
        for path in screenshots_list:
            if path:
                # 去除可能的前导斜杠和 media/ 前缀
                clean_path = path.lstrip('/')
                if clean_path.startswith('media/'):
                    clean_path = clean_path[6:]  # 移除 media/
                processed_screenshots.append(clean_path)

    context = {
        'test_run': test_run,
        'steps': steps,
        'screenshots': processed_screenshots,
        'screenshot_count': len(processed_screenshots),
    }
    return render(request, 'test_manager/ui_test/ui_test_run_detail.html', context)


@login_required
@require_POST
def ui_test_run_delete(request, run_id):
    """删除 UI 测试运行"""
    test_run = get_object_or_404(UITestResult, pk=run_id)
    test_run.delete()
    return redirect('ui_test_run_list')


@login_required
def ui_test_run_list(request):
    """UI 测试运行列表"""
    queryset = UITestResult.objects.all().order_by('-created_at')
    test_case_id = request.GET.get('test_case')
    status = request.GET.get('status')

    if test_case_id:
        queryset = queryset.filter(test_case_id=test_case_id)

    if status:
        queryset = queryset.filter(status=status)

    paginator = Paginator(queryset, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'test_runs': page_obj,
    }
    return render(request, 'test_manager/ui_test/ui_test_run_list.html', context)


@login_required
def ui_test_case_reorder_steps(request, pk):
    """重新排序 UI 测试步骤

    使用临时步骤号避免 UNIQUE 约束冲突。
    流程：
    1. 使用负数作为临时步骤号
    2. 最后更新为最终的步骤号
    """
    test_case = get_object_or_404(TestCase, pk=pk)

    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            steps = data.get('steps', [])

            if not steps:
                return JsonResponse({
                    'success': False,
                    'error': '步骤列表不能为空'
                }, status=400)

            logger.info(f"Reordering {len(steps)} steps for test case {pk}")

            all_steps = list(
                UITestStep.objects.filter(test_case=test_case).order_by('step_number')
            )
            step_by_id = {step.id: step for step in all_steps}

            submitted_ids = []
            for step_data in steps:
                step_id = step_data.get('id')
                if step_id not in step_by_id:
                    logger.warning(f"UITestStep {step_id} not found for test case {pk}")
                    return JsonResponse({
                        'success': False,
                        'error': f'步骤 {step_id} 不存在'
                    }, status=404)
                if step_id in submitted_ids:
                    return JsonResponse({
                        'success': False,
                        'error': f'步骤 {step_id} 重复提交'
                    }, status=400)
                submitted_ids.append(step_id)

            with transaction.atomic():
                # 第一步：所有步骤先改为唯一的负数临时序号，避开 UNIQUE 约束
                for idx, step in enumerate(all_steps, start=1):
                    step.step_number = -idx
                    step.save(update_fields=['step_number'])

                # 第二步：按提交顺序写入 1..N
                for idx, step_id in enumerate(submitted_ids, start=1):
                    step = step_by_id[step_id]
                    step.step_number = idx
                    step.save(update_fields=['step_number'])

                # 第三步：未提交的旧步骤顺延编号，避免残留负数序号
                next_number = len(submitted_ids) + 1
                submitted_set = set(submitted_ids)
                for step in all_steps:
                    if step.id in submitted_set:
                        continue
                    step.step_number = next_number
                    step.save(update_fields=['step_number'])
                    next_number += 1

            logger.info(f"Test case {pk} steps reordered successfully")
            return JsonResponse({
                'success': True,
                'message': '步骤顺序更新成功'
            })

        except json.JSONDecodeError:
            logger.error("Invalid JSON in request body")
            return JsonResponse({
                'success': False,
                'error': '无效的 JSON 格式'
            }, status=400)
        except Exception as e:
            logger.exception(f"Error reordering steps for test case {pk}: {e}")
            return JsonResponse({
                'success': False,
                'error': f'更新步骤顺序失败: {str(e)}'
            }, status=500)

    return JsonResponse({
        'error': '不支持此请求方法'
    }, status=405)
