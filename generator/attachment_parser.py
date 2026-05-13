"""
附件解析模块
支持从各类格式的附件中提取文本内容，供 LLM 分析生成测试用例。

支持格式：
  - .txt / .md          → 直接读取
  - .docx               → python-docx
  - .doc                → python-docx (需 LibreOffice 预转换，降级处理)
  - .pdf                → pdfplumber
  - .xmind              → xmindparser
  - .xlsx / .xls        → openpyxl
"""

import io
import os
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# 支持的文件格式与 MIME 类型
SUPPORTED_EXTENSIONS = {'.txt', '.md', '.docx', '.doc', '.pdf', '.xmind', '.xlsx', '.xls'}
SUPPORTED_MIME_TYPES = {
    'text/plain',
    'text/markdown',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/msword',
    'application/pdf',
    'application/vnd.xmind.workbook',
    'application/octet-stream',  # xmind 有时被识别为通用二进制
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.ms-excel',
}


def parse_txt(file_bytes: bytes, encoding: str = 'utf-8') -> str:
    """解析纯文本 / Markdown"""
    for enc in (encoding, 'utf-8', 'gbk', 'gb2312', 'latin-1'):
        try:
            return file_bytes.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return file_bytes.decode('utf-8', errors='replace')


def parse_docx(file_bytes: bytes) -> str:
    """解析 .docx 文件（python-docx）"""
    try:
        import docx
        doc = docx.Document(io.BytesIO(file_bytes))
        parts = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                # 保留标题层级标识（style 可能为 None，需防御性访问）
                style_name = (para.style.name if para.style is not None else '') or ''
                if style_name.startswith('Heading'):
                    level = style_name.replace('Heading', '').strip()
                    try:
                        text = f"{'#' * int(level or 1)} {text}"
                    except ValueError:
                        pass  # 无法解析标题级别时保持原文
                parts.append(text)
        # 提取表格内容
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    parts.append(' | '.join(cells))
        return '\n'.join(parts)
    except Exception as e:
        logger.error('解析 docx 失败: %s', e)
        raise ValueError(f'解析 .docx 文件失败：{e}')


def parse_pdf(file_bytes: bytes) -> str:
    """解析 PDF（pdfplumber 优先，PyMuPDF 备用）"""
    try:
        import pdfplumber
        text_parts = []
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    text_parts.append(text.strip())
        return '\n'.join(text_parts)
    except Exception as e:
        logger.warning('pdfplumber 解析失败，尝试 PyMuPDF: %s', e)

    try:
        import fitz  # PyMuPDF
        doc = fitz.open(stream=file_bytes, filetype='pdf')
        text_parts = []
        for page in doc:
            text_parts.append(page.get_text())
        return '\n'.join(text_parts)
    except Exception as e2:
        logger.error('PyMuPDF 解析 PDF 失败: %s', e2)
        raise ValueError(f'解析 PDF 文件失败：{e2}')


def _flatten_xmind_topic(topic: dict, depth: int = 0) -> list:
    """递归展开 XMind 节点为文本行"""
    lines = []
    indent = '  ' * depth
    title = topic.get('title', '').strip()
    if title:
        prefix = '#' * min(depth + 1, 4)
        lines.append(f"{prefix} {title}" if depth == 0 else f"{indent}- {title}")
    for child in topic.get('topics', []):
        lines.extend(_flatten_xmind_topic(child, depth + 1))
    return lines


def parse_xmind(file_bytes: bytes) -> str:
    """解析 XMind 文件（xmindparser）"""
    try:
        import xmindparser
        import tempfile

        # xmindparser 需要文件路径，写临时文件
        with tempfile.NamedTemporaryFile(suffix='.xmind', delete=False) as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name

        try:
            content = xmindparser.xmind_to_dict(tmp_path)
        finally:
            os.unlink(tmp_path)

        lines = []
        for sheet in content:
            root_topic = sheet.get('topic', {})
            lines.extend(_flatten_xmind_topic(root_topic))

        return '\n'.join(lines)
    except Exception as e:
        logger.error('解析 xmind 失败: %s', e)
        raise ValueError(f'解析 .xmind 文件失败：{e}')


def parse_excel(file_bytes: bytes) -> str:
    """解析 Excel 文件，提取所有 sheet 内容"""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
        parts = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            parts.append(f'## Sheet: {sheet_name}')
            for row in ws.iter_rows(values_only=True):
                cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if cells:
                    parts.append(' | '.join(cells))
        return '\n'.join(parts)
    except Exception as e:
        logger.error('解析 Excel 失败: %s', e)
        raise ValueError(f'解析 Excel 文件失败：{e}')


def parse_attachment(file_bytes: bytes, filename: str) -> str:
    """
    根据文件扩展名选择解析器，返回提取的文本内容。
    
    :param file_bytes: 文件二进制内容
    :param filename: 原始文件名（用于识别格式）
    :return: 提取的文本字符串
    :raises ValueError: 不支持的格式或解析失败
    """
    ext = Path(filename).suffix.lower()

    if ext in ('.txt', '.md'):
        return parse_txt(file_bytes)
    elif ext == '.docx':
        return parse_docx(file_bytes)
    elif ext == '.doc':
        # .doc 格式：尝试 docx 直接读（部分 .doc 实际是 docx）
        try:
            return parse_docx(file_bytes)
        except Exception:
            # 降级：作为文本读取（可能乱码，但总比报错强）
            logger.warning('.doc 格式解析降级为文本模式')
            return parse_txt(file_bytes)
    elif ext == '.pdf':
        return parse_pdf(file_bytes)
    elif ext == '.xmind':
        return parse_xmind(file_bytes)
    elif ext in ('.xlsx', '.xls'):
        return parse_excel(file_bytes)
    else:
        raise ValueError(f'不支持的文件格式：{ext}，支持格式：{", ".join(SUPPORTED_EXTENSIONS)}')


def truncate_content(text: str, max_chars: int = 8000) -> str:
    """
    将内容截断到指定长度，避免超出 LLM token 限制。
    超出时保留前后各一部分，中间用省略提示替代。
    """
    if len(text) <= max_chars:
        return text
    head = max_chars * 2 // 3
    tail = max_chars - head - 50
    return (
        text[:head]
        + f'\n\n...[内容较长，已省略中间部分，共 {len(text)} 字符]...\n\n'
        + text[-tail:]
    )
