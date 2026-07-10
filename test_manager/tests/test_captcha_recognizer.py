"""验证码识别引擎测试"""
import pytest
from unittest.mock import patch, MagicMock
from test_manager.automation.captcha.recognizer import recognize, _solve_arithmetic


class TestSolveArithmetic:
    """算术验证码解析"""

    def test_simple_addition(self):
        assert _solve_arithmetic("3 + 5 = ?") == "8"

    def test_simple_subtraction(self):
        assert _solve_arithmetic("8 - 2 =") == "6"

    def test_multiplication(self):
        assert _solve_arithmetic("2 × 3 = ?") == "6"

    def test_division(self):
        assert _solve_arithmetic("6 ÷ 2 = ?") == "3"

    def test_no_operator_returns_raw(self):
        assert _solve_arithmetic("abc123") == "abc123"


class TestRecognize:
    """识别引擎（mock OCR 层）"""

    @patch("test_manager.automation.captcha.recognizer._get_ocr")
    def test_normal_mode(self, mock_get_ocr):
        mock_ocr = MagicMock()
        mock_ocr.classification.return_value = "a1b2"
        mock_get_ocr.return_value = mock_ocr
        result = recognize(b"fake_image_bytes")
        assert result == "a1b2"
        mock_ocr.classification.assert_called_once_with(b"fake_image_bytes")

    @patch("test_manager.automation.captcha.recognizer._get_ocr")
    def test_arithmetic_mode(self, mock_get_ocr):
        mock_ocr = MagicMock()
        mock_ocr.classification.return_value = "3 + 5 = ?"
        mock_get_ocr.return_value = mock_ocr
        result = recognize(b"fake_image_bytes", mode="arithmetic")
        assert result == "8"

    @patch("test_manager.automation.captcha.recognizer._get_ocr")
    def test_failed_recognition_returns_empty(self, mock_get_ocr):
        mock_ocr = MagicMock()
        mock_ocr.classification.return_value = ""
        mock_get_ocr.return_value = mock_ocr
        result = recognize(b"fake_image_bytes")
        assert result == ""

    @patch("test_manager.automation.captcha.recognizer._get_ocr")
    def test_empty_bytes_returns_empty(self, mock_get_ocr):
        result = recognize(b"")
        assert result == ""
        mock_get_ocr.assert_not_called()


class TestCaptchaHandler:
    """验证 handler 触发 recognizer 并正确调用"""

    @pytest.mark.asyncio
    @pytest.mark.django_db
    async def test_handler_calls_recognize_and_fills(self, mocker):
        from test_manager.automation.executors.ui_executors import UITestExecutor

        mock_step = mocker.MagicMock()
        mock_step.element_selector = "#captcha_img"
        mock_step.selector_type = "css"
        mock_step.action_value = "#captcha_input"
        mock_step.expected_result = ""
        mock_step.timeout = 10

        executor = UITestExecutor(mocker.MagicMock())
        executor.locator = mocker.AsyncMock()
        executor.locator.find_element.return_value = mocker.AsyncMock()
        executor.locator.find_element.return_value.screenshot.return_value = b"img"

        mocker.patch(
            "test_manager.automation.executors.ui_executors.recognize_captcha",
            return_value="abc123",
        )
        await executor._handle_captcha_recognize(mock_step)

        executor.locator.find_element.assert_any_call("#captcha_img", "css", 10000)
        executor.locator.find_element.assert_any_call("#captcha_input", "css", 10000)
        executor.locator.find_element.return_value.fill.assert_called_once_with("abc123")
