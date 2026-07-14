# ============================================================
# EasyTesting Dockerfile - 优化版 (Python 3.12 + Gunicorn)
# ============================================================
FROM python:3.12-slim

# 设置环境变量
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=EasyTesting.settings \
    # Gunicorn 配置
    GUNICORN_WORKERS=4 \
    GUNICORN_TIMEOUT=120 \
    GUNICORN_MAX_REQUESTS=1000 \
    GUNICORN_MAX_REQUESTS_JITTER=100

# 设置工作目录
WORKDIR /app

# 安装系统依赖（playwright、Pillow、pymupdf 等所需）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0t64 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 安装 Playwright 系统依赖
RUN pip install playwright==1.58.0 && \
    playwright install-deps chromium && \
    playwright install chromium && \
    # Playwright 1.50+ headless 模式需要额外安装
    playwright install chromium-headless-shell

# 复制依赖文件
COPY requirements.txt requirements-httprunner.txt ./

# 安装 Python 依赖（httprunner 需要 pydantic 1.x，单独安装）
RUN pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir -r requirements-httprunner.txt

# 安装 Gunicorn
RUN pip install --no-cache-dir gunicorn==23.0.0

# 复制项目文件
COPY . .

# 复制并设置入口脚本
COPY scripts/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && \
    mkdir -p /app/staticfiles /app/logs /app/screenshots

# 暴露内部端口（nginx 反向代理使用）
EXPOSE 8000

# 入口点
ENTRYPOINT ["/bin/bash", "/entrypoint.sh"]
