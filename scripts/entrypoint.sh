#!/bin/bash
# ============================================================
# EasyTesting Entrypoint - 运行时初始化 + 启动传入命令
# RUN_INIT=1（默认）时执行迁移/静态收集/可选超管创建；
# web 容器负责初始化，celery 容器应设置 RUN_INIT=0。
# 传入命令则直接 exec（celery worker/beat），否则启动 Gunicorn。
# ============================================================
set -e

RUN_INIT="${RUN_INIT:-1}"

echo "========================================"
echo " EasyTesting 容器启动中..."
echo "========================================"

if [ "$RUN_INIT" = "1" ]; then
    # 执行数据库迁移
    echo "[1/3] 执行数据库迁移..."
    python manage.py migrate --noinput

    # 收集静态文件
    echo "[2/3] 收集静态文件..."
    python manage.py collectstatic --noinput --clear 2>/dev/null || python manage.py collectstatic --noinput

    # 仅在显式配置了 DJANGO_SUPERUSER_* 时创建管理员
    echo "[*] 检查超级管理员..."
    if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
        python manage.py shell -c "
import os
from django.contrib.auth import get_user_model
User = get_user_model()
username = os.environ['DJANGO_SUPERUSER_USERNAME']
if User.objects.filter(username=username).exists():
    print('  超级管理员已存在，跳过创建: ' + username)
else:
    User.objects.create_superuser(
        username,
        os.environ.get('DJANGO_SUPERUSER_EMAIL', ''),
        os.environ['DJANGO_SUPERUSER_PASSWORD'],
    )
    print('  超级管理员已创建: ' + username)
"
    else
        echo "  未配置 DJANGO_SUPERUSER_USERNAME/PASSWORD，跳过创建"
    fi
else
    echo "[*] RUN_INIT=0，跳过初始化步骤"
fi

# 有传入命令（如 celery）则直接执行，否则启动 Gunicorn
if [ "$#" -gt 0 ]; then
    echo "[3/3] 启动: $*"
    echo "========================================"
    exec "$@"
fi

echo "[3/3] 启动 Gunicorn 服务..."
echo "       Workers: ${GUNICORN_WORKERS:-4}"
echo "       Timeout: ${GUNICORN_TIMEOUT:-120}"
echo "       Port:    8000"
echo "========================================"

exec gunicorn EasyTesting.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers ${GUNICORN_WORKERS:-4} \
    --timeout ${GUNICORN_TIMEOUT:-120} \
    --max-requests ${GUNICORN_MAX_REQUESTS:-1000} \
    --max-requests-jitter ${GUNICORN_MAX_REQUESTS_JITTER:-100} \
    --access-logfile - \
    --access-logformat '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s"' \
    --error-logfile - \
    --log-level info \
    --worker-class sync \
    --keep-alive 5
