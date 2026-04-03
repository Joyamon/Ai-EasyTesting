from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    ProjectViewSet, EnvironmentViewSet, TestCaseViewSet,
    TestSuiteViewSet, TestRunViewSet, TestResultViewSet, NotificationViewSet,
    notification_sse_stream, task_monitor_sse_stream,
)

router = DefaultRouter()
router.register(r'projects', ProjectViewSet)
router.register(r'environments', EnvironmentViewSet)
router.register(r'test-cases', TestCaseViewSet)
router.register(r'test-suites', TestSuiteViewSet)
router.register(r'test-runs', TestRunViewSet)
router.register(r'test-results', TestResultViewSet)
router.register(r'notifications', NotificationViewSet, basename='notification')
# router.register(r'ui-test-steps', UITestStepViewSet)
# router.register(r'ui-test-results', UITestResultViewSet)

urlpatterns = [
    # SSE 通知流必须放在 router.urls 之前，否则会被 DRF Router 的
    # notifications/ ViewSet 拦截，触发内容协商导致 406 Not Acceptable
    path('notifications/stream/', notification_sse_stream, name='notification-sse-stream'),
    # 任务监控 SSE 流
    path('task-monitor/stream/', task_monitor_sse_stream, name='task-monitor-sse-stream'),
    path('', include(router.urls)),
    path('auth/', include('rest_framework.urls')),
]

