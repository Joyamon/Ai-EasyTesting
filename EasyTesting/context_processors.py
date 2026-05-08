from django.conf import settings


def app_version(request):
    """将 settings.VERSION 注入到所有模板上下文中。"""
    return {
        'version': getattr(settings, 'VERSION', ''),
    }
