# 验证码识别功能设计文档

> 版本: v1.0 | 日期: 2026-07-09 | 状态: 待实现

## 1. 概述

### 1.1 目标

为 EasyTesting UI 自动化测试引擎增加验证码识别能力，使用户能在 UI 用例中配置"识别验证码"步骤，自动截图验证码图片 → 离线 OCR 识别 → 填入结果。

### 1.2 约束

- 离线运行，不依赖外部 API 或网络
- 内部系统常见验证码"能跑就行"，不追求极端精度
- 复现现有 `action type dispatch` 模式，不改现有模型结构

## 2. 范围

### 支持的验证码类型

| 类型 | 识别方式 | 预期精度 |
|------|----------|---------|
| 数字+字母（4-6位，带噪点/干扰线） | ddddocr | ~95% |
| 算术验证码（如"3+5=?"、"8-2="） | ddddocr + 算式解析 | ~95% |
| 汉字验证码（简单场景） | ddddocr | ~90% |

### 不支持的范围（v1）

- 滑块验证码（极验等）
- 选图验证码（点选人物/红绿灯等）
- ReCAPTCHA/hCaptcha
- 语音验证码

这些类型需要交互式操作（拖拽、点选），不适合"截图→识别→填入"的自动化模式，v1 不做。

## 3. 设计

### 3.1 文件结构

新增的文件，与现有 `automation/` 结构对齐：

```
test_manager/automation/
├── __init__.py
├── drivers/playwright_driver.py
├── executors/ui_executors.py
├── locators/element_locator.py
└── captcha/                       # 新增目录
    ├── __init__.py
    └── recognizer.py              # 识别引擎
```

### 3.2 识���引擎（`automation/captcha/recognizer.py`）

单一模块，两个导出函数：

```python
def recognize(image_bytes: bytes, mode: str = "") -> str:
    """
    识别验证码图片

    Args:
        image_bytes: 图片原始字节（来自 Playwright element.screenshot()）
        mode: ''=普通识别, 'arithmetic'=算术验证码

    Returns:
        识别结果字符串，失败返回空字符串
    """
```

```python
def _solve_arithmetic(text: str) -> str:
    """
    解析算术算式文本，返回计算结果

    输入: "3 + 5 = ?" → "8"
    输入: "8-2="      → "6"
    输入: "2×3"       → "6"
    """
```

**算术验证码处理策略：**

1. ddddocr 识别图片得原始文本（如 `"3 + 5 = ?"` 或 `"8 - 2 ="`）
2. 正则提取数字和运算符：`r'(\d+)\s*([+\-×x*/÷])\s*(\d+)'`
3. 本地计算：`3 + 5 → 8`, `8 - 2 → 6`, `2 × 3 → 6`, `6 ÷ 2 → 3`
4. 返回结果字符串

**ddddocr 初始化：**

```python
import ddddocr
ocr = ddddocr.DdddOcr(show_ad=False)  # 全局单例，避免重复加载模型
```

模型首次加载约 1-2 秒，后续识别每次约 0.1-0.3 秒。

### 3.3 模型变更

**无模型变更。** 复用 `UITestStep` 现有字段：

| 模型字段 | 用途 |
|---------|------|
| `action_type` | `'captcha_recognize'`（新增 choice） |
| `element_selector` | 验证码图片元素的 CSS/XPath/ID/Text 选择器 |
| `selector_type` | 选择器类型 |
| `action_value` | 验证码输入框的 CSS 选择器（固定 CSS 类型，简化配置） |
| `expected_result` | 留空=普通识别，填"算术"=算术验证码识别 |
| `timeout` | 元素等待超时（秒） |

### 3.4 执行器集成（`automation/executors/ui_executors.py`）

新增 handler 方法：

```python
async def _handle_captcha_recognize(self, step):
    """
    验证码识别步骤

    执行逻辑：
    1. 定位验证码图片元素
    2. 对该元素截图（element.screenshot()，非 page.screenshot()）
    3. 调用 recognizer.recognize() 识别
    4. 定位输入框元素
    5. 将识别结果填入输入框

    Raises:
        ValueError: 识别失败时抛出，步骤标记为 failed
    """
    # 1. 定位验证码图片
    img_locator = await self.locator.find_element(
        step.element_selector,
        step.selector_type,
        step.timeout * 1000
    )

    # 2. 截图（仅验证码区域）
    from test_manager.automation.captcha.recognizer import recognize
    img_bytes = await img_locator.screenshot()

    # 3. 识别
    mode = 'arithmetic' if step.expected_result == '算术' else ''
    result = recognize(img_bytes, mode)
    if not result:
        raise ValueError(f"验证码识别失败: {step.element_selector}")

    # 4. 填入输入框
    input_locator = await self.locator.find_element(
        step.action_value, 'css', step.timeout * 1000
    )
    await input_locator.fill(result)
```

### 3.5 UI 变更

在 `UITestStep.ACTION_TYPES` 新增选项：

```python
('captcha_recognize', '验证码识别'),
```

UI 步骤编辑页面的动作类型下拉框自动出现该选项，用户选择后表单显示：

- **验证码元素**（element_selector + selector_type）
- **输入框元素**（action_value）
- **模式**（expected_result）：留空=普通，填"算术"=算术

当前前端是后端模板渲染，新增 choice 后自动生效，无额外前端开发。

### 3.6 依赖变更

```txt
# requirements.txt 新增
ddddocr>=1.4.0
```

ddddocr 自身依赖：
- `onnxruntime`（~5MB，纯 Python，无需 CUDA）
- `opencv-python-headless`（已在 Django 项目常见依赖中）
- `numpy`（已在 Django 项目常见依赖中）

Dockerfile 无需额外系统依赖。

## 4. 错误处理

| 场景 | 行为 |
|------|------|
| 验证码元素未找到 | 抛出 `ElementNotFoundError`，步骤标记 failed |
| 截图失败 | 抛出异常，步骤标记 failed |
| OCR 返回空 | 抛出 `ValueError("验证码识别失败")`，步骤标记 failed |
| 算术解析失败 | 降级为 OCR 原始文本返回，不阻断 |
| 输入框未找到 | 抛出 `ElementNotFoundError`，步骤标记 failed |

## 5. 测试策略

- **单元测试**：`recognizer_test.py` 覆盖常见的数字/字母/算术验证码样本
- **集成测试**：用 `test_manager/automation/` 现有的测试结构
- **手动验证**：用测试页面上传验证码图片验证识别效果

## 6. 后续扩展（不做，仅记录）

- 图像预处理（灰度/去噪点/二值化）— 视识别率决定是否添加
- 滑块验证码处理 — 需要与 Playwright drag 操作结合
- 打码平台对接（超级鹰等）— 如需高精度/生产环境再做
