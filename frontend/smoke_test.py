"""可复现的前端联调冒烟测试（仅需 Python + Playwright，无需额外 npm 依赖）。

用法：
    python frontend/smoke_test.py --base http://127.0.0.1:5173 --api http://127.0.0.1:8001
"""
import argparse
import json
import sys
import urllib.request

from playwright.sync_api import sync_playwright

ROUTES = [
    '/', '/execution', '/projects', '/requirements', '/knowledge', '/contracts',
    '/evidence', '/gates', '/exploration', '/defects', '/evaluation', '/mcp',
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:5173', help='前端地址（Vite 或 Django 托管）')
    parser.add_argument('--api', default='http://127.0.0.1:8001', help='后端 Django 地址')
    args = parser.parse_args()

    projects = json.loads(
        urllib.request.urlopen(f'{args.api}/api/v1/projects/', timeout=5).read().decode()
    )['results']
    if not projects:
        raise SystemExit('后端无项目，无法联调')

    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.on('pageerror', lambda e: errors.append(f'PAGEERROR {e}'))
        page.on('response', lambda r: errors.append(f'HTTP {r.status} {r.url}') if r.status >= 400 else None)

        for route in ROUTES:
            page.goto(f'{args.base}/#{route}', wait_until='networkidle')
            page.wait_for_timeout(250)
            title = page.locator('.topbar-title').inner_text()
            assert not page.locator('.alert-error').count(), f'{route} 出现错误告警'
            assert '后端在线' in page.locator('.topbar-right .small.muted').inner_text(), f'{route} 后端健康检查失败'
            print(f'OK route {route:14s} {title}')

        # MCP 工具目录与调用
        page.goto(f'{args.base}/#/mcp', wait_until='networkidle')
        assert page.locator('tbody tr').count() >= 18, 'MCP 工具数不足 18'
        page.get_by_text('list_contracts', exact=True).click()
        page.get_by_role('button', name='执行 tools/call').click()
        page.wait_for_selector('.card .badge-pass')
        # 触发工具级 isError，验证不误显示 OK
        page.get_by_text('get_contract', exact=True).click()
        page.locator('textarea').fill('{}')
        page.get_by_role('button', name='执行 tools/call').click()
        page.wait_for_selector('.card .badge-fail')
        assert 'isError: true' in page.locator('.card .badge-fail').inner_text(), '工具错误未正确标记'
        print('OK mcp tools/list + tools/call + isError handling')

        # 项目切换作用域
        other = next((x for x in projects if x['id'] != 1), projects[0])
        page.locator('.project-select').select_option(str(other['id']))
        page.wait_for_timeout(400)
        assert not page.locator('.alert-error').count(), '项目切换后出现错误告警'
        print(f'OK project switch -> {other["name"]}')

        browser.close()

    if errors:
        print('FAIL errors:', errors)
        return 1
    print(f'PASS {len(ROUTES)} routes, 0 JS errors, 0 HTTP 4xx/5xx')
    return 0


if __name__ == '__main__':
    sys.exit(main())
