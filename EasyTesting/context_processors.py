from django.conf import settings


def app_context(request):
    """将 settings.APP_NAME / settings.VERSION 注入到所有模板上下文中。"""
    return {
        'app_name': getattr(settings, 'APP_NAME', 'EasyTesting'),
        'version': getattr(settings, 'VERSION', ''),
    }
