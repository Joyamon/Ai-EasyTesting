"""访客记录模块回归测试：UA 解析、写入归一化、统计聚合、列表与清理。"""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch

from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.db import connection
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from test_manager.middleware import VisitorTrackingMiddleware
from test_manager.model.visitor import VisitorLog
from test_manager.utils.user_agent import (
    detect_browser,
    detect_platform,
    normalize_browser,
    normalize_platform,
)

EDGE_UA = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0'
)
CHROME_UA = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36'
)
SAFARI_UA = (
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 '
    '(KHTML, like Gecko) Version/17.0 Safari/605.1.15'
)
FIREFOX_UA = (
    'Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0'
)
EDGE_HINTS = '"Chromium";v="130", "Microsoft Edge";v="130"'
CHROME_HINTS = '"Not_A Brand";v="8", "Chromium";v="130", "Google Chrome";v="130"'


class UserAgentDetectionTests(SimpleTestCase):
    def test_edge_user_agent_is_not_chrome(self):
        self.assertEqual(detect_browser(EDGE_UA), 'Edge')

    def test_chrome_user_agent(self):
        self.assertEqual(detect_browser(CHROME_UA), 'Chrome')

    def test_safari_user_agent(self):
        self.assertEqual(detect_browser(SAFARI_UA), 'Safari')

    def test_firefox_user_agent(self):
        self.assertEqual(detect_browser(FIREFOX_UA), 'Firefox')

    def test_client_hints_take_precedence(self):
        self.assertEqual(detect_browser('', EDGE_HINTS), 'Edge')
        self.assertEqual(detect_browser('', CHROME_HINTS), 'Chrome')

    def test_unknown_browser(self):
        self.assertEqual(detect_browser(''), 'Unknown')

    def test_platform_from_user_agent(self):
        self.assertEqual(detect_platform(EDGE_UA), 'Windows')
        self.assertEqual(detect_platform(SAFARI_UA), 'MacOS')
        self.assertEqual(detect_platform(FIREFOX_UA), 'Linux')

    def test_platform_from_client_hints(self):
        self.assertEqual(detect_platform('', 'Chrome OS'), 'ChromeOS')
        self.assertEqual(detect_platform('', 'macOS'), 'MacOS')
        self.assertEqual(detect_platform('', '"Windows"'), 'Windows')

    def test_normalize_keeps_canonical_labels(self):
        self.assertEqual(normalize_browser('Edge'), 'Edge')
        self.assertEqual(normalize_browser('chrome'), 'Chrome')
        self.assertEqual(normalize_platform('ChromeOS'), 'ChromeOS')
        self.assertEqual(normalize_platform('iOS'), 'iOS')

    def test_normalize_accepts_legacy_storage(self):
        self.assertEqual(normalize_browser(EDGE_UA), 'Edge')
        self.assertEqual(normalize_browser(EDGE_HINTS), 'Edge')
        self.assertEqual(normalize_platform('Windows 10'), 'Windows')
        self.assertEqual(normalize_platform('"Windows"'), 'Windows')


class VisitorLogLabelTests(SimpleTestCase):
    def test_browser_property_normalizes_stored_value(self):
        self.assertEqual(VisitorLog(browser_type=EDGE_UA).browser, 'Edge')
        self.assertEqual(VisitorLog(browser_type=EDGE_HINTS).browser, 'Edge')
        self.assertEqual(VisitorLog(browser_type='Chrome').browser, 'Chrome')
        self.assertEqual(VisitorLog(browser_type='').browser, 'Unknown')

    def test_os_property_normalizes_stored_value(self):
        self.assertEqual(VisitorLog(platform='Windows 10').os, 'Windows')
        self.assertEqual(VisitorLog(platform='"Windows"').os, 'Windows')
        self.assertEqual(VisitorLog(platform='ChromeOS').os, 'ChromeOS')
        self.assertEqual(VisitorLog(platform='').os, 'Unknown')


class VisitorMiddlewareNormalizationTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_enqueues_canonical_labels_instead_of_raw_headers(self):
        request = RequestFactory().get('/visitor-log-normalize-test/')
        request.user = AnonymousUser()
        request.session = SimpleNamespace(session_key='sess-normalize')
        request.META['HTTP_USER_AGENT'] = EDGE_UA
        request.META['HTTP_SEC_CH_UA'] = EDGE_HINTS
        request.META['HTTP_SEC_CH_UA_PLATFORM'] = '"Windows"'

        with patch('test_manager.middleware._enqueue_visitor_log') as enqueue:
            VisitorTrackingMiddleware(lambda r: None).process_request(request)

        enqueue.assert_called_once()
        args = enqueue.call_args.args
        self.assertEqual(args[7], 'Windows')
        self.assertEqual(args[8], 'Edge')


class VisitorStatsEndpointTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('visitor-admin', password='pass-12345')
        self.client.force_login(self.user)

    def _log(self, **kwargs):
        defaults = {
            'ip_address': '10.0.0.1',
            'path': '/dashboard/',
            'method': 'GET',
            'browser_type': 'Chrome',
            'platform': 'Windows',
        }
        defaults.update(kwargs)
        return VisitorLog.objects.create(**defaults)

    def _stats(self):
        response = self.client.get(reverse('visitor_log_stats'), {'days': 7})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_browser_and_platform_counts_are_grouped(self):
        self._log()
        self._log()
        self._log(browser_type=CHROME_UA, platform='Windows 10')
        self._log(browser_type=EDGE_HINTS, platform='"Windows"')
        self._log(browser_type=FIREFOX_UA, platform='Linux')

        payload = self._stats()

        browsers = {item['browser']: item['count'] for item in payload['browser_stats']}
        self.assertEqual(browsers, {'Chrome': 3, 'Edge': 1, 'Firefox': 1})
        systems = {item['os']: item['count'] for item in payload['os_stats']}
        self.assertEqual(systems, {'Windows': 4, 'Linux': 1})

    def test_statistics_do_not_evaluate_per_row_properties(self):
        self._log()
        failure = AssertionError('统计接口不应逐行访问模型属性')
        with patch.object(VisitorLog, 'browser', new_callable=PropertyMock, side_effect=failure), \
                patch.object(VisitorLog, 'os', new_callable=PropertyMock, side_effect=failure):
            payload = self._stats()

        self.assertIn('browser_stats', payload)

    def test_query_count_is_independent_of_row_count(self):
        self._log()
        with CaptureQueriesContext(connection) as first:
            self._stats()

        VisitorLog.objects.bulk_create([
            VisitorLog(
                ip_address=f'10.1.0.{index % 250}',
                path=f'/bulk/{index}/',
                method='GET',
                browser_type='Chrome',
                platform='Windows',
            )
            for index in range(200)
        ])

        with CaptureQueriesContext(connection) as second:
            self._stats()

        self.assertEqual(len(first.captured_queries), len(second.captured_queries))

    def test_daily_trend_only_includes_window(self):
        self._log()
        old = self._log()
        VisitorLog.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=10),
        )

        payload = self._stats()

        self.assertEqual(sum(item['count'] for item in payload['daily_stats']), 1)


class VisitorListViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('visitor-viewer', password='pass-12345')
        self.other = User.objects.create_user('other-user', password='pass-12345')
        self.client.force_login(self.user)

    def _log(self, **kwargs):
        defaults = {
            'ip_address': '1.1.1.1',
            'path': '/dashboard/',
            'method': 'GET',
            'browser_type': 'Chrome',
            'platform': 'Windows',
        }
        defaults.update(kwargs)
        return VisitorLog.objects.create(**defaults)

    def test_filtered_statistics_are_consistent(self):
        self._log(user=self.other)
        self._log()
        self._log(ip_address='2.2.2.2')

        response = self.client.get(reverse('visitor_log_list'), {'ip': '1.1.1.1'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_visits'], 2)
        self.assertEqual(response.context['unique_ips'], 1)
        self.assertEqual(response.context['authenticated_visits'], 1)

    def test_page_uses_local_chart_bundle_only(self):
        response = self.client.get(reverse('visitor_log_list'))

        self.assertContains(response, 'js/chart.min.js')
        self.assertNotContains(response, 'cdn.jsdelivr.net/npm/chart.js')


class VisitorClearTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('visitor-cleaner', password='pass-12345')
        self.client.force_login(self.user)

    def _log(self, created_at=None):
        log = VisitorLog.objects.create(
            ip_address='3.3.3.3', path='/old/', method='GET',
            browser_type='Chrome', platform='Windows',
        )
        if created_at:
            VisitorLog.objects.filter(pk=log.pk).update(created_at=created_at)
        return log

    def test_clear_deletes_only_records_older_than_window(self):
        old = self._log(created_at=timezone.now() - timedelta(days=40))
        recent = self._log()

        response = self.client.post(reverse('visitor_log_clear'), {'days': 30})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['deleted_count'], 1)
        self.assertFalse(VisitorLog.objects.filter(pk=old.pk).exists())
        self.assertTrue(VisitorLog.objects.filter(pk=recent.pk).exists())
