import logging
from functools import wraps

from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django_celery_beat.models import PeriodicTask
from test_manager.model.schedule import ScheduledTask
from test_manager.scheduler import TaskScheduler
from test_manager.api.views import push_scheduled_task_update

logger = logging.getLogger(__name__)


def staff_required(view_func):
    """登录且具备 staff 权限才能访问调试接口"""
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            return JsonResponse({'success': False, 'message': '权限不足'}, status=403)
        return view_func(request, *args, **kwargs)
    return _wrapped


@staff_required
def task_monitor(request):
    """任务监控页面"""
    return render(request, 'debug/task_monitor.html')


# ==================== 队列管理 ====================
@login_required
def queue_monitor(request):
    """队列管理页面"""
    return render(request, 'debug/queue_monitor.html')


QUEUE_INSPECT_DEADLINE = 8.0
SNAPSHOT_COMMAND_DEADLINE = 6.0


def _degraded_queue_payload():
    """broker 不可用时的空快照，保证前端仍能渲染页面"""
    return {
        'workers': [],
        'queues': [{'name': 'celery', 'active_messages': 0, 'consumer_count': 0}],
        'registered_tasks': [],
        'total_workers': 0,
        'total_tasks': 0,
        'total_queues': 1,
        'stats': {},
    }


def _collect_queue_snapshot():
    """采集 worker/队列快照（broker 无响应时抛错，由调用方降级）"""
    from celery import current_app
    from test_manager.utils.broker import bounded_inspect, call_all_with_deadline

    # 每条 inspect 命令都要等 broker 回复，串行会让队列页耗时叠加，这里并发采集
    def _inspect(method):
        return lambda: getattr(bounded_inspect(), method)()

    active_workers, reserved_tasks, scheduled_tasks, active_queues, registered_tasks, stats = (
        call_all_with_deadline([
            _inspect(name)
            for name in ('active', 'reserved', 'scheduled', 'active_queues', 'registered', 'stats')
        ], SNAPSHOT_COMMAND_DEADLINE)
    )
    active_workers = active_workers or {}
    reserved_tasks = reserved_tasks or {}
    scheduled_tasks = scheduled_tasks or {}
    active_queues = active_queues or {}
    registered_tasks = registered_tasks or {}
    stats = stats or {}

    # 构建 worker 状态
    workers_data = []
    for worker_name, tasks in active_workers.items():
        reserved = reserved_tasks.get(worker_name, [])
        scheduled = scheduled_tasks.get(worker_name, [])
        workers_data.append({
            'name': worker_name,
            'status': 'online',
            'active_tasks': len(tasks),
            'reserved_tasks': len(reserved),
            'scheduled_tasks': len(scheduled),
            'active_task_list': [
                {'id': t.get('id', ''), 'name': t.get('name', ''), 'time_start': t.get('time_start')}
                for t in tasks[:5]  # 最多显示5个
            ]
        })

    # 获取所有注册的队列
    # 方法1: 从 Celery 配置获取显式定义的队列
    task_queues_config = current_app.conf.task_queues
    all_queues = []
    
    if task_queues_config:
        for q in task_queues_config:
            # Queue 对象可能有 name 属性
            if hasattr(q, 'name'):
                qname = str(q.name)
            else:
                qname = str(q)
            if qname not in all_queues:
                all_queues.append(qname)
    
    # 方法2: 从 active_queues 获取 worker 正在监听的队列
    # active_queues() 返回 {worker: [queue, ...]}，直接遍历会拿到 worker 名
    per_worker_queues = active_queues.values() if isinstance(active_queues, dict) else [active_queues]
    for queues in per_worker_queues:
        for q in queues or []:
            if isinstance(q, dict):
                qname = q.get('name', 'celery')
            else:
                qname = str(q)
            if qname and qname not in all_queues:
                all_queues.append(qname)
    
    # 方法3: 从已知的定时任务和队列路由中获取队列
    # 获取所有 PeriodicTask 和 CrontabSchedule，它们可能定义了自己的队列
    try:
        from django_celery_beat.models import PeriodicTask, IntervalSchedule, CrontabSchedule
        periodic_tasks = PeriodicTask.objects.filter(enabled=True).exclude(task='')
        for pt in periodic_tasks:
            # 从任务的路由或队列设置中获取队列名
            queue_name = getattr(pt, 'queue', None)
            if queue_name and queue_name not in all_queues:
                all_queues.append(queue_name)
    except Exception:  # aqg: top-level boundary
        pass
    
    # 方法4: 从任务路由配置中获取队列
    task_routes = current_app.conf.task_routes or {}
    for task_name in task_routes.keys():
        route = task_routes[task_name]
        if isinstance(route, dict):
            queue = route.get('queue')
            if queue and queue not in all_queues:
                all_queues.append(queue)
    
    # 如果仍然没有队列，添加默认队列
    if not all_queues:
        all_queues = ['celery']
    
    # 去重并排序
    all_queues = sorted(list(set(all_queues)))

    # 获取所有任务
    all_tasks = []
    task_set = set()  # 用于去重
    for worker, tasks in registered_tasks.items():
        for task_name in tasks:
            if task_name not in task_set:
                task_set.add(task_name)
                # 获取任务的额外信息
                task_info = {
                    'name': task_name,
                    'worker': worker,
                    'type': '未知',
                }
                # 判断任务类型
                if 'periodic' in task_name or 'beat' in task_name or 'schedule' in task_name:
                    task_info['type'] = '定时任务'
                elif 'test' in task_name or 'run' in task_name:
                    task_info['type'] = '测试任务'
                elif 'push' in task_name or 'register' in task_name:
                    task_info['type'] = '推送任务'
                else:
                    task_info['type'] = '普通任务'
                
                all_tasks.append(task_info)

    # 构建队列详情列表
    queues_data = []
    for qname in all_queues:
        queue_info = {
            'name': qname,
            'active_messages': 0,
            'consumer_count': 0
        }
        # 从 stats 和 active_queues 中获取队列信息
        for worker_name, worker_stats in stats.items():
            # 检查 worker 是否监听此队列
            for aq in active_queues:
                if isinstance(aq, dict) and aq.get('name') == qname:
                    queue_info['consumer_count'] += 1
        queues_data.append(queue_info)

    return {
        'workers': workers_data,
        'queues': queues_data,
        'registered_tasks': all_tasks,
        'total_workers': len(workers_data),
        'total_tasks': len(all_tasks),
        'total_queues': len(all_queues),
        'stats': stats,
    }


