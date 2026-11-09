import asyncio
import logging
import os
import time
import json
from django.conf import settings
from typing import Dict, Any, List, Optional
from datetime import datetime
from test_manager.automation.drivers.playwright_driver import PlaywrightBrowserDriver
from test_manager.automation.locators.element_locator import ElementLocator, ElementNotFoundError
from test_manager.automation.captcha.recognizer import recognize as recognize_captcha
from test_manager.model.models import TestCase


logger = logging.getLogger(__name__)


class UITestExecutor:
    """UI 测试执行器

    负责执行 UI 自动化测试，包括页面导航、元素交互、验证等

    注意：由于在 Celery Worker 中通过 asyncio.run() 调用，Django ORM 操作
    必须在进入异步上下文之前完成（同步环境中预加载），然后通过 preloaded_steps
    参数传入，避免在异步上下文中调用 sync_to_async 触发
    SynchronousOnlyOperation 异常。
    """

    # 动作处理器映射
    ACTION_HANDLERS = {}

    def __init__(self, test_case, environment=None, headless=True, slow_mo=0,
                 preloaded_steps: Optional[List] = None):
        """初始化 UI 测试执行器

        Args:
            test_case: TestCase 对象
            environment: Environment 对象
            headless: 是否无头模式
            slow_mo: 慢动作延迟（毫秒）
            preloaded_steps: 预加载的测试步骤列表（在同步上下文中提前查询好）。
                             若为 None，则在异步上下文中通过 sync_to_async 查询
                             （仅适用于 Django ASGI/Views 调用场景，不适用于 Celery）。
        """
        self.test_case = test_case
        self.environment = environment
        self.headless = headless
        self.slow_mo = slow_mo
        self.preloaded_steps = preloaded_steps  # 预加载步骤，避免异步 ORM 问题

        self.driver = None
        self.locator = None
        self.step_results = []
        self.screenshots = []
        self.start_time = None
        self.end_time = None
        self.page_metrics = {}

    async def execute(self) -> Dict[str, Any]:
        """执行 UI 测试

        步骤获取策略（按优先级）：
        1. 若构造时传入了 preloaded_steps，直接使用（Celery 定时任务场景，
           已在同步上下文中预取，避免 SynchronousOnlyOperation）。
        2. 否则通过 sync_to_async 查询（Django Views / ASGI 场景）。
        """
        self.start_time = time.time()

        try:
            # 初始化浏览器
            await self._setup_browser()

            # 获取测试步骤
            if self.preloaded_steps is not None:
                # Celery / asyncio.run() 场景：使用预加载数据，避免在异步上下文做 ORM 查询
                steps = self.preloaded_steps
            else:
                # Django Views / ASGI 场景：通过 sync_to_async 异步查询
                from asgiref.sync import sync_to_async
                steps = await sync_to_async(
                    lambda: list(self.test_case.ui_steps.all().order_by('step_number'))
                )()

            if not steps:  # 检查列表是否为空
                logger.warning(f"测试步骤为空: {self.test_case.name}")
                return self._create_result('failed', error_message='没有步骤')

            # 执行所有步骤
            for step in steps:
                try:
                    await self._execute_step(step)
                except Exception as e:
                    logger.error(f"Step {step.step_number} failed: {e}")
                    self.step_results.append({
                        'step_number': step.step_number,
                        'action_type': step.action_type,
                        'status': 'failed',
                        'error': str(e)
                    })

            # 获取页面性能指标
            try:
                self.page_metrics = await self.driver.get_page_metrics()
            except Exception as e:
                logger.warning(f" 没有页面性能指标: {e}")

            # 判断整体状态
            has_failures = any(r['status'] == 'failed' for r in self.step_results)
            status = 'failed' if has_failures else 'passed'

            return self._create_result(status)

        except Exception as e:
            logger.exception(f"用例执行失败: {e}")
            return self._create_result('error', error_message=str(e))

        finally:
            self.end_time = time.time()
            await self._teardown_browser()

    async def _setup_browser(self):
        """设置浏览器"""
        try:
            browser_type = getattr(self.test_case, 'browser_type', 'chromium')
            viewport = {
                'width': getattr(self.test_case, 'viewport_width', 1280),
                'height': getattr(self.test_case, 'viewport_height', 720)
            }

            self.driver = PlaywrightBrowserDriver(
                browser_type=browser_type,
                headless=self.headless,
                viewport=viewport,
                slow_mo=self.slow_mo
            )

            await self.driver.launch()
            self.locator = ElementLocator(self.driver.page)
            logger.info(f"浏览器设置成功: {browser_type}")

        except Exception as e:
            logger.error(f"浏览器设置失败: {e}")
            raise

    async def _execute_step(self, step):
        """执行单个步骤"""
        step_start_time = time.time()

        try:
            action_type = step.action_type

            # 获取对应的处理器
            handler = getattr(self, f'_handle_{action_type}', None)
            if not handler:
                raise ValueError(f"不支持的动作类型: {action_type}")

            # 执行处理器，某些 handler 会返回额外信息（如验证码识别结果）
            handler_result = await handler(step)

            step_duration = time.time() - step_start_time

            step_info = {
                'step_number': step.step_number,
                'action_type': action_type,
                'status': 'passed',
                'duration': step_duration,
                'timestamp': datetime.now().isoformat()
            }
            # 如果 handler 返回了额外信息，附加到步骤详情
            if handler_result:
                step_info['detail'] = handler_result

            # 记录成功的步骤
            self.step_results.append(step_info)

            logger.info(f"Step {step.step_number} ({action_type}) passed ({step_duration:.2f}s)")

        except Exception as e:
            step_duration = time.time() - step_start_time
            logger.error(f"Step {step.step_number} failed: {e}")
            raise

    async def _handle_navigate(self, step):
        """处理导航动作"""
        url = step.action_value
        if not url:
            raise ValueError("url要求必填")
        await self.driver.navigate(url)

    async def _handle_click(self, step):
        """处理点击动作"""
        locator = await self.locator.find_element(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )
        await locator.click()
        logger.info(f"元素点击成功: {step.element_selector}")

    async def _handle_double_click(self, step):
        """处理双击动作"""
        locator = await self.locator.find_element(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )
        await locator.dblclick()
        logger.info(f"双击成功: {step.element_selector}")

    async def _handle_right_click(self, step):
        """处理右击动作"""
        locator = await self.locator.find_element(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )
        await locator.click(button='right')
        logger.info(f"右击成功: {step.element_selector}")

    async def _handle_fill(self, step):
        """处理文本输入动作"""
        value = step.action_value
        if value is None:
            raise ValueError("不能为空")

        locator = await self.locator.find_element(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )
        await locator.fill(str(value))
        logger.info(f"填写文本成功: {step.element_selector} = {value}")

    async def _handle_select(self, step):
        """处理选择动作"""
        value = step.action_value
        if value is None:
            raise ValueError("不能为空")

        locator = await self.locator.find_element(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )
        await locator.select_option(str(value))
        logger.info(f"选择成功: {step.element_selector} = {value}")

    async def _handle_hover(self, step):
        """处理鼠标悬停动作"""
        locator = await self.locator.find_element(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )
        await locator.hover()
        logger.info(f"元素悬停成功: {step.element_selector}")

    async def _handle_wait(self, step):
        """处理等待动作"""
        await self.locator.wait_for_visible(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )
        logger.info(f"等待成功: {step.element_selector}")

    async def _handle_assert_visible(self, step):
        """处理可见性验证"""
        is_visible = await self.locator.is_visible(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )

        if not is_visible:
            raise AssertionError(f"元素不可见: {step.element_selector}")

        logger.info(f"断言成功: 元素可见: {step.element_selector}")

    async def _handle_assert_text(self, step):
        """处理文本验证"""
        expected_text = step.expected_result
        if expected_text is None:
            raise ValueError("预期结果不能为空")

        try:
            actual_text = await self.locator.get_text(
                step.element_selector,
                step.selector_type
            )

            if expected_text not in actual_text:
                raise AssertionError(
                    f"断言失败: expected '{expected_text}' in '{actual_text}'"
                )

            logger.info(f"断言成功: text contains '{expected_text}'")

        except ElementNotFoundError:
            raise AssertionError(f"元素不存在: {step.element_selector}")

    async def _handle_assert_url(self, step):
        """处理 URL 验证"""
        expected_url = step.expected_result
        if expected_url is None:
            raise ValueError("预期结果不能为空")

        current_url = await self.driver.get_current_url()

        if expected_url not in current_url:
            raise AssertionError(
                f"URL 断言失败: expected '{expected_url}' in '{current_url}'"
            )

        logger.info(f"断言成功: URL contains '{expected_url}'")

    async def _handle_screenshot(self, step):
        """处理截图动作，保存到 MEDIA_ROOT/screenshots"""
        filename = f"test_{self.test_case.id}_step_{step.step_number}_{time.time()}.png"
        screenshot_dir = os.path.join(settings.MEDIA_ROOT, 'screenshots')
        os.makedirs(screenshot_dir, exist_ok=True)
        path = os.path.join(screenshot_dir, filename)
        try:
            await self.driver.screenshot(path)
            # 存相对 MEDIA_ROOT 的路径，模板按 MEDIA_URL 拼出可访问地址
            self.screenshots.append(f"screenshots/{filename}")
            logger.info(f"截图保存成功: {path}")
        except Exception as e:
            logger.error(f"截图保存失败: {e}")
            # 不中断执行，仅记录错误

    async def _handle_scroll(self, step):
        """处理滚动动作"""
        value = step.action_value
        if value is None:
            raise ValueError("value不能为空")

        try:
            coords = json.loads(value)
            x = coords.get('x', 0)
            y = coords.get('y', 0)
        except (json.JSONDecodeError, TypeError):
            # 尝试解析为 y 坐标
            try:
                y = int(value)
                x = 0
            except ValueError:
                raise ValueError(f"非法的坐标值: {value}")

        await self.driver.scroll_to(x, y)
        logger.info(f"滚动到坐标: ({x}, {y})")

    async def _handle_keyboard(self, step):
        """处理键盘动作"""
        key = step.action_value
        if key is None:
            raise ValueError("Key 不能为空")

        await self.driver.page.keyboard.press(key)
        logger.info(f"按键输入成功: {key}")

    async def _handle_upload_file(self, step):
        """处理文件上传"""
        file_path = step.action_value
        if file_path is None:
            raise ValueError("文件路径不能为空")

        locator = await self.locator.find_element(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )
        await locator.set_input_files(file_path)
        logger.info(f"文件上传成功: {file_path}")

    async def _handle_captcha_recognize(self, step):
        """
        处理验证码识别

        执行逻辑：
        1. 定位验证码图片元素 → 截图
        2. 调用 recognizer.recognize() 识别
        3. 定位输入框 → 填入识别结果

        字段映射:
            element_selector + selector_type → 验证码图片元素
            action_value → 输入框 CSS 选择器
            expected_result: ""=普通, "算术"=算术
            timeout → 等待超时
        """
        # 1. 定位验证码图片并截图
        img_locator = await self.locator.find_element(
            step.element_selector,
            step.selector_type,
            step.timeout * 1000
        )
        img_bytes = await img_locator.screenshot(timeout=step.timeout * 1000)

        # 2. 识别
        mode = 'arithmetic' if step.expected_result == '算术' else ''
        if step.expected_result and step.expected_result != '算术':
            logger.warning(f"未知的验证码模式: {step.expected_result}，使用普通识别")
        result = recognize_captcha(img_bytes, mode)
        if not result:
            raise ValueError(f"验证码识别失败: {step.element_selector}")

        # 3. 填入输入框（action_value 固定 CSS 选择器）
        input_locator = await self.locator.find_element(
            step.action_value, 'css', step.timeout * 1000
        )
        await input_locator.fill(result)

        return {"recognized": result}

    async def _teardown_browser(self):
        """关闭浏览器"""
        try:
            if self.driver:
                await self.driver.close()
            logger.info("浏览器已关闭")
        except Exception as e:
            logger.error(f"浏览器关闭失败: {e}")

    def _create_result(self, status: str, error_message: str = '') -> Dict[str, Any]:
        """创建测试结果字典

        Args:
            status: 测试状态 (passed, failed, error)
            error_message: 错误信息

        Returns:
            结果字典
        """
        duration = (self.end_time - self.start_time) if self.end_time else (time.time() - self.start_time)

        result = {
            'status': status,
            'duration': duration,
            'steps_executed': len(self.step_results),
            'steps_passed': sum(1 for r in self.step_results if r['status'] == 'passed'),
            'steps_failed': sum(1 for r in self.step_results if r['status'] == 'failed'),
            'screenshots': self.screenshots,
            'step_details': self.step_results,
            'page_metrics': self.page_metrics,
        }

        if error_message:
            result['error_message'] = error_message
        else:
            error_messages = [r.get('error') for r in self.step_results if r.get('error')]
            if error_messages:
                result['error_message'] = '\n'.join(error_messages)

        return result

    def get_summary(self) -> str:
        """获取测试执行摘要"""
        total_steps = len(self.step_results)
        passed_steps = sum(1 for r in self.step_results if r['status'] == 'passed')
        failed_steps = sum(1 for r in self.step_results if r['status'] == 'failed')

        return (
            f"Test: {self.test_case.name}\n"
            f"Total Steps: {total_steps}\n"
            f"Passed: {passed_steps}\n"
            f"Failed: {failed_steps}\n"
            f"Duration: {time.time() - self.start_time:.2f}s"
        )


