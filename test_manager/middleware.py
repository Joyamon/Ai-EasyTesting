import logging
import queue
import re
import threading
from django.utils import timezone
from django.utils.deprecation import MiddlewareMixin
from django.core.cache import cache

logger = logging.getLogger('test_manager.visitor')

# 高频请求黑名单：这些前缀下的请求不做访客记录（减少噪音）
_NOTRACK_PREFIXES = (
    '/api/notifications/stream',   # SSE 长连接本身不需记录
    '/api/notifications/unread_count',  # 原轮询接口
)


def _save_visitor_log(user_id, ip_address, user_agent, path, method, referer, session_key, platform, browser_type):
    """在后台线程中写入访客日志，避免阻塞主请求线程。"""
    from django.db import connection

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
    finally:
        # 线程结束时释放连接，避免连接泄漏
        connection.close()


# 单消费者队列：避免每个请求都新建线程，同时限制积压上限
_visitor_queue: "queue.Queue" = queue.Queue(maxsize=1000)
_visitor_worker_lock = threading.Lock()
_visitor_worker_started = False


def _visitor_worker():
    while True:
        args = _visitor_queue.get()
        try:
            _save_visitor_log(*args)
        finally:
            _visitor_queue.task_done()


def _enqueue_visitor_log(*args):
    global _visitor_worker_started
    if not _visitor_worker_started:
        with _visitor_worker_lock:
            if not _visitor_worker_started:
                threading.Thread(
                    target=_visitor_worker, name='visitor-log', daemon=True,
                ).start()
                _visitor_worker_started = True

    try:
        _visitor_queue.put_nowait(args)
    except queue.Full:
        logger.warning("访客日志队列已满，丢弃一条记录")


def _parse_user_agent(user_agent):
    """从 User-Agent 字符串中解析操作系统和浏览器信息"""
    if not user_agent:
        return 'Unknown', 'Unknown'

    ua = user_agent.lower()

    # --- 解析操作系统 ---
    if 'windows nt 10' in ua or 'windows nt 6.4' in ua:
        os_name = 'Windows 10'
    elif 'windows nt 6.3' in ua:
        os_name = 'Windows 8.1'
    elif 'windows nt 6.2' in ua:
        os_name = 'Windows 8'
    elif 'windows nt 6.1' in ua:
        os_name = 'Windows 7'
    elif 'windows nt 6.0' in ua:
        os_name = 'Windows Vista'
    elif 'windows nt 5' in ua:
        os_name = 'Windows XP'
    elif 'windows' in ua:
        os_name = 'Windows'
    elif 'mac os x' in ua or 'macintosh' in ua:
        os_name = 'MacOS'
    elif 'android' in ua:
        os_name = 'Android'
    elif 'iphone' in ua or 'ipad' in ua or 'ipod' in ua:
        os_name = 'iOS'
    elif 'linux' in ua:
        os_name = 'Linux'
    elif 'cros' in ua:
        os_name = 'ChromeOS'
    else:
        os_name = 'Unknown'

    # --- 解析浏览器 ---
    if 'edg/' in ua or 'edge/' in ua:
        browser_name = 'Edge'
    elif 'opr/' in ua or 'opera' in ua:
        browser_name = 'Opera'
    elif 'chrome/' in ua and 'safari/' in ua:
        browser_name = 'Chrome'
    elif 'firefox/' in ua and 'gecko/' in ua:
        browser_name = 'Firefox'
    elif 'safari/' in ua and 'applewebkit' in ua:
        browser_name = 'Safari'
    elif 'msie' in ua or 'trident' in ua:
        browser_name = 'IE'
    else:
        browser_name = 'Unknown'

    return os_name, browser_name


class VisitorTrackingMiddleware(MiddlewareMixin):
    """
    访客追踪中间件
    记录所有 HTTP 请求的访客信息（IP、时间、路径等）。
    写入操作在后台线程中异步执行，不阻塞主请求线程。

    优化点：
    - 同一 IP + Session + Path 在 DEDUP_SECONDS 秒内只写一次，避免高频刷新产生大量重复记录
    - SSE 流、unread_count 等高频静态路径直接跳过，不计入访客日志
    """

    DEDUP_SECONDS = 5   # 同 IP+Session+Path 的去重窗口（秒）

    # 排除不需要记录的路径前缀
    EXCLUDED_PATHS = [
        '/static/',
        '/media/',
        '/favicon.ico',
        '/admin/jsi18n/',
    ]

    def process_request(self, request):
        """处理请求，异步记录访客信息"""
        try:
            path = request.path

            # 1. 路径排除（静态资源等）
            if self._should_exclude_path(path):
                return None

            # 2. 高频噪音路径排除（SSE 连接、通知轮询等）
            if any(path.startswith(p) for p in _NOTRACK_PREFIXES):
                return None

            ip_address = self._get_client_ip(request)
            session_key = request.session.session_key or ''
            method = request.method

            # 3. 去重检查：同 IP + Session + Path 在窗口期内只记录一次
            # GET 请求做去重，写操作（POST/PUT/DELETE）总是记录（有操作意义）
            if method == 'GET':
                dedup_key = f'visitor_dedup_{ip_address}_{session_key}_{path}'
                if cache.get(dedup_key):
                    return None  # 窗口期内已记录，跳过
                # 标记本次已记录，DEDUP_SECONDS 内不再重复写入
                cache.set(dedup_key, 1, self.DEDUP_SECONDS)

            user_agent = request.META.get('HTTP_USER_AGENT', '')[:500]
            referer = request.META.get('HTTP_REFERER', '')[:500]
            # 优先使用 Sec-CH-UA-* 客户端提示头，不可用时回退到 User-Agent 解析
            platform = request.META.get('HTTP_SEC_CH_UA_PLATFORM', '')
            browser = request.META.get('HTTP_SEC_CH_UA', '')
            if not platform or not browser:
                parsed_os, parsed_browser = _parse_user_agent(user_agent)
                if not platform:
                    platform = parsed_os
                if not browser:
                    browser = parsed_browser
            user_id = request.user.id if request.user.is_authenticated else None

            # 交给单消费者队列异步写入，不阻塞响应，也不会每请求新建线程
            _enqueue_visitor_log(
                user_id, ip_address, user_agent, path, method, referer,
                session_key, platform, browser,
            )

            logger.debug(f"访客记录（异步）: {ip_address} - {method} {path}")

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


