import time
import traceback

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import OperationalError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.views.decorators.http import require_POST
from django.contrib import messages
from test_manager.async_executor import logger
from test_manager.forms import ScheduledTaskForm
from test_manager.model.models import TestSuite
from test_manager.model.ui_models import UITestSuite
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog
from test_manager.scheduler import TaskScheduler
from test_manager.utils.notification import create_scheduled_task_notification


@login_required
def scheduled_task_list(request):
    """定时任务列表"""
    test_suite_id = request.GET.get('test_suite')
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')

    tasks = ScheduledTask.objects.filter(created_by=request.user)

    if test_suite_id:
        tasks = tasks.filter(test_suite_id=test_suite_id)
        test_suite = get_object_or_404(TestSuite, pk=test_suite_id)
    else:
        test_suite = None

    if search_query:
        tasks = tasks.filter(
            Q(name__icontains=search_query) |
            Q(description__icontains=search_query) |
            Q(test_suite__name__icontains=search_query) |
            Q(ui_test_suite__name__icontains=search_query)
        )

    if status_filter:
        tasks = tasks.filter(status=status_filter)

    # 分页
    paginator = Paginator(tasks, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'test_suite': test_suite,
        'search_query': search_query,
        'status_filter': status_filter,
        'status_choices': ScheduledTask.STATUS_CHOICES,
    }

    return render(request, 'test_manager/scheduled_task_list.html', context)


