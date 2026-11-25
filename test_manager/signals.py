import logging
import threading

from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.conf import settings
from django.db import connection, transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.template.loader import render_to_string
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)


def _send_welcome_email(user_id):
    """在后台线程中发送欢迎邮件，避免阻塞用户创建请求。"""
    from django.contrib.auth import get_user_model

    try:
        user = get_user_model().objects.get(pk=user_id)
        context = {
            'user': user,
            'app_name': settings.APP_NAME,
            'site_url': settings.SITE_URL if hasattr(settings, 'SITE_URL') else 'http://localhost:8000',
        }
        html_message = render_to_string('emails/welcome_email.html', context)
        plain_message = strip_tags(html_message)

        send_mail(
            subject=f'欢迎加入 {settings.APP_NAME}',
            message=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            html_message=html_message,
            fail_silently=True,
        )
    # aqg: top-level boundary — email failure must not break user creation
    except Exception:
        logger.exception("发送欢迎邮件失败")
    finally:
        connection.close()


@receiver(post_save, sender=User)
def send_welcome_email(sender, instance, created, **kwargs):
    """当新用户注册时异步发送欢迎邮件"""
    if created and instance.email:
        user_id = instance.pk
        transaction.on_commit(
            lambda: threading.Thread(
                target=_send_welcome_email, args=(user_id,), daemon=True,
            ).start()
        )
