#!/bin/bash
# ============================================================
# EasyTesting 部署脚本 - 优化版
# 适用于 Docker Compose 多服务架构
# ============================================================
set -e

echo "========================================"
echo " EasyTesting 部署开始..."
echo "========================================"

# 1. 构建镜像
echo "[1/5] 构建 Docker 镜像..."
docker-compose build web

# 2. 拉取依赖镜像（nginx, redis）
echo "[2/5] 拉取依赖镜像..."
docker-compose pull nginx redis

# 3. 停止并移除旧容器
echo "[3/5] 停止旧服务..."
docker-compose down --remove-orphans

# 4. 启动所有服务（web 会自动执行迁移和静态收集）
echo "[4/5] 启动所有服务..."
docker-compose up -d

# 5. 健康检查
echo "[5/5] 执行健康检查..."
MAX_RETRIES=30
RETRY_COUNT=0

until curl -sf http://localhost/health/ > /dev/null 2>&1 || [ $RETRY_COUNT -eq $MAX_RETRIES ]; do
    RETRY_COUNT=$((RETRY_COUNT + 1))
    echo "  等待应用启动... (${RETRY_COUNT}/${MAX_RETRIES})"
    sleep 10
done

if [ $RETRY_COUNT -eq $MAX_RETRIES ]; then
    echo "  [失败] 应用启动超时，请检查日志: docker-compose logs web"
    docker-compose logs --tail=50 web
    exit 1
fi

echo "========================================"
echo " 部署完成!"
echo " 访问地址: http://localhost"
echo " 管理员:   admin / admin123"
echo " 日志:     docker-compose logs -f"
echo "========================================"