@login_required
def scheduled_task_create(request):
    """创建定时任务 - 修复版本，确保立即同步到Celery Beat"""
    import logging
    logger = logging.getLogger(__name__)

    test_suite_id = request.GET.get('test_suite')

    if request.method == 'POST':
        form = ScheduledTaskForm(request.POST, test_suite_id=test_suite_id)
        if form.is_valid():
            try:
                # 保存定时任务
                task = form.save(commit=False)
                task.created_by = request.user
                task.save()
                create_scheduled_task_notification(request.user, task.name, '待执行')
                logger.info(f"定时任务已保存到数据库: {task.name} (ID: {task.id})")

                # 立即同步到Celery Beat - 修复部分
                try:
                    # 检查任务状态 - 使用正确的属性名
                    # 先检查常见的状态属性名
                    task_enabled = True  # 默认启用

                    # 检查常见的状态字段名
                    if hasattr(task, 'enabled'):
                        task_enabled = task.enabled
                    elif hasattr(task, 'is_active'):
                        task_enabled = task.is_active
                    elif hasattr(task, 'status'):
                        # 如果status字段存在，可能需要根据具体值判断
                        task_enabled = getattr(task, 'status', 'active') == 'active'
                    else:
                        logger.info(f"未找到明确的状态字段，默认启用任务")

                    if not task_enabled:
                        logger.warning(f"定时任务被禁用: {task.name}")
                        messages.warning(
                            request,
                            f'定时任务 "{task.name}" 创建成功，但处于禁用状态，不会执行。'
                        )
                        return redirect('scheduled_task_detail', pk=task.pk)

                    # 重新计算下次执行时间
                    if hasattr(task, 'update_next_run_time'):
                        task.update_next_run_time()
                        logger.info(f"下次执行时间已计算: {getattr(task, 'next_run_time', 'N/A')}")
                    else:
                        logger.warning("任务对象没有update_next_run_time方法")

                    # 保存任务以确保时间更新
                    task.save()

                    # 创建或更新Celery Beat任务（调度器内部对 database is locked 做退避重试）
                    celery_task = TaskScheduler.create_or_update_celery_task(task)
                    if celery_task:
                        logger.info(f"Celery Beat任务创建成功: {getattr(task, 'celery_task_id', 'N/A')}")
                    else:
                        logger.warning(f"Celery Beat任务创建返回None: {task.name}")

                    if celery_task:
                        # 强制更新调度器
                        try:
                            # 尝试不同的更新方法
                            from django_celery_beat.models import PeriodicTask, PeriodicTasks

                            if hasattr(PeriodicTasks, 'update_changed'):
                                PeriodicTasks.update_changed()
                                logger.info("使用PeriodicTasks.update_changed()更新调度器")
                            elif hasattr(PeriodicTask, 'update_changed'):
                                PeriodicTask.update_changed()
                                logger.info("使用PeriodicTask.update_changed()更新调度器")
                            else:
                                logger.warning("未找到可用的调度器更新方法")
                        except Exception as e:
                            logger.warning(f"调度器更新失败: {str(e)}")

                        # 验证同步结果
                        try:
                            from django_celery_beat.models import PeriodicTask
                            celery_task_id = getattr(task, 'celery_task_id', None)

                            if celery_task_id:
                                celery_task_exists = PeriodicTask.objects.filter(name=celery_task_id).first()
                            else:
                                # 如果没有celery_task_id，尝试通过任务名称查找
                                task_name = f"scheduled_task_{task.id}"
                                celery_task_exists = PeriodicTask.objects.filter(name=task_name).first()

                            if celery_task_exists:
                                logger.info(f"验证成功: Celery Beat任务已存在于数据库")
                                logger.info(
                                    f"Celery任务详情: ID={celery_task_exists.id}, 名称={celery_task_exists.name}, 启用={celery_task_exists.enabled}")

                                if celery_task_exists.enabled:
                                    next_run = getattr(task, 'next_run_time', '未知')
                                    messages.success(
                                        request,
                                        f'定时任务 "{task.name}" 创建成功，已同步到调度器。下次执行时间: {next_run}'
                                    )
                                else:
                                    messages.warning(
                                        request,
                                        f'定时任务 "{task.name}" 创建成功，但Celery任务被禁用，不会执行。'
                                    )
                            else:
                                logger.error(f"验证失败: Celery Beat任务不存在于数据库")
                                # 尝试列出所有任务进行调试
                                all_tasks = PeriodicTask.objects.all().values_list('name', flat=True)
                                logger.info(f"当前所有Celery任务: {list(all_tasks)}")
                                messages.error(
                                    request,
                                    f'调度器同步验证失败，任务可能无法按时执行。请检查Celery Beat服务状态。'
                                )
                        except Exception as e:
                            logger.error(f"验证Celery任务时出错: {str(e)}")
                    else:
                        logger.error(f"Celery Beat任务创建完全失败")
                        messages.error(
                            request,
                            f'定时任务 "{task.name}" 创建成功，但同步到调度器失败。请检查Celery Beat服务状态。'
                        )

                except Exception as sync_error:
                    logger.error(f"同步到Celery Beat失败: {str(sync_error)}")
                    logger.error(f"同步错误详情: {traceback.format_exc()}")
                    if 'locked' in str(sync_error).lower():
                        messages.error(
                            request,
                            f'定时任务 "{task.name}" 已创建，但数据库繁忙未能写入调度器，请稍后重试。'
                        )
                    else:
                        messages.error(
                            request,
                            f'定时任务创建成功，但同步到调度器失败: {str(sync_error)}。请检查Celery Beat配置。'
                        )

                return redirect('scheduled_task_detail', pk=task.pk)

            except Exception as e:
                logger.error(f"创建定时任务失败: {str(e)}")
                logger.error(f"创建错误详情: {traceback.format_exc()}")
                messages.error(request, f'创建定时任务失败: {str(e)}')

    else:
        initial = {}
        if test_suite_id:
            initial['test_suite'] = test_suite_id
        form = ScheduledTaskForm(initial=initial, test_suite_id=test_suite_id)

    return render(request, 'test_manager/scheduled_task_form.html', {
        'form': form,
        'title': '创建定时任务',
        'ui_test_suites': UITestSuite.objects.select_related('project').order_by('-created_at'),
    })


