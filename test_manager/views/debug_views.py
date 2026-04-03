from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django_celery_beat.models import PeriodicTask
from test_manager.model.schedule import ScheduledTask
from test_manager.scheduler import TaskScheduler
from test_manager.api.views import push_scheduled_task_update


# @login_required
def task_monitor(request):
    """任务监控页面"""
    return render(request, 'debug/task_monitor.html')


# @login_required
def task_monitor_api(request):
    """任务监控API"""
    try:
        # 获取数据库中的任务
        db_tasks = ScheduledTask.objects.filter(is_enabled=True, status='active')
        db_tasks_list = list(db_tasks)  # 提前评估 queryset

        # 获取Celery中的任务
        celery_tasks = PeriodicTask.objects.filter(enabled=True, name__startswith='scheduled_task_')
        celery_tasks_count = celery_tasks.count()  # 提前计算

        # 获取Beat状态（已添加5秒超时保护）
        beat_status = TaskScheduler.get_celery_beat_status()

        # 构建任务列表
        tasks_data = []
        for task in db_tasks_list:
            tasks_data.append({
                'id': task.id,
                'name': task.name,
                'schedule_type': task.schedule_type,
                'schedule_type_display': task.get_schedule_type_display(),
                'next_run_time': task.next_run_time.strftime('%Y-%m-%d %H:%M:%S') if task.next_run_time else None,
                'last_run_time': task.last_run_time.strftime('%Y-%m-%d %H:%M:%S') if task.last_run_time else None,
                'success_rate': task.success_rate,
                'celery_synced': bool(task.celery_task_id),
                'celery_task_id': task.celery_task_id,
            })

        response_data = {
            'success': True,
            'db_tasks_count': len(db_tasks_list),
            'celery_tasks_count': celery_tasks_count,
            'beat_status': beat_status,
            'tasks': tasks_data,
        }

        # 异步推送 SSE 通知给所有订阅者（不阻塞 API 响应）
        import threading
        def async_push():
            try:
                push_scheduled_task_update('task_update', response_data)
            except Exception:
                pass  # 静默失败
        threading.Thread(target=async_push, daemon=True).start()

        return JsonResponse(response_data)

    except Exception as e:
        import traceback
        return JsonResponse({
            'success': False,
            'error': str(e),
            'trace': traceback.format_exc()
        })


# @login_required
@require_POST
def sync_tasks_api(request):
    """同步所有任务API"""
    try:
        success_count = TaskScheduler.sync_all_tasks()
        
        # 推送 SSE 通知
        push_scheduled_task_update('task_update', {'action': 'sync', 'count': success_count})
        
        return JsonResponse({
            'success': True,
            'message': f'成功同步 {success_count} 个任务'
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'同步失败: {str(e)}'
        })


@login_required
@require_POST
def cleanup_tasks_api(request):
    """清理孤立任务API"""
    try:
        cleaned_count = TaskScheduler.cleanup_orphaned_celery_tasks()
        
        # 推送 SSE 通知
        push_scheduled_task_update('task_update', {'action': 'cleanup', 'count': cleaned_count})
        
        return JsonResponse({
            'success': True,
            'message': f'清理了 {cleaned_count} 个孤立任务'
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'清理失败: {str(e)}'
        })


# @login_required
@require_POST
def sync_single_task_api(request, task_id):
    """同步单个任务API"""
    try:
        task = get_object_or_404(ScheduledTask, id=task_id)
        result = TaskScheduler.create_or_update_celery_task(task)

        if result:
            task.update_next_run_time()
            return JsonResponse({
                'success': True,
                'message': f'任务 {task.name} 同步成功'
            })
        else:
            return JsonResponse({
                'success': False,
                'message': f'任务 {task.name} 同步失败'
            })

    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'同步失败: {str(e)}'
        })
