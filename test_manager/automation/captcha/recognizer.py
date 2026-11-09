"""
验证码识别引擎

基于 ddddocr 的离线 OCR 识别，支持普通数字/字母验证码和算术验证码。
算术验证码策略：OCR 识别原始文本 → 正则提取算式 → 本地计算结果。
"""
import re
import logging
import threading

logger = logging.getLogger(__name__)

# 全局单例：ddddocr 模型加载约 1-2s，复用避免重复加载
_ocr = None
_ocr_init_lock = threading.Lock()
_ocr_run_lock = threading.Lock()


def _get_ocr():
    global _ocr
    if _ocr is None:
        with _ocr_init_lock:
            if _ocr is None:
                import ddddocr
                _ocr = ddddocr.DdddOcr(show_ad=False)
                logger.info("ddddocr 模型加载完成")
    return _ocr


def _divide(x, y):
    if y == 0:
        return 0
    result = x / y
    return int(result) if result.is_integer() else result


def _solve_arithmetic(text: str) -> str:
    """
    解析算术算式文本，返回计算结果

    输入 "3 + 5 = ?" → "8"
    输入 "8-2="      → "6"
    输入 "2×3"       → "6"
    """
    pattern = r'(\d+)\s*([+\-×x*/÷])\s*(\d+)'
    match = re.search(pattern, text)
    if not match:
        return text  # 没有算式，返回原文本

    a, op, b = int(match.group(1)), match.group(2), int(match.group(3))

    op_map = {
        '+': lambda x, y: x + y,
        '-': lambda x, y: x - y,
        '×': lambda x, y: x * y,
        'x': lambda x, y: x * y,
        '*': lambda x, y: x * y,
        '/': _divide,
        '÷': _divide,
    }

    handler = op_map.get(op)
    if handler:
        result = handler(a, b)
        logger.info(f"算术验证码: {a}{op}{b}={result}")
        return str(result)

    return text


def recognize(image_bytes: bytes, mode: str = "") -> str:
    """
    识别验证码图片

    Args:
        image_bytes: 图片原始字节（Playwright element.screenshot() 输出）
        mode: '' = 普通识别, 'arithmetic' = 算术验证码

    Returns:
        识别结果字符串，失败返回空字符串
    """
    if not image_bytes:
        logger.warning("验证码图片为空")
        return ""

    ocr = _get_ocr()
    # ddddocr 内部模型不是并发安全的，串行化识别调用
    with _ocr_run_lock:
        raw_text = ocr.classification(image_bytes)
    logger.info(f"OCR 原始识别结果: {raw_text}")

    if not raw_text:
        return ""

    if mode == 'arithmetic':
        solved = _solve_arithmetic(raw_text)
        if solved == raw_text:
            # No arithmetic pattern found, treat as recognition failure
            logger.warning(f"算术模式未检测到算式: {raw_text}")
            return ""
        return solved

    return raw_text.strip()
