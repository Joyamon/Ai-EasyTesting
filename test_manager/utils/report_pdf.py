import logging
import threading

from django.core.files.base import ContentFile
from django.db import connection

from test_manager.model.models import TestReport

logger = logging.getLogger(__name__)


def generate_pdf_from_html(html_content: str, title: str = "Test Report") -> bytes:
    """
    使用 Playwright 将 HTML 内容渲染为 PDF，返回 PDF 字节数据。
    使用 sync_playwright / chromium 内核，A4 横向，留白 10mm，渲染超时 30s，失败返回空 bytes。
    """
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:  # aqg: top-level boundary
        logger.error(f"Playwright 未安装: {e}")
        return b''

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
            ])
            page = browser.new_page()
            page.set_content(html_content, timeout=30_000)
            page.bring_to_front()

            pdf_bytes = page.pdf(
                format='A4',
                landscape=True,
                margin={
                    'top': '10mm',
                    'bottom': '10mm',
                    'left': '10mm',
                    'right': '10mm',
                },
                print_background=True,
                display_header_footer=True,
                header_template='<div></div>',
                footer_template=(
                    '<div style="font-size:9px;width:100%;text-align:center;color:#888;">'
                    '<span class="title"></span>'
                    '&nbsp;&nbsp;|&nbsp;&nbsp;'
                    '<span>第 <span class="pageNumber"></span> / <span class="totalPages"></span> 页</span>'
                    '</div>'
                ),
            )
            browser.close()
            return pdf_bytes
    except Exception as e:  # aqg: top-level boundary
        logger.error(f"PDF 生成失败: {e}")
        return b''


def generate_report_pdf_task(report_id, html_content, title, reset_connection=True):
    """后台任务：把已保存的 HTML 报告渲染为 PDF，失败时回退为 HTML 报告。"""
    if reset_connection:
        connection.close()
    try:
        pdf_bytes = generate_pdf_from_html(html_content, title=title)
        report = TestReport.objects.get(pk=report_id)
        if pdf_bytes:
            safe_name = "".join(
                c if c.isalnum() or c in ('_', '-') else '_' for c in title
            )[:50]
            report.pdf_file.save(
                f"{safe_name}.pdf", ContentFile(pdf_bytes), save=False,
            )
            report.report_format = 'pdf'
        else:
            report.report_format = 'html'
            report.content = html_content
        report.save()
    except TestReport.DoesNotExist:
        logger.warning("PDF 报告 %s 已被删除，跳过生成", report_id)
    except Exception:  # aqg: top-level boundary
        logger.exception("PDF 报告 %s 后台生成失败", report_id)


def start_report_pdf_generation(report_id, html_content, title):
    thread = threading.Thread(
        target=generate_report_pdf_task,
        args=(report_id, html_content, title),
        daemon=True,
    )
    thread.start()
    return thread
