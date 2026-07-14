#!/bin/bash
# ============================================================
# EasyTesting 宝塔面板部署 - Playwright 环境准备脚本
# 在宝塔 Linux 服务器上部署时，用于安装 Playwright 浏览器
# ============================================================
set -e

echo "========================================"
echo " EasyTesting - Playwright 环境安装"
echo " 适用于宝塔面板 Linux 部署"
echo "========================================"

# 获取项目根目录（脚本所在目录的父目录）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$PROJECT_DIR"

# 检查 Python 环境
echo "[1/4] 检查 Python 环境..."
PYTHON=$(command -v python3 || command -v python)
if [ -z "$PYTHON" ]; then
    echo "  [失败] 未找到 Python，请先安装 Python 3.12+"
    exit 1
fi
echo "  使用 Python: $($PYTHON --version)"

# 检查 Playwright 是否已安装
echo "[2/4] 检查 Playwright 包..."
if $PYTHON -c "import playwright" 2>/dev/null; then
    echo "  Playwright 包已安装"
else
    echo "  安装 Playwright 包..."
    $PYTHON -m pip install playwright==1.58.0
fi

# 下载 Chromium 浏览器
# Playwright 1.50+ headless 模式需要额外安装 chromium-headless-shell
echo "[3/4] 下载 Chromium 浏览器..."
$PYTHON -m playwright install chromium
$PYTHON -m playwright install chromium-headless-shell

# 安装系统依赖（需要 root 权限）
echo "[4/4] 安装系统依赖..."
if [ "$(id -u)" -eq 0 ]; then
    $PYTHON -m playwright install-deps chromium
    echo "  系统依赖安装完成"
else
    echo "  [跳过] 非 root 用户，跳过系统依赖安装"
    echo "  如需安装，请手动执行:"
    echo "    sudo $PYTHON -m playwright install-deps chromium"
    echo "  或使用 root 用户重新运行此脚本"
fi

echo "========================================"
echo " 安装完成！"
echo ""
echo " Playwright 浏览器位置:"
echo "   $HOME/.cache/ms-playwright/"
echo ""
echo " 验证安装:"
echo "   $PYTHON manage.py install_playwright"
echo ""
echo " 启动 Django 服务:"
echo "   $PYTHON manage.py runserver 0.0.0.0:8000"
echo ""
echo " 常见问题:"
echo "  1. 如报错 'Executable does not exist' → 重新运行本脚本"
echo "  2. 如报错 'Sandbox issues' → 确保代码使用 --no-sandbox 参数"
echo "  3. 宝塔面板建议在 SSH 终端中执行本脚本"
echo "========================================"
