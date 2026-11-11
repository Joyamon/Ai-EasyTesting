import logging
import time
from datetime import datetime, timedelta
from django.utils import timezone
from django.db import OperationalError
from django_celery_beat.models import PeriodicTask, CrontabSchedule, IntervalSchedule

import json

from test_manager.model.schedule import ScheduledTask

logger = logging.getLogger(__name__)

CREATE_LOCK_RETRIES = 5
CREATE_LOCK_RETRY_DELAY = 0.2
BEAT_STATUS_DEADLINE = 5.0


class TaskScheduler:
    """定时任务调度器"""

    @staticmethod
    def create_or_update_celery_task(scheduled_task):
        """创建或更新Celery定时任务，遇 database is locked 时退避重试"""
        for attempt in range(1, CREATE_LOCK_RETRIES + 1):
            try:
                return TaskScheduler._create_or_update_celery_task(scheduled_task)
            except OperationalError as exc:
                if 'locked' not in str(exc).lower() or attempt == CREATE_LOCK_RETRIES:
                    raise
                logger.warning(f"创建Celery任务遇到数据库锁，第 {attempt} 次重试: {exc}")
                time.sleep(CREATE_LOCK_RETRY_DELAY * attempt)

    @staticmethod
    def _create_or_update_celery_task(scheduled_task):
        """单次创建/更新尝试：锁错误上抛，其余错误记录后返回 None"""
        try:
            logger.info(f"开始创建/更新Celery任务: {scheduled_task.name}")

            # 删除旧的Celery任务（如果存在）
            if scheduled_task.celery_task_id:
                try:
                    old_task = PeriodicTask.objects.get(name=scheduled_task.celery_task_id)
                    old_task.delete()
                    logger.info(f"删除旧任务: {scheduled_task.celery_task_id}")
                except PeriodicTask.DoesNotExist:
                    logger.info(f"旧任务不存在: {scheduled_task.celery_task_id}")

            # 清理可能存在的同名任务（防止重复）
            existing_tasks = PeriodicTask.objects.filter(
                name__startswith=f"scheduled_task_{scheduled_task.id}_"
            )
            if existing_tasks.exists():
                logger.info(f"清理 {existing_tasks.count()} 个可能重复的任务")
                existing_tasks.delete()

            # 如果任务被禁用或状态不是激活，不创建Celery任务
            if not scheduled_task.is_enabled or scheduled_task.status != 'active':
                scheduled_task.celery_task_id = ''
                scheduled_task.save(update_fields=['celery_task_id'])
                logger.info(f"任务已禁用或非激活状态，跳过创建: {scheduled_task.name}")
                return None

            # 生成唯一的任务名称
            task_name = f"scheduled_task_{scheduled_task.id}_{int(timezone.now().timestamp())}"

            # 根据调度类型创建不同的调度配置
            periodic_task = None

            if scheduled_task.schedule_type == 'once':
                # 单次执行
                if scheduled_task.scheduled_date and scheduled_task.scheduled_time:
                    eta = datetime.combine(scheduled_task.scheduled_date, scheduled_task.scheduled_time)
                    eta = timezone.make_aware(eta) if timezone.is_naive(eta) else eta

                    # 如果执行时间已过，不创建任务
                    if eta <= timezone.now():
                        logger.warning(f"单次任务执行时间已过: {scheduled_task.name}")
                        return None

                    from django_celery_beat.models import ClockedSchedule
                    clocked, _ = ClockedSchedule.objects.get_or_create(clocked_time=eta)
                    periodic_task = PeriodicTask.objects.create(
                        name=task_name,
                        task='test_manager.tasks.execute_scheduled_test_suite',
                        args=json.dumps([scheduled_task.id]),
                        clocked=clocked,
                        one_off=True,
                        enabled=True,
                    )
                    logger.info(f"创建单次任务: {task_name}, 执行时间: {eta}")

            elif scheduled_task.schedule_type == 'daily':
                # 每日执行
                if scheduled_task.scheduled_time:
                    crontab, created = CrontabSchedule.objects.get_or_create(
                        minute=scheduled_task.scheduled_time.minute,
                        hour=scheduled_task.scheduled_time.hour,
                        day_of_week='*',
                        day_of_month='*',
                        month_of_year='*',
                        timezone=timezone.get_current_timezone()
                    )

                    periodic_task = PeriodicTask.objects.create(
                        name=task_name,
                        task='test_manager.tasks.execute_scheduled_test_suite',
                        args=json.dumps([scheduled_task.id]),
                        crontab=crontab,
                        enabled=True,
                    )
                    logger.info(f"创建每日任务: {task_name}, 时间: {scheduled_task.scheduled_time}")

            elif scheduled_task.schedule_type == 'weekly':
                # 每周执行
                if scheduled_task.weekday and scheduled_task.scheduled_time:
                    # Django的weekday: 0=Sunday, 1=Monday, ..., 6=Saturday
                    # 我们的weekday: 1=Monday, 2=Tuesday, ..., 7=Sunday
                    django_weekday = scheduled_task.weekday % 7

                    crontab, created = CrontabSchedule.objects.get_or_create(
                        minute=scheduled_task.scheduled_time.minute,
                        hour=scheduled_task.scheduled_time.hour,
                        day_of_week=str(django_weekday),
                        day_of_month='*',
                        month_of_year='*',
                        timezone=timezone.get_current_timezone()
                    )

                    periodic_task = PeriodicTask.objects.create(
                        name=task_name,
                        task='test_manager.tasks.execute_scheduled_test_suite',
                        args=json.dumps([scheduled_task.id]),
                        crontab=crontab,
                        enabled=True,
                    )
                    logger.info(
                        f"创建每周任务: {task_name}, 星期{scheduled_task.weekday}, 时间: {scheduled_task.scheduled_time}")

            elif scheduled_task.schedule_type == 'monthly':
                # 每月执行
                if scheduled_task.day_of_month and scheduled_task.scheduled_time:
                    crontab, created = CrontabSchedule.objects.get_or_create(
                        minute=scheduled_task.scheduled_time.minute,
                        hour=scheduled_task.scheduled_time.hour,
                        day_of_week='*',
                        day_of_month=str(scheduled_task.day_of_month),
                        month_of_year='*',
                        timezone=timezone.get_current_timezone()
                    )

                    periodic_task = PeriodicTask.objects.create(
                        name=task_name,
                        task='test_manager.tasks.execute_scheduled_test_suite',
                        args=json.dumps([scheduled_task.id]),
                        crontab=crontab,
                        enabled=True,
                    )
                    logger.info(
                        f"创建每月任务: {task_name}, 日期: {scheduled_task.day_of_month}, 时间: {scheduled_task.scheduled_time}")

            elif scheduled_task.schedule_type == 'cron':
                # Cron表达式
                if scheduled_task.cron_expression:
                    try:
                        # 解析cron表达式
                        parts = scheduled_task.cron_expression.split()
                        if len(parts) == 5:
                            minute, hour, day_of_month, month_of_year, day_of_week = parts

                            crontab, created = CrontabSchedule.objects.get_or_create(
                                minute=minute,
                                hour=hour,
                                day_of_week=day_of_week,
                                day_of_month=day_of_month,
                                month_of_year=month_of_year,
                                timezone=timezone.get_current_timezone()
                            )

                            periodic_task = PeriodicTask.objects.create(
                                name=task_name,
                                task='test_manager.tasks.execute_scheduled_test_suite',
                                args=json.dumps([scheduled_task.id]),
                                crontab=crontab,
                                enabled=True,
                            )
                            logger.info(f"创建Cron任务: {task_name}, 表达式: {scheduled_task.cron_expression}")
                        else:
                            logger.error(f"无效的Cron表达式: {scheduled_task.cron_expression}")
                            return None
                    except OperationalError:
                        raise
                    except Exception as e:
                        logger.error(f"解析Cron表达式失败: {e}")
                        return None
            else:
                logger.error(f"不支持的调度类型: {scheduled_task.schedule_type}")
                return None

            if periodic_task:
                # 更新scheduled_task的celery_task_id
                scheduled_task.celery_task_id = task_name
                scheduled_task.save()

                logger.info(f"成功创建Celery定时任务: {task_name}")
                return periodic_task
            else:
                logger.error(f"创建Celery任务失败: {scheduled_task.name}")
                return None

        except OperationalError:
            raise
        except Exception as e:
            logger.error(f"创建Celery定时任务失败: {e}")
            return None

    @staticmethod
    def delete_celery_task(scheduled_task):
        """删除Celery定时任务"""
        if scheduled_task.celery_task_id:
            try:
                periodic_task = PeriodicTask.objects.get(name=scheduled_task.celery_task_id)
                periodic_task.delete()
                logger.info(f"成功删除Celery定时任务: {scheduled_task.celery_task_id}")
            except PeriodicTask.DoesNotExist:
                logger.warning(f"Celery定时任务不存在: {scheduled_task.celery_task_id}")

            scheduled_task.celery_task_id = ''
            scheduled_task.save()

    @staticmethod
    def sync_all_tasks():
        """同步所有定时任务到Celery Beat"""
        logger.info("开始同步所有定时任务到Celery Beat")

        active_tasks = ScheduledTask.objects.filter(is_enabled=True, status='active')

        success_count = 0
        for task in active_tasks:
            try:
                result = TaskScheduler.create_or_update_celery_task(task)
                if result:
                    success_count += 1
                    task.update_next_run_time()
                    logger.info(f"同步任务成功: {task.name}")
                else:
                    logger.warning(f"同步任务失败: {task.name}")
            except Exception as e:
                logger.error(f"同步任务异常: {task.name}, 错误: {e}")

        logger.info(f"同步完成，成功: {success_count}/{active_tasks.count()}")
        return success_count

    @staticmethod
    def cleanup_orphaned_celery_tasks():
        """清理孤立的Celery任务"""
        logger.info("开始清理孤立的Celery任务")

        # 获取所有以scheduled_task_开头的Celery任务
        celery_tasks = PeriodicTask.objects.filter(name__startswith='scheduled_task_')

        # 获取所有有效的scheduled_task的celery_task_id
        valid_task_ids = set(
            ScheduledTask.objects.exclude(celery_task_id='').values_list('celery_task_id', flat=True)
        )

        # 删除孤立的任务
        orphaned_count = 0
        for celery_task in celery_tasks:
            if celery_task.name not in valid_task_ids:
                celery_task.delete()
                orphaned_count += 1
                logger.info(f"删除孤立任务: {celery_task.name}")

        logger.info(f"清理了 {orphaned_count} 个孤立的Celery任务")
        return orphaned_count

    @staticmethod
    def _query_beat_status():
        """查询 Celery 侧状态（broker 无响应时由 bounded_inspect 抛错）"""
        from test_manager.utils.broker import bounded_inspect

        inspector = bounded_inspect()
        active_tasks = inspector.active()
        scheduled_tasks = inspector.scheduled()
        db_tasks = PeriodicTask.objects.filter(enabled=True).count()

        return {
            'status': 'ok',
            'active_workers': list(active_tasks.keys()) if active_tasks else [],
            'scheduled_tasks_count': len(scheduled_tasks) if scheduled_tasks else 0,
            'db_tasks_count': db_tasks,
            'message': 'Celery Beat状态正常'
        }

    @staticmethod
    def get_celery_beat_status():
        """获取Celery Beat状态，broker 无响应时降级为 error 状态而非阻塞"""
        from test_manager.utils.broker import call_with_deadline

        try:
            return call_with_deadline(TaskScheduler._query_beat_status, BEAT_STATUS_DEADLINE)
        except Exception as e:
            return {
                'status': 'error',
                'message': f'Celery Beat状态检查失败: {str(e)}'
            }

    @staticmethod
    def get_task_monitor_snapshot():
        """任务监控快照，REST 接口与 SSE init 共用同一结构"""
        db_tasks_list = list(
            ScheduledTask.objects.filter(is_enabled=True, status='active')
        )
        celery_tasks_count = PeriodicTask.objects.filter(
            enabled=True, name__startswith='scheduled_task_'
        ).count()
        beat_status = TaskScheduler.get_celery_beat_status()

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

        return {
            'success': True,
            'db_tasks_count': len(db_tasks_list),
            'celery_tasks_count': celery_tasks_count,
            'beat_status': beat_status,
            'tasks': tasks_data,
        }
