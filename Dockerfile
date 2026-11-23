# ============================================================
# EasyTesting Dockerfile - 优化版 (Python 3.12 + Gunicorn)
# ============================================================
FROM python:3.12-slim

# 设置环境变量
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=60 \
    DJANGO_SETTINGS_MODULE=EasyTesting.settings \
    # Gunicorn 配置
    GUNICORN_WORKERS=4 \
    GUNICORN_TIMEOUT=120 \
    GUNICORN_MAX_REQUESTS=1000 \
    GUNICORN_MAX_REQUESTS_JITTER=100

# 设置工作目录
WORKDIR /app

# 允许通过构建参数切换 Debian 源、pip 源与 Playwright 浏览器下载源（默认适配国内网络，
# 海外环境可 --build-arg APT_MIRROR=deb.debian.org --build-arg PIP_INDEX_URL=https://pypi.org/simple
# --build-arg PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.playwright.dev
# --build-arg PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST=https://cdn.playwright.dev）
# 注意：npmmirror 的 playwright 目录未同步 1.58 的新版 Chrome for Testing，但其
# chrome-for-testing 目录有完整构建；而 ffmpeg 只存在于 playwright 目录，且只认全局
# PLAYWRIGHT_DOWNLOAD_HOST——因此 Chromium 走专用变量，ffmpeg 走全局变量。
# pip 默认用阿里云源（与 apt 同域名，实测比清华源快且稳定；清华源可覆盖回
# --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple）。
ARG APT_MIRROR=mirrors.aliyun.com
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ARG PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/playwright
ARG PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/chrome-for-testing
ENV PLAYWRIGHT_DOWNLOAD_HOST=${PLAYWRIGHT_DOWNLOAD_HOST} \
    PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST=${PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST} \
    PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=120000

# 升级 pip：基础镜像自带 25.0.1，不支持 --resume-retries；
# 该服务器到镜像源的大文件下载偶发断流（Broken pipe），需要断点续传重试
RUN python -m pip install --upgrade --index-url "${PIP_INDEX_URL}" pip

# 安装系统依赖（playwright、Pillow、pymupdf 等所需）
RUN set -eux; \
    if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
        sed -i "s/deb.debian.org/${APT_MIRROR}/g" /etc/apt/sources.list.d/debian.sources; \
    fi; \
    if [ -f /etc/apt/sources.list ]; then \
        sed -i "s/deb.debian.org/${APT_MIRROR}/g" /etc/apt/sources.list; \
    fi; \
    apt-get -o Acquire::Retries=3 update; \
    apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0t64 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 安装 Playwright 系统依赖
RUN pip install --no-cache-dir --resume-retries 10 --index-url "${PIP_INDEX_URL}" playwright==1.58.0 && \
    playwright install-deps chromium && \
    playwright install chromium && \
    # Playwright 1.50+ headless 模式需要额外安装
    playwright install chromium-headless-shell

# 复制依赖文件
COPY requirements.txt requirements-httprunner.txt ./

# 安装 Python 依赖（httprunner 需要 pydantic 1.x，单独安装）。
# httprunner 4.3.5 钉 pydantic>=1.8,<1.9，但 1.8.x 在 Python 3.12 上 import 即崩溃
# （ForwardRef._evaluate() missing 'recursive_guard'），因此最后覆盖为 1.10.27。
RUN pip install --no-cache-dir --resume-retries 10 --index-url "${PIP_INDEX_URL}" -r requirements.txt && \
    pip install --no-cache-dir --resume-retries 10 --index-url "${PIP_INDEX_URL}" -r requirements-httprunner.txt && \
    pip install --no-cache-dir --resume-retries 10 --index-url "${PIP_INDEX_URL}" "pydantic==1.10.27"

# 安装 Gunicorn
RUN pip install --no-cache-dir --resume-retries 10 --index-url "${PIP_INDEX_URL}" gunicorn==23.0.0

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
