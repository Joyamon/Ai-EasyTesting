# 验证码识别功能实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 EasyTesting UI 自动化添加验证码识别能力 — 新步骤类型 `captcha_recognize`，用户配置验证码图片元素和输入框，执行时自动 OCR 识别并填入。

**Architecture:** 在 `automation/captcha/recognizer.py` 封装 ddddocr 识别引擎，复用现有 `UITestStep` 模型字段（不新增字段），在 `UITestExecutor` 中新增 `_handle_captcha_recognize` handler，遵循现有的 action type dispatch 模式。

**Tech Stack:** Python 3.11, ddddocr>=1.4.0, Playwright async, pytest

## 全局约束

- 离线运行，不调外部 API
- 不改模型结构（仅新增 ACTION_TYPES choice）
- 复用 `UITestStep.element_selector`, `action_value`, `expected_result`, `selector_type`, `timeout` 现有字段
- `action_value` 固定为 CSS 选择器（输入框）
- `expected_result` 为空=普通识别，`"算术"`=算术验证码

---

### Task 1: 安装依赖 + 创建目录结构

**Files:**
- Modify: `requirements.txt`
- Create: `test_manager/automation/captcha/__init__.py`

**Interfaces:**
- Consumes: nothing
- Produces: `test_manager/automation/captcha/` package ready

- [ ] **Step 1: 添加 ddddocr 到 requirements.txt**

```txt
# requirements.txt 末尾新增
ddddocr>=1.4.0
```

- [ ] **Step 2: 创建 captcha 包**

```bash
mkdir -p test_manager/automation/captcha
touch test_manager/automation/captcha/__init__.py
```

- [ ] **Step 3: 安装依赖**

```bash
pip install ddddocr>=1.4.0
```

验证安装：`python -c "import ddddocr; print(ddddocr.__version__)"`，预期输出版本号。

- [ ] **Step 4: Commit**

```bash
git add requirements.txt test_manager/automation/captcha/__init__.py
git commit -m "chore: add ddddocr dependency and captcha package stub"
```

---

### Task 2: 实现识别引擎 recognizer.py

**Files:**
- Create: `test_manager/automation/captcha/recognizer.py`
- Create: `test_manager/tests/test_captcha_recognizer.py`

**Interfaces:**
- Consumes: `ddddocr` library, `re` standard lib
- Produces:
  ```python
  def recognize(image_bytes: bytes, mode: str = "") -> str
  def _solve_arithmetic(text: str) -> str  # 内部函数
  ```

- [ ] **Step 1: 写测试文件**

```python
"""验证码识别引擎测试"""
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

    @patch("test_manager.automation.captcha.recognizer.ocr")
    def test_normal_mode(self, mock_ocr):
        mock_ocr.classification.return_value = "a1b2"
        result = recognize(b"fake_image_bytes")
        assert result == "a1b2"
        mock_ocr.classification.assert_called_once()

    @patch("test_manager.automation.captcha.recognizer.ocr")
    def test_arithmetic_mode(self, mock_ocr):
        mock_ocr.classification.return_value = "3 + 5 = ?"
        result = recognize(b"fake_image_bytes", mode="arithmetic")
        assert result == "8"

    @patch("test_manager.automation.captcha.recognizer.ocr")
    def test_failed_recognition_returns_empty(self, mock_ocr):
        mock_ocr.classification.return_value = ""
        result = recognize(b"fake_image_bytes")
        assert result == ""
```

- [ ] **Step 2: 运行测试确认失败**

```bash
python -m pytest test_manager/tests/test_captcha_recognizer.py -v
```

预期结果：`ModuleNotFoundError: No module named 'test_manager.automation.captcha.recognizer'`

- [ ] **Step 3: 实现 recognizer.py**

```python
"""
验证码识别引擎

基于 ddddocr 的离线 OCR 识别，支持普通数字/字母验证码和算术验证码。
算术验证码策略：OCR 识别原始文本 → 正则提取算式 → 本地计算结果。
"""
import re
import logging

logger = logging.getLogger(__name__)

# 全局单例：ddddocr 模型加载约 1-2s，复用避免重复加载
_ocr = None


def _get_ocr():
    global _ocr
    if _ocr is None:
        import ddddocr
        _ocr = ddddocr.DdddOcr(show_ad=False)
        logger.info("ddddocr 模型加载完成")
    return _ocr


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
        '/': lambda x, y: x // y if y != 0 else 0,
        '÷': lambda x, y: x // y if y != 0 else 0,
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
    raw_text = ocr.classification(image_bytes)
    logger.info(f"OCR 原始识别结果: {raw_text}")

    if not raw_text:
        return ""

    if mode == 'arithmetic':
        return _solve_arithmetic(raw_text)

    return raw_text.strip()
```