@login_required
def scheduled_task_detail(request, pk):
    """定时任务详情"""
    task = get_object_or_404(ScheduledTask, pk=pk, created_by=request.user)

    # 获取执行日志
    logs = TaskExecutionLog.objects.filter(scheduled_task=task).order_by('-start_time')

    # 分页
    paginator = Paginator(logs, 10)
    page_number = request.GET.get('page')
    logs_page = paginator.get_page(page_number)

    context = {
        'task': task,
        'logs_page': logs_page,
    }

    return render(request, 'test_manager/scheduled_task_detail.html', context)


@login_required
def scheduled_task_edit(request, pk):
    """编辑定时任务 - 优化版本，确保立即同步到Celery Beat"""
    import logging
    logger = logging.getLogger(__name__)

    task = get_object_or_404(ScheduledTask, pk=pk, created_by=request.user)

    if request.method == 'POST':
        form = ScheduledTaskForm(request.POST, instance=task)
        if form.is_valid():
            try:
                # 保存定时任务
                task = form.save()
                logger.info(f"定时任务已更新到数据库: {task.name} (ID: {task.id})")

                # 立即同步到Celery Beat（旧任务由调度器统一清理）
                try:
                    # 计算下次执行时间
                    task.update_next_run_time()
                    logger.info(f"下次执行时间已更新: {task.next_run_time}")

                    # 创建新的Celery Beat任务
                    celery_task = TaskScheduler.create_or_update_celery_task(task)

                    if celery_task:
                        logger.info(f"Celery Beat任务更新成功: {task.celery_task_id}")
                        messages.success(
                            request,
                            f'定时任务 "{task.name}" 更新成功，已同步到调度器。下次执行时间: {task.next_run_time}'
                        )
                    else:
                        logger.warning(f"Celery Beat任务更新失败: {task.name}")
                        messages.warning(
                            request,
                            f'定时任务 "{task.name}" 更新成功，但同步到调度器失败。请检查Celery Beat服务状态。'
                        )

                    # 验证同步结果
                    from django_celery_beat.models import PeriodicTask
                    if task.celery_task_id and PeriodicTask.objects.filter(name=task.celery_task_id).exists():
                        logger.info(f"验证成功: Celery Beat任务已存在于数据库")
                        messages.info(request, f'调度器同步验证成功')
                    else:
                        logger.error(f"验证失败: Celery Beat任务不存在于数据库")
                        messages.error(request, f'调度器同步验证失败，任务可能无法按时执行')

                except Exception as sync_error:
                    logger.error(f"同步到Celery Beat失败: {str(sync_error)}")
                    logger.error(f"同步错误详情: {traceback.format_exc()}")
                    messages.error(
                        request,
                        f'定时任务更新成功，但同步到调度器失败: {str(sync_error)}'
                    )

                return redirect('scheduled_task_detail', pk=task.pk)

            except Exception as e:
                logger.error(f"更新定时任务失败: {str(e)}")
                logger.error(f"更新错误详情: {traceback.format_exc()}")
                messages.error(request, f'更新定时任务失败: {str(e)}')

    else:
        form = ScheduledTaskForm(instance=task)

    return render(request, 'test_manager/scheduled_task_form.html', {
        'form': form,
        'task': task,
        'title': f'编辑定时任务: {task.name}',
        'ui_test_suites': UITestSuite.objects.select_related('project').order_by('-created_at'),
    })


DELETE_LOCK_RETRIES = 5
DELETE_RETRY_DELAY = 0.2


def _delete_beat_and_local(task):
    """同一事务内删除调度器任务与本地任务，避免只删一半。"""
    from django_celery_beat.models import PeriodicTask

    with transaction.atomic():
        deleted_beat_tasks = 0
        if task.celery_task_id:
            deleted_beat_tasks, _ = PeriodicTask.objects.filter(
                name=task.celery_task_id
            ).delete()
        ScheduledTask.objects.filter(pk=task.pk).delete()
    return deleted_beat_tasks


