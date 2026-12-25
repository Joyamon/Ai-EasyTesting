from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase
from django.urls import reverse

from test_manager.model.models import Notification
from test_manager.navigation import build_sidebar

NOTIFICATION_JS = Path(settings.BASE_DIR) / 'static' / 'js' / 'notifications-realtime.js'


def create_notification(user, title, *, is_read=False, notification_type='system',
                        related_url=None):
    return Notification.objects.create(
        user=user,
        title=title,
        message=f'{title} 的正文内容',
        notification_type=notification_type,
        is_read=is_read,
        related_url=related_url,
    )


class NotificationCenterViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='notify-user', password='pass12345')
        self.other = User.objects.create_user(username='notify-other', password='pass12345')
        self.client.force_login(self.user)

    def _get(self, **params):
        return self.client.get(reverse('notification_center'), params)

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(reverse('notification_center'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_lists_only_current_user_notifications(self):
        create_notification(self.user, '我的通知')
        create_notification(self.other, '别人的通知')

        response = self._get()

        self.assertContains(response, '我的通知')
        self.assertNotContains(response, '别人的通知')

    def test_default_order_is_newest_first(self):
        create_notification(self.user, '较早通知')
        create_notification(self.user, '较新通知')

        page_obj = self._get().context['page_obj']

        self.assertEqual(
            [n.title for n in page_obj.object_list],
            ['较新通知', '较早通知'],
        )

    def test_status_unread_filter(self):
        create_notification(self.user, '未读通知')
        create_notification(self.user, '已读通知', is_read=True)

        page_obj = self._get(status='unread').context['page_obj']

        self.assertEqual([n.title for n in page_obj.object_list], ['未读通知'])

    def test_status_read_filter(self):
        create_notification(self.user, '未读通知')
        create_notification(self.user, '已读通知', is_read=True)

        page_obj = self._get(status='read').context['page_obj']

        self.assertEqual([n.title for n in page_obj.object_list], ['已读通知'])

    def test_type_filter(self):
        create_notification(self.user, '任务通知', notification_type='task')
        create_notification(self.user, '系统通知', notification_type='system')

        page_obj = self._get(notification_type='task').context['page_obj']

        self.assertEqual([n.title for n in page_obj.object_list], ['任务通知'])

    def test_invalid_filters_fall_back_to_all(self):
        create_notification(self.user, '任务通知', notification_type='task')
        create_notification(self.user, '系统通知', notification_type='system')

        response = self._get(status='bogus', notification_type='bogus')
        page_obj = response.context['page_obj']

        self.assertEqual(page_obj.paginator.count, 2)
        self.assertEqual(response.context['status'], '')
        self.assertEqual(response.context['notification_type'], '')

    def test_pagination_defaults_to_twenty(self):
        for index in range(25):
            create_notification(self.user, f'通知-{index}')

        page_obj = self._get().context['page_obj']

        self.assertEqual(page_obj.paginator.per_page, 20)
        self.assertEqual(len(page_obj.object_list), 20)
        self.assertEqual(page_obj.paginator.num_pages, 2)

    def test_per_page_query_param(self):
        for index in range(8):
            create_notification(self.user, f'通知-{index}')

        page_obj = self._get(per_page=5).context['page_obj']

        self.assertEqual(page_obj.paginator.per_page, 5)
        self.assertEqual(len(page_obj.object_list), 5)

    def test_empty_state(self):
        self.assertContains(self._get(), '暂无通知')

    def test_related_url_link_only_when_present(self):
        create_notification(self.user, '带链接通知', related_url='/test-runs/1/')
        response = self._get()
        self.assertContains(response, '查看相关页面')
        self.assertContains(response, '/test-runs/1/')

        Notification.objects.all().delete()
        create_notification(self.user, '无链接通知')
        self.assertNotContains(self._get(), '查看相关页面')

    def test_message_is_escaped(self):
        create_notification(self.user, '<script>alert(1)</script>')

        response = self._get()

        self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')

    def test_sidebar_activates_notification_center(self):
        sections = build_sidebar(RequestFactory().get('/notifications/'))

        overview = next(s for s in sections if s['id'] == 'overview')
        item = next(
            item
            for group in overview['groups']
            for item in group['items']
            if item['url_name'] == 'notification_center'
        )

        self.assertTrue(overview['active'])
        self.assertTrue(item['active'])


class NotificationApiContractTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='notify-api', password='pass12345')
        self.client.force_login(self.user)

    def test_mark_as_read_keeps_notification(self):
        notification = create_notification(self.user, '待读通知')

        response = self.client.post(
            f'/api/notifications/{notification.id}/mark_as_read/'
        )

        self.assertEqual(response.status_code, 200)
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)
        self.assertIsNotNone(notification.read_at)

    def test_delete_read_removes_only_read(self):
        read_one = create_notification(self.user, '已读通知', is_read=True)
        unread_one = create_notification(self.user, '未读通知')

        response = self.client.delete('/api/notifications/delete_read/')

        self.assertEqual(response.status_code, 204)
        self.assertFalse(Notification.objects.filter(pk=read_one.pk).exists())
        self.assertTrue(Notification.objects.filter(pk=unread_one.pk).exists())


class NotificationDropdownUnreadOnlyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='notify-bell', password='pass12345')
        self.client.force_login(self.user)

    def test_dropdown_loads_only_unread_notifications(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        source = NOTIFICATION_JS.read_text(encoding='utf-8')

        self.assertIn('js/notifications-realtime.js', html)
        self.assertIn('/unread_notifications/?page_size=10', source)

    def test_dropdown_drops_delete_read_action(self):
        html = self.client.get(reverse('dashboard')).content.decode()

        self.assertNotIn('delete-all-read', html)

    def test_dropdown_item_click_opens_notification_center(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        source = NOTIFICATION_JS.read_text(encoding='utf-8')

        self.assertIn("window.NOTIFICATION_CENTER_URL = '/notifications/'", html)
        self.assertRegex(source, r"this\.centerUrl\s*=\s*window\.NOTIFICATION_CENTER_URL\s*\|\|\s*'/notifications/'")
        self.assertIn('window.location.href = this.centerUrl', source)