- [ ] **Step 4: 运行测试确认通过**

```bash
python -m pytest test_manager/tests/test_captcha_recognizer.py -v
```

预期结果：全部 6 个测试 PASS

- [ ] **Step 5: Commit**

```bash
git add test_manager/automation/captcha/recognizer.py test_manager/tests/test_captcha_recognizer.py
git commit -m "feat: implement captcha recognition engine with ddddocr"
```

---

### Task 3: 注册新的 action_type + 集成 handler

**Files:**
- Modify: `test_manager/model/ui_models.py:74-90` — 添加 `captcha_recognize` choice
- Modify: `test_manager/automation/executors/ui_executors.py` — 添加 handler 方法

**Interfaces:**
- Consumes: `recognize()` from Task 2, existing `UITestStep` fields
- Produces: usable `captcha_recognize` step in UI test execution

- [ ] **Step 1: 在 UITestStep.ACTION_TYPES 新增 choice**

找到 `test_manager/model/ui_models.py` 中 `ACTION_TYPES` 定义（约第 74-90 行），在末尾新增：

```python
ACTION_TYPES = [
    ...
    ('double_click', '双击'),
    ('right_click', '右击'),
    # 新增
    ('captcha_recognize', '验证码识别'),
]
```

- [ ] **Step 2: 在 UITestExecutor 新增 handler**

在 `test_manager/automation/executors/ui_executors.py` 末尾、`_teardown_browser` 之前新增：

```python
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
    from test_manager.automation.captcha.recognizer import recognize
    mode = 'arithmetic' if step.expected_result == '算术' else ''
    result = recognize(img_bytes, mode)
    if not result:
        raise ValueError(f"验证码识别失败: {step.element_selector}")

    # 3. 填入输入框（action_value 固定 CSS 选择器）
    input_locator = await self.locator.find_element(
        step.action_value, 'css', step.timeout * 1000
    )
    await input_locator.fill(result)
```

- [ ] **Step 3: 添加集成测试**

在 `test_manager/tests/test_captcha_recognizer.py` 末尾追加：

```python
class TestCaptchaHandler:
    """验证 handler 触发 recongnizer 并正确调用"""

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

        with mocker.patch(
            "test_manager.automation.captcha.recognizer.recognize",
            return_value="abc123"
        ):
            await executor._handle_captcha_recognize(mock_step)

        executor.locator.find_element.assert_any_call("#captcha_img", "css", 10000)
        executor.locator.find_element.assert_any_call("#captcha_input", "css", 10000)
```

- [ ] **Step 4: 运行全部 captcha 测试**

```bash
python -m pytest test_manager/tests/test_captcha_recognizer.py -v
```

预期结果：全部 PASS

- [ ] **Step 5: Commit**

```bash
git add test_manager/model/ui_models.py test_manager/automation/executors/ui_executors.py test_manager/tests/test_captcha_recognizer.py
git commit -m "feat: add captcha_recognize action type and UITestExecutor handler"
```

---

### Task 4: 验证端到端可用性

**Files:** 无代码修改，手动验证

- [ ] **Step 1: 确认模型迁移无变更**

```bash
python manage.py makemigrations --dry-run
```

预期输出：`No changes detected`（因为没改模型字段，只改了 Python choice list）

- [ ] **Step 2: 确认开发服务器可启动**

```bash
python manage.py runserver 0.0.0.0:8000 &
sleep 3
curl -s http://localhost:8000/login/ | head -5
kill %1
```

预期：页面可正常返回

- [ ] **Step 3: 创建 UI 用例添加验证码识别步骤**

手动验证流程：
1. 登录系统 → UI 测试用例 → 新建用例
2. 添加步骤 → 动作类型下拉框可见「验证码识别」
3. 填写图片选择器和输入框选择器 → 保存

- [ ] **Step 4: 运行验证**（可选，需要目标页面有验证码）

在 UI 测试用例详情页点击「执行」，确认步骤正常执行。
