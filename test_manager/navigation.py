from django.urls import reverse

SIDEBAR_SECTIONS = (
    {
        'id': 'overview',
        'label': '总览',
        'icon': 'bi-grid-1x2',
        'groups': (
            {
                'items': (
                    {'label': '仪表盘', 'icon': 'bi-speedometer2',
                     'url_name': 'dashboard', 'prefixes': ('/dashboard/',)},
                    {'label': '通知中心', 'icon': 'bi-bell',
                     'url_name': 'notification_center', 'prefixes': ('/notifications/',)},
                    {'label': '访客记录', 'icon': 'bi-person-lines-fill',
                     'url_name': 'visitor_log_list', 'prefixes': ('/visitor-logs/',)},
                ),
            },
        ),
    },
    {
        'id': 'assets',
        'label': '测试资产',
        'icon': 'bi-box-seam',
        'groups': (
            {
                'items': (
                    {'label': '项目', 'icon': 'bi-folder',
                     'url_name': 'project_list', 'prefixes': ('/projects/',)},
                    {'label': '环境', 'icon': 'bi-hdd-network',
                     'url_name': 'environment_list', 'prefixes': ('/environments/',)},
                    {'label': '用例分组', 'icon': 'bi-collection',
                     'url_name': 'test_case_group_list', 'prefixes': ('/test-case-groups/',)},
                    {'label': '套件分组', 'icon': 'bi-collection-play',
                     'url_name': 'test_suite_group_list', 'prefixes': ('/test-suite-groups/',)},
                    {'label': '测试人员', 'icon': 'bi-people',
                     'url_name': 'test_users_list', 'prefixes': ('/test-users/',)},
                ),
            },
        ),
    },
    {
        'id': 'execution',
        'label': '测试执行',
        'icon': 'bi-play-btn',
        'groups': (
            {
                'label': 'API',
                'tone': 'api',
                'items': (
                    {'label': '用例', 'icon': 'bi-braces',
                     'url_name': 'test_case_list', 'prefixes': ('/test-cases/',)},
                    {'label': '套件', 'icon': 'bi-collection',
                     'url_name': 'test_suite_list', 'prefixes': ('/test-suites/',)},
                    {'label': '运行', 'icon': 'bi-play-circle',
                     'url_name': 'test_run_list', 'prefixes': ('/test-runs/',)},
                ),
            },
            {
                'label': 'UI',
                'tone': 'ui',
                'items': (
                    {'label': '用例', 'icon': 'bi-window-desktop',
                     'url_name': 'ui_test_case_list', 'prefixes': ('/ui-test-cases/',)},
                    {'label': '套件', 'icon': 'bi-window-stack',
                     'url_name': 'ui_suite_list', 'prefixes': ('/ui-test-suites/',)},
                    {'label': '执行', 'icon': 'bi-display',
                     'url_name': 'ui_test_run_list', 'prefixes': ('/ui-test-runs/',)},
                ),
            },
        ),
    },
    {
        'id': 'reports_schedule',
        'label': '报告与调度',
        'icon': 'bi-calendar2-check',
        'groups': (
            {
                'items': (
                    {'label': '测试报告', 'icon': 'bi-file-earmark-bar-graph',
                     'url_name': 'test_report_list', 'prefixes': ('/reports/',)},
                    {'label': '定时任务', 'icon': 'bi-alarm',
                     'url_name': 'scheduled_task_list', 'prefixes': ('/scheduled-tasks/',)},
                    {'label': '任务监控', 'icon': 'bi-activity',
                     'url_name': 'task_monitor', 'prefixes': ('/debug/task-monitor/',)},
                    {'label': '队列管理', 'icon': 'bi-list-task',
                     'url_name': 'queue_monitor', 'prefixes': ('/debug/queue-monitor/',)},
                ),
            },
        ),
    },
    {
        'id': 'ai_tools',
        'label': 'AI 与工具',
        'icon': 'bi-stars',
        'groups': (
            {
                'items': (
                    {'label': 'AI 首页', 'icon': 'bi-robot',
                     'url_name': 'index', 'prefixes': ('/llm/index',)},
                    {'label': 'AI 项目', 'icon': 'bi-folder2-open',
                     'url_name': 'llm_project_list', 'prefixes': (
                         '/llm/llm_projects/',
                         '/llm/projects/',
                         '/llm/requirements/',
                         '/llm/cases/',
                     )},
                    {'label': 'MCP 管理', 'icon': 'bi-plug',
                     'url_name': 'mcp_server_list', 'prefixes': ('/llm/mcp/',)},
                    {'label': '技能库', 'icon': 'bi-puzzle',
                     'url_name': 'skill_list', 'prefixes': ('/llm/skills/',)},
                    {'label': '模型配置', 'icon': 'bi-cpu',
                     'url_name': 'llm_config_list', 'prefixes': ('/llm/configs/',)},
                    {'label': 'Mock 数据', 'icon': 'bi-clipboard-data',
                     'url_name': 'mock-data-list', 'prefixes': ('/mock-data-list/',)},
                    {'label': '辅助工具', 'icon': 'bi-tools',
                     'url_name': 'tools-list', 'prefixes': ('/tools-list/',)},
                    {'label': '数据库', 'icon': 'bi-server',
                     'url_name': 'con-db', 'prefixes': ('/con-db/',)},
                ),
            },
        ),
    },
    {
        'id': 'system',
        'label': '系统',
        'icon': 'bi-gear',
        'login_only': True,
        'groups': (
            {
                'items': (
                    {'label': '账户设置', 'icon': 'bi-person-circle',
                     'url_name': 'profile', 'prefixes': ('/profile/',)},
                    {'label': '修改密码', 'icon': 'bi-shield-lock',
                     'url_name': 'password_change', 'prefixes': ('/password-change/',)},
                    {'label': '邮件配置', 'icon': 'bi-envelope',
                     'url_name': 'email_config_list', 'prefixes': ('/email-config/',)},
                    {'label': '管理后台', 'icon': 'bi-box-arrow-up-right',
                     'url_name': 'admin:index', 'prefixes': ('/admin/',),
                     'target': '_blank'},
                ),
            },
        ),
    },
)


def build_sidebar(request):
    path = request.path
    sections = []
    for section in SIDEBAR_SECTIONS:
        groups = []
        section_active = False
        for group in section['groups']:
            items = []
            for item in group['items']:
                item_active = any(path.startswith(prefix) for prefix in item['prefixes'])
                section_active = section_active or item_active
                items.append({
                    **item,
                    'url': reverse(item['url_name']),
                    'active': item_active,
                    'target': item.get('target', ''),
                })
            groups.append({
                'label': group.get('label', ''),
                'tone': group.get('tone', ''),
                'items': items,
            })
        sections.append({
            **section,
            'groups': groups,
            'active': section_active,
            'collapse_id': f"sidebar-section-{section['id']}",
            'two_column': len(groups) > 1,
        })
    return sections
