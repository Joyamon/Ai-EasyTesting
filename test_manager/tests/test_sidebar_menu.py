from django.contrib.auth.models import AnonymousUser, User
from django.template import RequestContext, Template
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import reverse

from test_manager.navigation import SIDEBAR_SECTIONS, build_sidebar


def sidebar_for(path):
    return build_sidebar(RequestFactory().get(path))


def section_by_id(sections, section_id):
    return next(section for section in sections if section['id'] == section_id)


def item_by_url_name(sections, url_name):
    for section in sections:
        for group in section['groups']:
            for item in group['items']:
                if item['url_name'] == url_name:
                    return item
    raise AssertionError(f'{url_name} 不在侧边栏配置中')


class SidebarConfigTests(TestCase):
    def test_section_order_and_labels(self):
        labels = [section['label'] for section in sidebar_for('/dashboard/')]
        self.assertEqual(
            labels,
            ['总览', '测试资产', '测试执行', '报告与调度', 'AI 与工具', '系统'],
        )

    def test_all_urls_reverse_and_match_declared_prefixes(self):
        for section in SIDEBAR_SECTIONS:
            for group in section['groups']:
                for item in group['items']:
                    url = reverse(item['url_name'])
                    matched = any(url.startswith(prefix) for prefix in item['prefixes'])
                    self.assertTrue(
                        matched,
                        f"{item['label']} 的前缀 {item['prefixes']} 与 {url} 不匹配",
                    )

    def test_prefixes_do_not_overlap(self):
        entries = [
            (item['label'], item['prefixes'])
            for section in SIDEBAR_SECTIONS
            for group in section['groups']
            for item in group['items']
        ]
        for index, (label, prefixes) in enumerate(entries):
            for other_label, other_prefixes in entries[index + 1:]:
                for prefix in prefixes:
                    for other_prefix in other_prefixes:
                        self.assertFalse(
                            prefix.startswith(other_prefix) or other_prefix.startswith(prefix),
                            f'{label} {prefix} 与 {other_label} {other_prefix} 前缀重叠',
                        )


class SidebarActiveTests(TestCase):
    def test_api_run_page_activates_execution_section(self):
        sections = sidebar_for('/test-runs/123/')
        self.assertTrue(section_by_id(sections, 'execution')['active'])
        self.assertTrue(item_by_url_name(sections, 'test_run_list')['active'])
        self.assertFalse(item_by_url_name(sections, 'ui_test_run_list')['active'])

    def test_ui_suite_page_only_activates_ui_suite(self):
        sections = sidebar_for('/ui-test-suites/')
        self.assertTrue(section_by_id(sections, 'execution')['active'])
        self.assertTrue(item_by_url_name(sections, 'ui_suite_list')['active'])
        for name in ('test_case_list', 'test_suite_list', 'test_run_list'):
            self.assertFalse(item_by_url_name(sections, name)['active'], name)

    def test_email_config_activates_system_section(self):
        sections = sidebar_for('/email-config/')
        self.assertTrue(section_by_id(sections, 'system')['active'])
        self.assertTrue(item_by_url_name(sections, 'email_config_list')['active'])

    def test_debug_monitors_activate_schedule_section(self):
        for path in ('/debug/task-monitor/', '/debug/queue-monitor/'):
            sections = sidebar_for(path)
            self.assertTrue(
                section_by_id(sections, 'reports_schedule')['active'],
                path,
            )

    def test_admin_entry_opens_new_tab(self):
        sections = sidebar_for('/dashboard/')
        item = item_by_url_name(sections, 'admin:index')
        self.assertEqual(item['url'], '/admin/')
        self.assertEqual(item['target'], '_blank')

    def test_llm_subpages_activate_ai_tools_section(self):
        for path in (
            '/llm/requirements/1/',
            '/llm/requirements/1/edit/',
            '/llm/cases/1/edit/',
            '/llm/projects/1/requirements/create/',
        ):
            sections = sidebar_for(path)
            self.assertTrue(section_by_id(sections, 'ai_tools')['active'], path)
            self.assertTrue(item_by_url_name(sections, 'llm_project_list')['active'], path)


class SidebarPartialRenderTests(TestCase):
    def render_partial(self, path, user):
        request = RequestFactory().get(path)
        request.user = user
        return render_to_string(
            'test_manager/partials/sidebar_menu.html',
            {'sidebar_sections': build_sidebar(request)},
            request=request,
        )

    def test_anonymous_user_sees_no_system_section(self):
        html = self.render_partial('/dashboard/', AnonymousUser())
        self.assertNotIn('sidebar-section-system', html)

    def test_logged_in_user_sees_system_section(self):
        user = User.objects.create_user(username='sidebar-partial', password='pass12345')
        html = self.render_partial('/dashboard/', user)
        self.assertIn('sidebar-section-system', html)


class SidebarInclusionTagTests(TestCase):
    """覆盖真实用法：base.html 里 {% sidebar_menu %} 渲染，而非直接渲染局部模板。"""

    def render_tag(self, path, user):
        request = RequestFactory().get(path)
        request.user = user
        template = Template('{% load sidebar_tags %}{% sidebar_menu %}')
        return template.render(RequestContext(request))

    def test_anonymous_user_sees_no_system_section_via_tag(self):
        html = self.render_tag('/dashboard/', AnonymousUser())
        self.assertNotIn('sidebar-section-system', html)

    def test_logged_in_user_sees_system_section_via_tag(self):
        user = User.objects.create_user(username='sidebar-tag', password='pass12345')
        html = self.render_tag('/dashboard/', user)
        self.assertIn('sidebar-section-system', html)


class SidebarPageRenderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='sidebar-page', password='pass12345')
        self.client.force_login(self.user)

    def test_dashboard_only_overview_expanded(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        self.assertIn('class="collapse show" id="sidebar-section-overview"', html)
        self.assertIn('class="collapse" id="sidebar-section-execution"', html)

    def test_test_runs_page_expands_execution_with_two_columns(self):
        html = self.client.get('/test-runs/').content.decode()
        self.assertIn('class="collapse show" id="sidebar-section-execution"', html)
        self.assertIn('class="collapse" id="sidebar-section-overview"', html)
        self.assertIn('sidebar-subgroup-label tone-api', html)
        self.assertIn('sidebar-subgroup-label tone-ui', html)
        self.assertIn('class="nav-link active" href="/test-runs/"', html)
        api_block = html.split('sidebar-subgroup-label tone-api', 1)[1].split('sidebar-subgroup-label tone-ui', 1)[0]
        ui_block = html.split('sidebar-subgroup-label tone-ui', 1)[1]
        self.assertIn('href="/test-runs/"', api_block)
        self.assertIn('href="/ui-test-runs/"', ui_block)

    def test_admin_link_has_noopener(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        self.assertIn('href="/admin/" target="_blank" rel="noopener"', html)

    def test_legacy_markers_removed(self):
        for url in (reverse('dashboard'), '/test-runs/'):
            html = self.client.get(url).content.decode()
            self.assertNotIn('id="verview"', html)
            self.assertNotIn('sidebar-divider', html)

    def test_six_sections_rendered(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        self.assertEqual(html.count('btn btn-toggle'), 6)
