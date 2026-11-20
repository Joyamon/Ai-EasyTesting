"""隐私政策、使用条款与帮助说明页。"""

from django.shortcuts import render


def privacy_policy(request):
    return render(request, 'info/privacy.html')


def terms_of_service(request):
    return render(request, 'info/terms.html')


def help_page(request):
    return render(request, 'info/help.html')
