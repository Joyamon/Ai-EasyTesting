import asyncio
from playwright.async_api import async_playwright

# 存储操作记录的列表
actions = []


async def record_actions(page):
    # 通过 expose_function 向页面注入一个回调函数，用于接收 DOM 事件
    await page.expose_function("recordClick", lambda selector: actions.append(f"page.click('{selector}')"))
    await page.expose_function("recordInput",
                               lambda selector, value: actions.append(f"page.fill('{selector}', '{value}')"))

    # 注入 JavaScript 监听器
    await page.add_init_script("""
        // 监听所有点击事件
        document.addEventListener('click', (e) => {
            // 简单生成一个选择器（实际项目中需要更精确的选择器生成逻辑）
            let selector = e.target.tagName.toLowerCase();
            if (e.target.id) selector += '#' + e.target.id;
            else if (e.target.className) selector += '.' + e.target.className.replace(/ /g, '.');
            window.recordClick(selector);
        }, true);

        // 监听输入事件
        document.addEventListener('input', (e) => {
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') {
                let selector = e.target.tagName.toLowerCase();
                if (e.target.id) selector += '#' + e.target.id;
                else if (e.target.className) selector += '.' + e.target.className.replace(/ /g, '.');
                window.recordInput(selector, e.target.value);
            }
        }, true);
    """)

    # 监听页面导航（通过请求完成判断）
    def on_response(response):
        if response.request.resource_type == "document":
            actions.append(f"page.goto('{response.url}')")

    page.on("response", on_response)


async def main(url):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()

        # 启动录制
        await record_actions(page)

        # 打开一个初始页面
        await page.goto(url)

        # 等待用户手动操作（或者你可以让程序继续执行其他逻辑）
        # 这里简单等待用户操作一段时间后关闭
        await asyncio.sleep(60)  # 等待60秒，期间用户操作会被记录

        # 打印录制到的操作
        print("\n录制的操作：")
        for i, act in enumerate(actions, 1):
            print(f"{i}. {act}")

        await browser.close()


if __name__ == '__main__':
    asyncio.run(main('http://127.0.0.1:8000/scheduled-tasks/'))