def _delete_with_lock_retry(task):
    for attempt in range(1, DELETE_LOCK_RETRIES + 1):
        try:
            return _delete_beat_and_local(task)
        except OperationalError as exc:
            if 'locked' not in str(exc).lower() or attempt == DELETE_LOCK_RETRIES:
                raise
            logger.warning(f"删除定时任务遇到数据库锁，第 {attempt} 次重试: {exc}")
            time.sleep(DELETE_RETRY_DELAY * attempt)


@login_required
def scheduled_task_delete(request, pk):
    """删除定时任务 - 事务化删除本地与 Beat 任务，锁冲突自动重试"""
    import logging
    logger = logging.getLogger(__name__)

    task = get_object_or_404(ScheduledTask, pk=pk, created_by=request.user)

    if request.method == 'POST':
        task_name = task.name
        celery_task_id = task.celery_task_id
        logger.info(f"开始删除定时任务: {task_name} (ID: {task.id})")

        try:
            deleted_beat_tasks = _delete_with_lock_retry(task)
        except Exception as e:
            logger.error(f"删除定时任务失败: {str(e)}")
            logger.error(f"删除错误详情: {traceback.format_exc()}")
            messages.error(request, f'删除定时任务失败: {str(e)}，任务未删除，请稍后重试')
            return redirect('scheduled_task_detail', pk=pk)

        logger.info(f"成功删除定时任务: {task_name}")
        if celery_task_id and deleted_beat_tasks:
            messages.success(request, f'定时任务 "{task_name}" 已完全删除（包括调度器任务）')
        elif celery_task_id:
            logger.warning(f"Celery Beat任务不存在: {celery_task_id}")
            messages.warning(request, f'定时任务 "{task_name}" 已删除，调度器中未找到对应调度任务: {celery_task_id}')
        else:
            messages.success(request, f'定时任务 "{task_name}" 已删除')

        return redirect('scheduled_task_list')

    return render(request, 'test_manager/scheduled_task_confirm_delete.html', {'task': task})


@login_required
@require_POST
def scheduled_task_toggle_status(request, pk):
    """切换定时任务状态 - 优化版本，确保立即同步到Celery Beat"""
    import logging
    logger = logging.getLogger(__name__)

    task = get_object_or_404(ScheduledTask, pk=pk, created_by=request.user)
    old_status = task.status

    try:
        if task.status == 'active':
            task.status = 'paused'
            message = f'定时任务 "{task.name}" 已暂停'
        else:
            task.status = 'active'
            task.update_next_run_time()
            message = f'定时任务 "{task.name}" 已激活'

        task.save()
        logger.info(f"任务状态已更新: {task.name} - {old_status} -> {task.status}")

        # 立即同步到Celery Beat
        try:
            if task.status == 'active':
                # 激活任务 - 创建Celery Beat任务
                celery_task = TaskScheduler.create_or_update_celery_task(task)
                if celery_task:
                    logger.info(f"Celery Beat任务已激活: {task.celery_task_id}")
                    message += f"，下次执行时间: {task.next_run_time}"
                else:
                    logger.warning(f"Celery Beat任务激活失败: {task.name}")
                    message += "，但调度器同步失败"
            else:
                # 暂停任务 - 删除Celery Beat任务
                TaskScheduler.delete_celery_task(task)
                logger.info(f"Celery Beat任务已暂停: {task.name}")

        except Exception as sync_error:
            logger.error(f"状态切换同步失败: {str(sync_error)}")
            message += f"，但调度器同步失败: {str(sync_error)}"

        messages.success(request, message)

        return JsonResponse({
            'success': True,
            'status': task.status,
            'message': message,
            'next_run_time': task.next_run_time.strftime('%Y-%m-%d %H:%M:%S') if task.next_run_time else None
        })

    except Exception as e:
        logger.error(f"切换任务状态失败: {str(e)}")
        logger.error(f"状态切换错误详情: {traceback.format_exc()}")

        return JsonResponse({
            'success': False,
            'message': f'切换任务状态失败: {str(e)}',
            'error': str(e)
        })


