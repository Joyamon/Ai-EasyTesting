from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from test_manager.model.models import Notification
from test_manager.views.common import paginate_queryset

STATUS_FILTERS = (
    ('', '全部'),
    ('unread', '未读'),
    ('read', '已读'),
)


@login_required
def notification_center(request):
    """通知中心：当前用户的通知列表，支持状态与类型筛选、分页"""
    notifications = Notification.objects.filter(user=request.user).order_by('-created_at', '-id')

    status = request.GET.get('status', '')
    if status == 'unread':
        notifications = notifications.filter(is_read=False)
    elif status == 'read':
        notifications = notifications.filter(is_read=True)
    else:
        status = ''

    valid_types = {value for value, _ in Notification.NOTIFICATION_TYPE_CHOICES}
    notification_type = request.GET.get('notification_type', '')
    if notification_type not in valid_types:
        notification_type = ''
    if notification_type:
        notifications = notifications.filter(notification_type=notification_type)

    page_obj = paginate_queryset(request, notifications, per_page=20)

    context = {
        'page_obj': page_obj,
        'status': status,
        'notification_type': notification_type,
        'status_filters': STATUS_FILTERS,
        'type_choices': Notification.NOTIFICATION_TYPE_CHOICES,
        'unread_count': Notification.objects.filter(
            user=request.user, is_read=False
        ).count(),
    }
    return render(request, 'test_manager/notification_center.html', context)
