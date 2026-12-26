"""Celery 应用：业务编排层的异步任务调度（开发默认 eager，生产连接 Redis）。"""
import os

from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aiqa.settings')

app = Celery('aiqa')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