@login_required
@require_POST
def scheduled_task_run_now(request, pk):
    """立即执行定时任务"""
    task = get_object_or_404(ScheduledTask, pk=pk, created_by=request.user)
    try:
        # 检查任务状态
        if not task.is_enabled:
            messages.error(request, f'定时任务 "{task.name}" 已禁用，无法执行')
            return JsonResponse({
                'success': False,
                'message': f'定时任务 "{task.name}" 已禁用，无法执行'
            })

        # 检查Celery是否可用
        try:
            from celery import current_app
            i = current_app.control.inspect()
            active_workers = i.active()

            if not active_workers:
                messages.error(request, 'Celery服务未运行，无法执行定时任务')
                return JsonResponse({
                    'success': False,
                    'message': 'Celery服务未运行，无法执行定时任务'
                })

        # aqg: top-level boundary — broker inspection failure must not block local execution
        except Exception:
            logger.exception('Celery 状态检查失败')

        # 尝试异步执行任务
        try:
            from ..tasks import execute_scheduled_test_suite
            result = execute_scheduled_test_suite.delay(task.id)

            messages.success(request, f'定时任务 "{task.name}" 已开始执行')

            return JsonResponse({
                'success': True,
                'message': f'定时任务 "{task.name}" 已开始执行',
                'task_id': result.id
            })

        # aqg: top-level boundary — fall back to synchronous execution when the broker rejects the task
        except Exception:
            logger.exception('Celery 任务提交失败，回退到同步模式')

            # 尝试直接执行任务（同步方式）
            try:
                from ..tasks import execute_scheduled_test_suite

                # 在后台线程中执行，避免阻塞请求
                import threading

                def run_task_sync():
                    try:
                        execute_scheduled_test_suite(task.id)
                    # aqg: top-level boundary — background thread has no caller to re-raise to
                    except Exception:
                        logger.exception('同步执行定时任务失败')

                thread = threading.Thread(target=run_task_sync)
                thread.daemon = True
                thread.start()

                messages.success(request, f'定时任务 "{task.name}" 已开始执行（同步模式）')

                return JsonResponse({
                    'success': True,
                    'message': f'定时任务 "{task.name}" 已开始执行（同步模式）',
                    'task_id': 'sync_execution'
                })

            except Exception as sync_error:
                logger.exception('同步执行也失败')
                messages.error(request, f'定时任务 "{task.name}" 执行失败: {str(sync_error)}')

                return JsonResponse({
                    'success': False,
                    'message': f'定时任务 "{task.name}" 执行失败: {str(sync_error)}',
                    'error': str(sync_error)
                })

    except Exception as e:
        logger.exception('scheduled_task_run_now 视图异常')
        messages.error(request, f'执行定时任务时发生错误: {str(e)}')

        return JsonResponse({
            'success': False,
            'message': f'执行定时任务时发生错误: {str(e)}',
            'error': str(e)
        })


@login_required
def task_execution_log_detail(request, pk):
    """任务执行日志详情"""
    log = get_object_or_404(
        TaskExecutionLog, pk=pk, scheduled_task__created_by=request.user,
    )

    context = {
        'log': log,
    }

    # UI 套件：通过 ui_suite_run_id 精确查询本次执行的所有 UITestResult
    if log.scheduled_task.suite_type == 'ui' and log.ui_suite_run_id:
        from test_manager.model.ui_models import UITestResult
        ui_results = (
            UITestResult.objects
            .filter(ui_suite_run_id=log.ui_suite_run_id)
            .select_related('test_case')
            .order_by('created_at')
        )
        context['ui_results'] = ui_results
        context['ui_total'] = ui_results.count()
        context['ui_passed'] = ui_results.filter(status='passed').count()
        context['ui_failed'] = ui_results.filter(status='failed').count()
        context['ui_error'] = ui_results.filter(status='error').count()

        # 如果有关联的 UI 测试运行，传递给模板
        if log.ui_test_run:
            context['ui_test_run'] = log.ui_test_run

    return render(request, 'test_manager/task_execution_log_detail.html', context)
