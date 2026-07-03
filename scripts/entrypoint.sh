#!/bin/bash
# ============================================================
# EasyTesting Entrypoint - 运行时初始化 + Gunicorn 启动
# ============================================================
set -e

echo "========================================"
echo " EasyTesting 容器启动中..."
echo "========================================"

# 等待数据库就绪（如果使用 MySQL/PostgreSQL，可在此添加等待逻辑）

# 执行数据库迁移
echo "[1/3] 执行数据库迁移..."
python manage.py migrate --noinput

# 收集静态文件
echo "[2/3] 收集静态文件..."
python manage.py collectstatic --noinput --clear 2>/dev/null || python manage.py collectstatic --noinput

# 创建管理员用户（如不存在）
echo "[*] 检查超级管理员..."
python manage.py shell -c "
from django.contrib.auth import get_user_model
User = get_user_model()
if not User.objects.filter(is_superuser=True).exists():
    User.objects.create_superuser('admin', 'admin@example.com', 'admin123')
    print('  默认管理员已创建: admin / admin123')
else:
    print('  超级管理员已存在，跳过创建')
"

# 启动 Gunicorn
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
