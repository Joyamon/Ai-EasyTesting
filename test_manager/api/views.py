from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from django.shortcuts import get_object_or_404
from django.http import JsonResponse
from django.utils import timezone
from django.db import transaction

from .serializers import (
    ProjectSerializer, EnvironmentSerializer, TestCaseSerializer,
    TestSuiteSerializer, TestSuiteCaseSerializer, TestRunSerializer,
    TestResultSerializer, NotificationSerializer
)
from ..automation.executors.ui_executors import UITestExecutor
from ..model.models import Project, Environment, TestCase, TestRun, TestResult, TestSuite, TestSuiteCase, Notification
from ..model.ui_models import UITestResult
from ..utils.httprunner_executor import execute_test_case, execute_test_suite
from ..tasks import register_pushed_project


# 自定义分页类
class StandardResultsSetPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 100


class ProjectViewSet(viewsets.ModelViewSet):
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        return Project.objects.all().order_by('-created_at')

    @action(detail=False, methods=['post'])
    def push_project(self, request):
        """
        通过队列异步注册/更新任务管理系统推送的项目
        POST /api/projects/push-project/
        """
        push_data = request.data

        task_id = push_data.get('task_id')
        if not task_id:
            return Response(
                {'error': 'task_id 为必填字段'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 发送 Celery 任务，立即返回
        celery_task = register_pushed_project.delay(dict(push_data))

        return Response({
            'message': '项目推送任务已提交队列',
            'task_id': celery_task.id,
            'task_id_value': task_id,
        }, status=status.HTTP_202_ACCEPTED)


class EnvironmentViewSet(viewsets.ModelViewSet):
    queryset = Environment.objects.all()
    serializer_class = EnvironmentSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        project_id = self.request.query_params.get('project', None)
        if project_id:
            return Environment.objects.filter(project_id=project_id).order_by('-created_at')
        return Environment.objects.all().order_by('-created_at')


class TestCaseViewSet(viewsets.ModelViewSet):
    queryset = TestCase.objects.all()
    serializer_class = TestCaseSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        project_id = self.request.query_params.get('project', None)
        if project_id:
            return TestCase.objects.filter(project_id=project_id).order_by('-created_at')
        return TestCase.objects.all().order_by('-created_at')

    @action(detail=True, methods=['post'])
    def run(self, request, pk=None):
        """运行测试（支持 API 和 UI）"""
        test_case = self.get_object()
        environment_id = request.data.get('environment_id')

        if not environment_id:
            return Response(
                {"error": "Environment ID is required"},
                status=status.HTTP_400_BAD_REQUEST
            )

        environment = get_object_or_404(Environment, id=environment_id)

        # 创建测试运行记录
        test_run = TestRun.objects.create(
            name=f"{'UI' if test_case.test_type == 'ui' else 'API'} run: {test_case.name}",
            project=test_case.project,
            environment=environment,
            status='running',
            start_time=timezone.now(),
            created_by=request.user
        )

        try:
            if test_case.test_type == 'api':
                # 执行 API 测试
                from test_manager.utils.httprunner_executor import execute_test_case
                result = execute_test_case(test_case, environment)
                test_run.status = 'completed' if result['status'] == 'passed' else 'failed'
            else:
                # 执行 UI 测试
                import asyncio
                # 【关键修复】在同步上下文中预取步骤，避免 asyncio.run() 内部
                # Django ORM 触发 SynchronousOnlyOperation 异常
                preloaded_steps = list(test_case.ui_steps.all().order_by('step_number'))
                executor = UITestExecutor(
                    test_case, environment, headless=True,
                    preloaded_steps=preloaded_steps
                )
                result = asyncio.run(executor.execute())
                test_run.status = 'completed' if result['status'] == 'passed' else 'failed'

                # 保存 UI 测试结果
                UITestResult.objects.create(
                    test_run=test_run,
                    test_case=test_case,
                    environment=environment,
                    status=result['status'],
                    duration=result.get('duration', 0),
                    steps_executed=result.get('steps_executed', 0),
                    steps_passed=result.get('steps_passed', 0),
                    steps_failed=result.get('steps_failed', 0),
                    error_message=result.get('error_message', ''),
                    screenshots=result.get('screenshots', []),
                    step_details=result.get('step_details', []),
                    execution_source='api_single',  # API-单用例
                    created_by=request.user,
                )

                # 发送通知
                from test_manager.utils.notification import create_ui_test_notification
                create_ui_test_notification(request.user, test_case, result['status'],
                                            result.get('error_message', ''))

            test_run.end_time = timezone.now()
            test_run.save()

            return Response({
                'test_run_id': test_run.id,
                'status': test_run.status,
                'result': result
            })

        except Exception as e:
            test_run.status = 'error'
            test_run.end_time = timezone.now()
            test_run.save()

            return Response({
                'error': str(e),
                'test_run_id': test_run.id
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class TestSuiteViewSet(viewsets.ModelViewSet):
    queryset = TestSuite.objects.all()
    serializer_class = TestSuiteSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        project_id = self.request.query_params.get('project', None)
        if project_id:
            return TestSuite.objects.filter(project_id=project_id).order_by('-created_at')
        return TestSuite.objects.all().order_by('-created_at')

    @action(detail=True, methods=['post'])
    def add_test_case(self, request, pk=None):
        test_suite = self.get_object()
        test_case_id = request.data.get('test_case_id')
        environment_id = request.data.get('environment_id')
        order = request.data.get('order', 0)

        if not test_case_id:
            return Response({"error": "测试用例ID是必填项"}, status=status.HTTP_400_BAD_REQUEST)

        test_case = get_object_or_404(TestCase, id=test_case_id)

        # 检查测试用例是否已经存在于测试套件中
        if TestSuiteCase.objects.filter(test_suite=test_suite, test_case=test_case).exists():
            return Response({"error": "测试用例已经在测试套件中"}, status=status.HTTP_400_BAD_REQUEST)

        # 创建测试套件用例关联，并设置环境（如果提供）
        test_suite_case_data = {
            'test_suite': test_suite,
            'test_case': test_case,
            'order': order
        }

        if environment_id:
            environment = get_object_or_404(Environment, id=environment_id)
            test_suite_case_data['environment'] = environment

        test_suite_case = TestSuiteCase.objects.create(**test_suite_case_data)

        serializer = TestSuiteCaseSerializer(test_suite_case)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def update_test_case_environment(self, request, pk=None):
        test_suite = self.get_object()
        # 优先使用 suite_case_id（TestSuiteCase.pk），兼容旧版 test_case_id（仅在无重复时有效）
        suite_case_id = request.data.get('suite_case_id')
        environment_id = request.data.get('environment_id')

        if suite_case_id:
            test_suite_case = get_object_or_404(TestSuiteCase, id=suite_case_id, test_suite=test_suite)
        else:
            # 兼容旧接口：test_case_id，套件内无重复时可用
            test_case_id = request.data.get('test_case_id')
            if not test_case_id:
                return Response({"error": "suite_case_id 或 test_case_id 必填"}, status=status.HTTP_400_BAD_REQUEST)
            qs = TestSuiteCase.objects.filter(test_suite=test_suite, test_case_id=test_case_id)
            test_suite_case = qs.first()
            if not test_suite_case:
                return Response({"error": "未找到对应记录"}, status=status.HTTP_404_NOT_FOUND)

        if environment_id:
            environment = get_object_or_404(Environment, id=environment_id)
            test_suite_case.environment = environment
        else:
            test_suite_case.environment = None

        test_suite_case.save()

        serializer = TestSuiteCaseSerializer(test_suite_case)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def remove_test_case(self, request, pk=None):
        test_suite = self.get_object()
        # 优先使用 suite_case_id（TestSuiteCase.pk），精确删除一条记录，支持同一 test_case 在套件中多次出现
        suite_case_id = request.data.get('suite_case_id')

        if suite_case_id:
            test_suite_case = get_object_or_404(TestSuiteCase, id=suite_case_id, test_suite=test_suite)
        else:
            # 兼容旧接口：test_case_id，套件内无重复时可用
            test_case_id = request.data.get('test_case_id')
            if not test_case_id:
                return Response({"error": "suite_case_id 或 test_case_id 必填"}, status=status.HTTP_400_BAD_REQUEST)
            qs = TestSuiteCase.objects.filter(test_suite=test_suite, test_case_id=test_case_id)
            if not qs.exists():
                return Response({"error": "未找到对应记录"}, status=status.HTTP_404_NOT_FOUND)
            # 有多条时只删第一条，避免 MultipleObjectsReturned
            test_suite_case = qs.first()

        test_suite_case.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'])
    def update_test_cases(self, request, pk=None):
        """
        批量同步测试套件中的用例列表（添加 / 复制 / 删除 / 更新顺序 / 更新环境）。

        请求体：{ "cases": [
            { "suite_case_id": 1, "environment_id": 2, "order": 1 },   # 更新已有套件用例
            { "test_case_id": 5, "environment_id": 2, "order": 2 },    # 新增/复制用例
        ] }
        `suite_case_id` 是 TestSuiteCase 主键，`test_case_id` 是 TestCase 主键，
        两者语义独立；不在列表中的旧套件用例会被删除。
        """
        test_suite = self.get_object()
        cases_data = request.data.get('cases', [])

        if not isinstance(cases_data, list):
            return Response({"error": "cases 必须是数组"}, status=status.HTTP_400_BAD_REQUEST)

        existing = {c.id: c for c in TestSuiteCase.objects.filter(test_suite=test_suite)}

        # 先完成纯校验，避免非法 ID 触发批量删除
        for item in cases_data:
            if not isinstance(item, dict):
                return Response({"error": "cases 元素必须是对象"}, status=status.HTTP_400_BAD_REQUEST)

            suite_case_id = item.get('suite_case_id')
            if suite_case_id not in (None, ''):
                try:
                    suite_case_id = int(suite_case_id)
                except (TypeError, ValueError):
                    return Response(
                        {"error": "suite_case_id 必须是整数"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if suite_case_id <= 0 or suite_case_id not in existing:
                    return Response(
                        {"error": "suite_case_id 不属于该套件"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            test_case_id = item.get('test_case_id')
            if test_case_id not in (None, ''):
                try:
                    int(test_case_id)
                except (TypeError, ValueError):
                    return Response(
                        {"error": "test_case_id 必须是整数"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        try:
            with transaction.atomic():
                update_ids = []
                for idx, item in enumerate(cases_data):
                    suite_case_id = item.get('suite_case_id')
                    test_case_id = item.get('test_case_id')
                    env_id = item.get('environment_id') or None
                    order = item.get('order', idx + 1)

                    if suite_case_id:
                        suite_case = existing[int(suite_case_id)]
                        suite_case.order = order
                        suite_case.environment_id = env_id
                        suite_case.save(update_fields=['order', 'environment_id'])
                        update_ids.append(suite_case.id)
                    elif test_case_id:
                        tc = get_object_or_404(TestCase, id=int(test_case_id))
                        TestSuiteCase.objects.create(
                            test_suite=test_suite,
                            test_case=tc,
                            order=order,
                            environment_id=env_id
                        )

                # 删除不在更新列表中的旧关联（仅按 TestSuiteCase.id 精确匹配）
                to_delete = [sid for sid in existing if sid not in update_ids]
                if to_delete:
                    TestSuiteCase.objects.filter(id__in=to_delete).delete()
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({"message": "更新成功"}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def copy_test_case(self, request, pk=None):
        """
        在套件中复制一个已有用例（追加一条新记录，不影响其他用例）。
        请求体：{ "test_case_id": <TestCase.id> }
        """
        test_suite = self.get_object()
        tc_id = request.data.get('test_case_id')
        if not tc_id:
            return Response({"error": "test_case_id 必填"}, status=status.HTTP_400_BAD_REQUEST)

        tc = get_object_or_404(TestCase, id=tc_id)
        max_order = TestSuiteCase.objects.filter(test_suite=test_suite).order_by('-order').values_list('order', flat=True).first() or 0
        TestSuiteCase.objects.create(
            test_suite=test_suite,
            test_case=tc,
            order=max_order + 1,
            environment=None
        )
        return Response({"message": "复制成功"}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def run(self, request, pk=None):
        test_suite = self.get_object()
        default_environment_id = request.data.get('environment_id')

        if not default_environment_id:
            return Response({"error": "默认环境ID是必填项"}, status=status.HTTP_400_BAD_REQUEST)
        default_environment = get_object_or_404(Environment, id=default_environment_id)

        # 获取每个测试用例的环境设置（非法参数直接跳过，避免 500）
        case_environments = {}
        for key, value in request.data.items():
            if not key.startswith('case_environment_') or not value:
                continue
            try:
                case_id = int(key.replace('case_environment_', '', 1))
                environment_id_for_case = int(value)
            except (TypeError, ValueError):
                continue
            case_environments[case_id] = environment_id_for_case

        # Create a test run
        test_run = TestRun.objects.create(
            name=request.data.get('name', f"Suite run: {test_suite.name}"),
            project=test_suite.project,
            test_suite=test_suite,
            environment=default_environment,  # 默认环境
            status='running',
            start_time=timezone.now(),
            created_by=request.user
        )

        # Execute the test suite with custom environments
        results = execute_test_suite(test_suite, default_environment, case_environments)

        # Create test results
        for result in results:
            # 获取测试用例使用的环境
            environment_id = result.get('environment_id', default_environment_id)
            environment = get_object_or_404(Environment, id=environment_id)

            TestResult.objects.create(
                test_run=test_run,
                test_case_id=result['test_case_id'],
                environment=environment,
                status=result['status'],
                response_time=result.get('response_time'),
                response_status_code=result.get('response_status_code'),
                response_headers=result.get('response_headers', {}),
                response_body=result.get('response_body'),
                error_message=result.get('error_message', ''),
                extracted_params=result.get('extracted_params', {})
            )

        # Update test run
        failed_results = [r for r in results if r['status'] != 'passed']
        test_run.status = 'failed' if failed_results else 'completed'
        test_run.end_time = timezone.now()
        test_run.save()

        serializer = TestRunSerializer(test_run)
        return Response(serializer.data)


class TestRunViewSet(viewsets.ModelViewSet):
    queryset = TestRun.objects.all()
    serializer_class = TestRunSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        project_id = self.request.query_params.get('project', None)
        if project_id:
            return TestRun.objects.filter(project_id=project_id).order_by('-created_at')
        return TestRun.objects.all().order_by('-created_at')

    @action(detail=True, methods=['get'])
    def results(self, request, pk=None):
        test_run = self.get_object()
        results = TestResult.objects.filter(test_run=test_run)

        # 使用分页
        paginator = StandardResultsSetPagination()
        paginated_results = paginator.paginate_queryset(results, request)

        serializer = TestResultSerializer(paginated_results, many=True)
        return paginator.get_paginated_response(serializer.data)


class TestResultViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = TestResult.objects.all()
    serializer_class = TestResultSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        test_run_id = self.request.query_params.get('test_run', None)
        if test_run_id:
            return TestResult.objects.filter(test_run_id=test_run_id).order_by('-created_at')
        return TestResult.objects.all().order_by('-created_at')


class NotificationViewSet(viewsets.ModelViewSet):
    """通知 ViewSet"""
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        """获取当前用户的通知"""
        queryset = Notification.objects.filter(user=self.request.user).order_by('-created_at')
        is_read = self.request.query_params.get('is_read')
        notification_type = self.request.query_params.get('notification_type')
        if is_read is not None:
            queryset = queryset.filter(is_read=(is_read.lower() == 'true'))
        if notification_type:
            queryset = queryset.filter(notification_type=notification_type)
        return queryset

    def _push_sse(self):
        """操作完成后推送最新未读数给当前用户（内部辅助）"""
        try:
            unread = Notification.objects.filter(user=self.request.user, is_read=False).count()
            sse_push_notification(self.request.user.id, 'notification', {'unread_count': unread})
        except Exception:
            pass

    # -------- 覆写 destroy，推送 SSE --------
    def destroy(self, request, *args, **kwargs):
        response = super().destroy(request, *args, **kwargs)
        self._push_sse()
        return response

    @action(detail=False, methods=['get'])
    def unread_count(self, request):
        """获取未读通知数"""
        unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
        return Response({'unread_count': unread_count})

    @action(detail=False, methods=['get'])
    def unread_notifications(self, request):
        """获取未读通知列表"""
        notifications = Notification.objects.filter(user=request.user, is_read=False).order_by('-created_at')
        page = self.paginate_queryset(notifications)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(notifications, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """获取通知统计数据"""
        from django.utils import timezone as tz
        import datetime
        now = tz.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = today_start - datetime.timedelta(days=7)
        qs = Notification.objects.filter(user=request.user)
        return Response({
            'unread_count': qs.filter(is_read=False).count(),
            'today_count': qs.filter(created_at__gte=today_start).count(),
            'week_count': qs.filter(created_at__gte=week_start).count(),
            'total_count': qs.count(),
        })

    @action(detail=True, methods=['post'])
    def mark_as_read(self, request, pk=None):
        """标记通知为已读"""
        notification = self.get_object()
        if not notification.is_read:
            notification.is_read = True
            notification.read_at = timezone.now()
            notification.save(update_fields=['is_read', 'read_at'])
            self._push_sse()
        serializer = self.get_serializer(notification)
        return Response(serializer.data)

    @action(detail=False, methods=['post'])
    def mark_all_as_read(self, request):
        """标记所有通知为已读"""
        updated = Notification.objects.filter(user=request.user, is_read=False).update(
            is_read=True,
            read_at=timezone.now()
        )
        if updated:
            self._push_sse()
        return Response({'status': '所有通知已标记为已读'})

    @action(detail=False, methods=['post'])
    def mark_selected_read(self, request):
        """标记选中的通知为已读"""
        ids = request.data.get('ids', [])
        if not ids:
            return Response({'error': '未提供 id 列表'}, status=status.HTTP_400_BAD_REQUEST)
        updated = Notification.objects.filter(
            user=request.user, id__in=ids, is_read=False
        ).update(is_read=True, read_at=timezone.now())
        if updated:
            self._push_sse()
        return Response({'status': f'已标记 {updated} 条消息为已读'})

    @action(detail=False, methods=['delete'])
    def delete_read(self, request):
        """删除所有已读通知（前端调用 delete_read/）"""
        deleted, _ = Notification.objects.filter(user=request.user, is_read=True).delete()
        if deleted:
            self._push_sse()
        return Response({'status': f'已删除 {deleted} 条已读通知'}, status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['delete'])
    def delete_selected(self, request):
        """删除选中的通知"""
        ids = request.data.get('ids', [])
        if not ids:
            return Response({'error': '未提供 id 列表'}, status=status.HTTP_400_BAD_REQUEST)
        deleted, _ = Notification.objects.filter(user=request.user, id__in=ids).delete()
        if deleted:
            self._push_sse()
        return Response({'status': f'已删除 {deleted} 条消息'}, status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['delete'])
    def delete_notification(self, request, pk=None):
        """删除通知（旧接口保留兼容）"""
        notification = self.get_object()
        notification.delete()
        self._push_sse()
        return Response({'status': '通知已删除'}, status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['delete'])
    def delete_all_read(self, request):
        """删除所有已读通知（旧接口保留兼容）"""
        deleted, _ = Notification.objects.filter(user=request.user, is_read=True).delete()
        if deleted:
            self._push_sse()
        return Response({'status': '已删除所有已读通知'}, status=status.HTTP_204_NO_CONTENT)


# ==================== SSE 通知流接口 ====================
import json
import queue
import time
import threading

from django.contrib.auth.decorators import login_required
from django.http import StreamingHttpResponse
from django.views.decorators.http import require_GET

# 通知流注册表（按用户）：{ user_id: [queue, ...] }
_sse_subscribers: dict = {}
_sse_lock = threading.Lock()

# 任务监控流注册表（全局）：[queue, ...]
_task_monitor_subscribers: list = []
_task_monitor_lock = threading.Lock()


def _sse_register(user_id: int):
    """注册一个新的通知流订阅队列，返回该队列"""
    q = queue.Queue(maxsize=50)
    with _sse_lock:
        if user_id not in _sse_subscribers:
            _sse_subscribers[user_id] = []
        _sse_subscribers[user_id].append(q)
    return q


def _sse_unregister(user_id: int, q):
    """注销通知流订阅队列"""
    with _sse_lock:
        if user_id in _sse_subscribers:
            try:
                _sse_subscribers[user_id].remove(q)
            except ValueError:
                pass
            if not _sse_subscribers[user_id]:
                del _sse_subscribers[user_id]


def _task_monitor_register():
    """注册一个新的任务监控订阅队列，返回该队列"""
    q = queue.Queue(maxsize=50)
    with _task_monitor_lock:
        _task_monitor_subscribers.append(q)
    return q


def _task_monitor_unregister(q):
    """注销任务监控订阅队列"""
    with _task_monitor_lock:
        try:
            _task_monitor_subscribers.remove(q)
        except ValueError:
            pass


def sse_push_notification(user_id: int, event_type: str = 'notification', data: dict = None):
    """
    主动向指定用户的所有 SSE 连接推送消息。
    可在通知创建时调用：sse_push_notification(user.id, 'notification', {'unread_count': N})
    """
    if data is None:
        data = {}
    payload = f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
    with _sse_lock:
        queues = list(_sse_subscribers.get(user_id, []))
    for q in queues:
        try:
            q.put_nowait(payload)
        except queue.Full:
            pass  # 队列满则丢弃（客户端下线/积压）


import logging as _logging
import time as _time

_sse_logger = _logging.getLogger('test_manager.sse')


def _sse_event_generator(request, q, user_id: int):
    """
    SSE 消息生成器（兼容 Django runserver 同步 WSGI 模式）：
    - 连接后立即推送当前未读数（init 事件）
    - 使用非阻塞短 sleep 循环，每 0.5s 检查一次队列，避免线程长时间死锁
    - 每 20 秒发一次心跳注释，防止代理超时
    - 最长保持 110 秒后主动关闭（前端会自动重连）
    - 客户端断开后自动注销
    """
    heartbeat_interval = 20   # 秒
    max_duration = 110        # 最长连接时长（秒），前端会自动重连
    poll_interval = 0.5       # 非阻塞轮询间隔（秒）

    try:
        # 连接建立时立即推送当前未读数
        unread = Notification.objects.filter(user_id=user_id, is_read=False).count()
        yield f"event: init\ndata: {json.dumps({'unread_count': unread})}\n\n"

        start_time = _time.monotonic()
        last_heartbeat = start_time

        while True:
            now = _time.monotonic()

            # 超过最大连接时长，主动关闭（前端会自动重连）
            if now - start_time >= max_duration:
                yield ": timeout-reconnect\n\n"
                break

            # 非阻塞取消息
            try:
                msg = q.get_nowait()
                yield msg
                last_heartbeat = _time.monotonic()
                continue
            except Exception:
                pass  # 队列为空，继续

            # 发心跳
            if now - last_heartbeat >= heartbeat_interval:
                yield ": heartbeat\n\n"
                last_heartbeat = now

            _time.sleep(poll_interval)

    except GeneratorExit:
        pass  # 客户端正常断开
    except Exception as e:
        _sse_logger.error(f"SSE 生成器异常 user_id={user_id}: {e}", exc_info=True)
    finally:
        _sse_unregister(user_id, q)


def notification_sse_stream(request):
    """
    SSE 通知流端点：GET /api/notifications/stream/
    前端使用 EventSource 连接，服务端主动推送未读计数变化。
    兼容 Django runserver 同步 WSGI 模式。
    """
    # SSE 连接无法携带认证 cookie，采用 IP + session 检查
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Unauthorized'}, status=401)
    try:
        user_id = request.user.id
        q = _sse_register(user_id)

        response = StreamingHttpResponse(
            _sse_event_generator(request, q, user_id),
            content_type='text/event-stream; charset=utf-8'
        )
        # 关闭代理/浏览器缓存，确保流式传输
        response['Cache-Control'] = 'no-cache, no-store'
        response['X-Accel-Buffering'] = 'no'   # 关闭 Nginx 缓冲
        # 注意：不能设置 Connection 头（WSGI 禁止 hop-by-hop header）
        return response
    except Exception as e:
        _sse_logger.error(f"SSE 端点异常: {e}", exc_info=True)
        raise


# ==================== 定时任务监控 SSE 接口 ====================

def push_scheduled_task_update(event_type: str = 'task_update', data: dict = None):
    """
    推送定时任务状态更新给所有订阅者。
    不同于通知（按用户推送），任务监控是全局的，推送给所有连接。
    """
    if data is None:
        data = {}
    payload = f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
    with _task_monitor_lock:
        queues = list(_task_monitor_subscribers)
    for q in queues:
        try:
            q.put_nowait(payload)
        except queue.Full:
            pass  # 队列满则丢弃


def _task_monitor_event_generator(request, q):
    """任务监控 SSE 消息生成器"""
    import time as _time
    heartbeat_interval = 20
    max_duration = 110
    poll_interval = 0.5

    try:
        # 连接后立即推送当前状态
        from test_manager.model.schedule import ScheduledTask
        from django_celery_beat.models import PeriodicTask
        from test_manager.scheduler import TaskScheduler

        db_count = ScheduledTask.objects.filter(is_enabled=True).count()
        celery_count = PeriodicTask.objects.filter(enabled=True, name__startswith='scheduled_task_').count()
        beat_status = TaskScheduler.get_celery_beat_status()

        init_data = {
            'db_tasks_count': db_count,
            'celery_tasks_count': celery_count,
            'beat_status': beat_status['status'],
            'active_workers': beat_status.get('active_workers', []) or [],
        }
        yield f"event: init\ndata: {json.dumps(init_data)}\n\n"

        start_time = _time.monotonic()
        last_heartbeat = start_time

        while True:
            now = _time.monotonic()
            if now - start_time >= max_duration:
                yield ": timeout-reconnect\n\n"
                break

            # 非阻塞取消息
            try:
                msg = q.get_nowait()
                yield msg
                last_heartbeat = _time.monotonic()
                continue
            except Exception:
                pass

            if now - last_heartbeat >= heartbeat_interval:
                yield ": heartbeat\n\n"
                last_heartbeat = now

            _time.sleep(poll_interval)

    except GeneratorExit:
        pass
    except Exception as e:
        _sse_logger.error(f"任务监控 SSE 异常: {e}", exc_info=True)
    finally:
        _task_monitor_unregister(q)


def task_monitor_sse_stream(request):
    """
    任务监控 SSE 端点：GET /api/task-monitor/stream/
    前端使用 EventSource 连接，服务端主动推送任务状态变化。
    """
    # SSE 连接无法携带认证 cookie，采用 IP + session 检查
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Unauthorized'}, status=401)
    try:
        q = _task_monitor_register()

        response = StreamingHttpResponse(
            _task_monitor_event_generator(request, q),
            content_type='text/event-stream; charset=utf-8'
        )
        response['Cache-Control'] = 'no-cache, no-store'
        response['X-Accel-Buffering'] = 'no'
        return response
    except Exception as e:
        _sse_logger.error(f"任务监控 SSE 端点异常: {e}", exc_info=True)
        raise
