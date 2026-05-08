"""
导出模块
支持将测试用例导出为 Excel（.xlsx）和 Markdown（.md）格式。
"""
import urllib.parse
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from django.http import HttpResponse

from .models import TestCase, Requirement


# 颜色配置
HEADER_FILL = PatternFill(start_color='2F5496', end_color='2F5496', fill_type='solid')
HEADER_FONT = Font(name='微软雅黑', bold=True, color='FFFFFF', size=11)
ROW_FILL_ALT = PatternFill(start_color='EEF2FF', end_color='EEF2FF', fill_type='solid')

PRIORITY_COLORS = {
    'High':   'FFE0E0',
    'Medium': 'FFF5E0',
    'Low':    'E8F5E9',
}

THIN_BORDER = Border(
    left=Side(style='thin', color='CCCCCC'),
    right=Side(style='thin', color='CCCCCC'),
    top=Side(style='thin', color='CCCCCC'),
    bottom=Side(style='thin', color='CCCCCC'),
)


def export_to_excel(requirement_id: int) -> HttpResponse:
    """
    将指定需求下的所有测试用例导出为 Excel 文件。
    """
    req = Requirement.objects.select_related('project').get(id=requirement_id)
    cases = TestCase.objects.filter(requirement_id=requirement_id).order_by('priority', 'category', 'id')

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = '测试用例'

    # ── 标题行 ──────────────────────────────────────
    headers = ['编号', '用例标题', '优先级', '用例类别', '前置条件', '测试步骤', '预期结果', '生成方式']
    col_widths = [8, 40, 10, 12, 25, 50, 30, 12]

    for col_idx, (header, width) in enumerate(zip(headers, col_widths), start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = THIN_BORDER
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.row_dimensions[1].height = 30

    # ── 数据行 ──────────────────────────────────────
    for row_idx, case in enumerate(cases, start=2):
        steps_text = '\n'.join(
            f'{i}. {step}' for i, step in enumerate(case.steps_display(), start=1)
        ) if case.steps_display() else ''

        row_data = [
            row_idx - 1,
            case.title,
            dict(TestCase.PRIORITY_CHOICES).get(case.priority, case.priority),
            case.category,
            case.preconditions,
            steps_text,
            case.expected_result,
            '自动生成' if case.is_auto_generated else '手动编写',
        ]

        for col_idx, value in enumerate(row_data, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.alignment = Alignment(vertical='top', wrap_text=True)
            cell.border = THIN_BORDER

            # 优先级列着色
            if col_idx == 3:
                fill_color = PRIORITY_COLORS.get(case.priority, 'FFFFFF')
                cell.fill = PatternFill(start_color=fill_color, end_color=fill_color, fill_type='solid')
                cell.alignment = Alignment(horizontal='center', vertical='top')
            elif row_idx % 2 == 0:
                cell.fill = ROW_FILL_ALT

        ws.row_dimensions[row_idx].height = max(30, 15 * max(1, len(case.steps_display())))

    # ── 冻结表头 ────────────────────────────────────
    ws.freeze_panes = 'A2'

    # ── 元信息 sheet ─────────────────────────────────
    ws_info = wb.create_sheet(title='项目信息')
    ws_info.append(['项目名称', req.project.name])
    ws_info.append(['需求标题', req.title])
    ws_info.append(['需求描述', req.raw_text])
    ws_info.append(['用例总数', cases.count()])
    ws_info.column_dimensions['A'].width = 15
    ws_info.column_dimensions['B'].width = 60

    # ── 输出 HTTP 响应 ───────────────────────────────
    safe_title = req.title.replace('/', '_').replace('\\', '_').replace(' ', '_')[:30]
    ascii_name = f'testcases_{safe_title}.xlsx'
    encoded_name = urllib.parse.quote(safe_title + '.xlsx')
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded_name}'
    response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response['Pragma'] = 'no-cache'
    response['Expires'] = '0'
    wb.save(response)
    return response


def export_to_markdown(requirement_id: int) -> HttpResponse:
    """
    将指定需求下的所有测试用例导出为 Markdown 文件。
    """
    req = Requirement.objects.select_related('project').get(id=requirement_id)
    cases = TestCase.objects.filter(requirement_id=requirement_id).order_by('priority', 'category', 'id')

    lines = []
    lines.append(f'# 测试用例报告')
    lines.append(f'')
    lines.append(f'> **项目**：{req.project.name}  ')
    lines.append(f'> **需求**：{req.title}  ')
    lines.append(f'> **用例总数**：{cases.count()}  ')
    lines.append(f'')
    lines.append('---')
    lines.append('')

    # 按类别分组
    categories = cases.values_list('category', flat=True).distinct()
    for category in categories:
        category_cases = cases.filter(category=category)
        lines.append(f'## {category}（{category_cases.count()} 条）')
        lines.append('')

        for idx, case in enumerate(category_cases, start=1):
            priority_map = {'High': '🔴 高', 'Medium': '🟡 中', 'Low': '🟢 低'}
            priority_label = priority_map.get(case.priority, case.priority)

            lines.append(f'### {idx}. {case.title}')
            lines.append('')
            lines.append(f'| 属性 | 值 |')
            lines.append(f'|------|-----|')
            lines.append(f'| **优先级** | {priority_label} |')
            lines.append(f'| **类别** | {case.category} |')
            lines.append(f'| **前置条件** | {case.preconditions or "无"} |')
            lines.append(f'| **生成方式** | {"自动生成" if case.is_auto_generated else "手动编写"} |')
            lines.append('')

            lines.append('**测试步骤：**')
            for step_idx, step in enumerate(case.steps_display(), start=1):
                lines.append(f'{step_idx}. {step}')
            lines.append('')

            lines.append(f'**预期结果：** {case.expected_result}')
            lines.append('')
            lines.append('---')
            lines.append('')

    safe_title = req.title.replace('/', '_').replace('\\', '_').replace(' ', '_')[:30]
    ascii_name = f'testcases_{safe_title}.md'
    encoded_name = urllib.parse.quote(safe_title + '.md')
    # 使用 octet-stream 强制下载，禁用缓存
    response = HttpResponse(content_type='application/octet-stream')
    response['Content-Disposition'] = f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded_name}'
    response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response['Pragma'] = 'no-cache'
    response['Expires'] = '0'
    response.write('\n'.join(lines).encode('utf-8'))
    return response