@login_required
def queue_monitor_api(request):
    """队列状态 API，broker 无响应时降级返回空快照并附带 broker_error"""
    from test_manager.utils.broker import call_with_deadline

    try:
        snapshot = call_with_deadline(_collect_queue_snapshot, QUEUE_INSPECT_DEADLINE)
    except Exception as e:  # aqg: top-level boundary
        logger.warning(f'队列状态采集失败: {e}')
        payload = _degraded_queue_payload()
        payload['broker_error'] = str(e)
        return JsonResponse({'success': True, **payload})

    return JsonResponse({'success': True, **snapshot})


@login_required
@require_POST
def queue_purge_api(request):
    """清空队列 API"""
    try:
        from celery import current_app

        queue_name = request.POST.get('queue', 'celery')
        result = current_app.control.purge()
        return JsonResponse({
            'success': True,
            'message': f'已清空队列 {queue_name}，删除 {result} 条消息'
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'清空队列失败: {str(e)}'
        })


def _inspect_tasks(data_type):
    """按类型获取 worker 任务详情（broker 无响应时抛错）"""
    from test_manager.utils.broker import bounded_inspect

    inspector = bounded_inspect()

    if data_type == 'active':
        return inspector.active() or {}
    if data_type == 'reserved':
        return inspector.reserved() or {}
    if data_type == 'scheduled':
        return inspector.scheduled() or {}
    return {}


@login_required
@require_POST
def queue_inspect_api(request):
    """检查队列任务详情 API，broker 无响应时降级为空结果并附带 broker_error"""
    from test_manager.utils.broker import call_with_deadline

    data_type = request.POST.get('type', 'active')  # active, reserved, scheduled

    try:
        data = call_with_deadline(lambda: _inspect_tasks(data_type), QUEUE_INSPECT_DEADLINE)
    except Exception as e:  # aqg: top-level boundary
        logger.warning(f'队列任务检查失败: {e}')
        return JsonResponse({
            'success': True,
            'type': data_type,
            'data': {},
            'broker_error': str(e),
        })

    return JsonResponse({
        'success': True,
        'type': data_type,
        'data': data,
    })


@staff_required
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
        logger.exception('task_monitor_api failed')
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@staff_required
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


@staff_required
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
