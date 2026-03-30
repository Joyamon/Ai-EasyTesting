import logging
import threading
from django.utils import timezone
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger('test_manager.visitor')


def _save_visitor_log(user_id, ip_address, user_agent, path, method, referer, session_key, platform, browser_type):
    """在后台线程中写入访客日志，避免阻塞主请求线程。"""
    try:
        from .model.visitor import VisitorLog
        from django.contrib.auth import get_user_model

        User = get_user_model()
        user = User.objects.filter(pk=user_id).first() if user_id else None

        VisitorLog.objects.create(
            user=user,
            ip_address=ip_address,
            user_agent=user_agent,
            path=path,
            method=method,
            referer=referer,
            session_key=session_key,
            platform=platform,
            browser_type=browser_type,
        )
    except Exception as e:
        logger.error(f"后台线程记录访客信息失败: {str(e)}")


class VisitorTrackingMiddleware(MiddlewareMixin):
    """
    访客追踪中间件
    记录所有 HTTP 请求的访客信息（IP、时间、路径等）。
    写入操作在后台线程中异步执行，不阻塞主请求线程。
    """

    # 排除不需要记录的路径
    EXCLUDED_PATHS = [
        '/static/',
        '/media/',
        '/favicon.ico',
        '/admin/jsi18n/',
    ]

    def process_request(self, request):
        """处理请求，异步记录访客信息"""
        try:
            if self._should_exclude_path(request.path):
                return None

            ip_address = self._get_client_ip(request)
            user_agent = request.META.get('HTTP_USER_AGENT', '')[:500]
            path = request.path
            method = request.method
            referer = request.META.get('HTTP_REFERER', '')[:500]
            platform = request.META.get('HTTP_SEC_CH_UA_PLATFORM', '')
            browser = request.META.get('HTTP_SEC_CH_UA', '')
            session_key = request.session.session_key or ''
            user_id = request.user.id if request.user.is_authenticated else None

            # 使用守护线程异步写入，不阻塞响应
            t = threading.Thread(
                target=_save_visitor_log,
                args=(user_id, ip_address, user_agent, path, method, referer, session_key, platform, browser),
                daemon=True,
            )
            t.start()

            logger.info(f"访客记录（异步）: {ip_address} - {method} {path}")

        except Exception as e:
            logger.error(f"记录访客信息失败: {str(e)}")

        return None

    def _get_client_ip(self, request):
        """获取客户端真实 IP 地址"""
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0].strip()
        else:
            ip = request.META.get('REMOTE_ADDR', '')
        return ip

    def _should_exclude_path(self, path):
        """判断是否应该排除此路径"""
        return any(path.startswith(excluded) for excluded in self.EXCLUDED_PATHS)

