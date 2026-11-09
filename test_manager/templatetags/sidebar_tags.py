from django import template

from test_manager.navigation import build_sidebar

register = template.Library()


@register.inclusion_tag('test_manager/partials/sidebar_menu.html', takes_context=True)
def sidebar_menu(context):
    request = context['request']
    # 包含标签的上下文不继承 context processors（Django 的 RequestContext.new 会丢弃它们），
    # 因此 user 必须显式传入，否则 login_only 的「系统」分组对已登录用户也会被隐藏。
    return {
        'sidebar_sections': build_sidebar(request),
        'user': request.user,
    }
