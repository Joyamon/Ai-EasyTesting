"""
Django 管理命令：安装 Playwright 浏览器

在 Linux 服务器（如宝塔面板）上部署时使用，用于下载 Playwright
所需的 Chromium 浏览器二进制文件及系统依赖。

用法：
    python manage.py install_playwright

选项：
    --browser    指定浏览器类型（chromium/firefox/webkit），默认 chromium
    --with-deps  同时安装系统依赖（需要 root/sudo 权限）

注意：
    Playwright 1.50+ 将 headless 模式拆分为单独的组件，
    安装 chromium 时会自动额外安装 chromium-headless-shell。
"""
import subprocess
import sys
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = '安装 Playwright 浏览器二进制文件及系统依赖'

    def add_arguments(self, parser):
        parser.add_argument(
            '--browser',
            type=str,
            default='chromium',
            help='浏览器类型：chromium / firefox / webkit（默认 chromium）',
        )
        parser.add_argument(
            '--with-deps',
            action='store_true',
            help='同时安装系统依赖（需要 root/sudo 权限）',
        )

    def handle(self, *args, **options):
        browser = options['browser']
        with_deps = options['with_deps']

        self.stdout.write(self.style.SUCCESS('=' * 60))
        self.stdout.write(self.style.SUCCESS(f'  Playwright 浏览器安装工具'))
        self.stdout.write(self.style.SUCCESS(f'  浏览器: {browser}'))
        self.stdout.write(self.style.SUCCESS('=' * 60))

        # 步骤 1: 安装系统依赖
        if with_deps:
            self.stdout.write(self.style.WARNING('\n[1/3] 安装系统依赖...'))
            try:
                result = subprocess.run(
                    [sys.executable, '-m', 'playwright', 'install-deps', browser],
                    capture_output=True, text=True, check=True
                )
                self.stdout.write(result.stdout)
            except subprocess.CalledProcessError as e:
                self.stdout.write(self.style.ERROR(f'安装系统依赖失败: {e.stderr}'))
                self.stdout.write(self.style.WARNING('提示：可以尝试以 root 用户运行，或手动安装依赖。'))
                self.stdout.write(self.style.WARNING('      宝塔面板请使用管理员终端执行。'))
        else:
            self.stdout.write(self.style.WARNING('\n[1/3] 跳过系统依赖安装'))
            self.stdout.write(self.style.WARNING('      如后续运行报错，可加 --with-deps 重试'))

        # 步骤 2: 下载浏览器二进制文件
        browsers_to_install = [browser]
        # Playwright 1.50+ 需要额外安装 headless shell
        if browser == 'chromium':
            browsers_to_install.append('chromium-headless-shell')

        for br in browsers_to_install:
            self.stdout.write(self.style.WARNING(f'\n[2/3] 下载 {br} 浏览器...'))
            try:
                result = subprocess.run(
                    [sys.executable, '-m', 'playwright', 'install', br],
                    capture_output=True, text=True, check=True
                )
                self.stdout.write(result.stdout)
                self.stdout.write(self.style.SUCCESS(f'{br} 下载完成！'))
            except subprocess.CalledProcessError as e:
                self.stdout.write(self.style.ERROR(f'下载 {br} 失败: {e.stderr}'))
                raise CommandError(f'Playwright {br} 安装失败')

        # 步骤 3: 验证安装
        self.stdout.write(self.style.WARNING('\n[3/3] 验证浏览器可执行文件...'))
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser_launcher = getattr(p, browser)
                # 使用 --no-sandbox 参数验证启动
                b = browser_launcher.launch(
                    headless=True,
                    args=['--no-sandbox', '--disable-setuid-sandbox']
                )
                version = b.version
                b.close()
                self.stdout.write(self.style.SUCCESS(
                    f'\n✅ Playwright {browser} 安装验证通过！'
                ))
                self.stdout.write(self.style.SUCCESS(f'   浏览器版本: {version}'))
                self.stdout.write(self.style.SUCCESS(f'   安装路径: {browser_launcher.executable_path}'))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'验证失败: {e}'))
            self.stdout.write(self.style.WARNING('提示：headless 模式需要 chromium-headless-shell，'))
            self.stdout.write(self.style.WARNING('       确认已安装: python -m playwright install chromium-headless-shell'))
            raise CommandError(f'Playwright {browser} 验证失败，请检查安装')

        self.stdout.write(self.style.SUCCESS('\n' + '=' * 60))
        self.stdout.write(self.style.SUCCESS('  安装完成！'))
        self.stdout.write(self.style.SUCCESS('  宝塔面板部署提示：'))
        self.stdout.write(self.style.SUCCESS('  1. 如果启动报错 "Executable doesn\'t exist"，'))
        self.stdout.write(self.style.SUCCESS('     请运行: python manage.py install_playwright'))
        self.stdout.write(self.style.SUCCESS('  2. 如遇到 chromium-headless-shell 相关错误，'))
        self.stdout.write(self.style.SUCCESS('     本命令已自动安装该组件'))
        self.stdout.write(self.style.SUCCESS('  3. 如遇到沙箱错误，请确保代码中使用了 --no-sandbox 参数'))
        self.stdout.write(self.style.SUCCESS('=' * 60))
