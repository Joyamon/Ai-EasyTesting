#!/usr/bin/env python3
"""JSON 输入契约见 references/field-specification.md 的“导出 JSON 契约”。"""

import argparse
import html
import json
from pathlib import Path
import re
import sys

try:
    from openpyxl import Workbook
    from openpyxl.styles import (
        Font, PatternFill, Alignment, Border, Side
    )
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
except ImportError:
    print("[ERROR] 需要安装 openpyxl 库。请执行：pip install openpyxl")
    sys.exit(1)


# ──── 常量 ────

HEADERS = [
    "用例编号", "测试标题", "所属模块/功能", "前置条件",
    "测试步骤", "预期结果", "实际结果", "执行结果",
    "优先级", "关联来源ID", "关联代码文件", "关联数据表", "备注"
]

FIELD_KEYS = [
    "id", "title", "module", "precondition",
    "steps", "expected", "actual_result", "execution_result",
    "priority", "source_ids", "code_files", "data_tables", "remark"
]

# 优先级颜色配置
PRIORITY_COLORS = {
    "P0": {"bg": "FF4444", "font": "FFFFFF"},
    "P1": {"bg": "FF8C00", "font": "FFFFFF"},
    "P2": {"bg": "FFD700", "font": "000000"},
    "P3": {"bg": "32CD32", "font": "FFFFFF"},
}

# 表头样式
HEADER_BG = "1F4E79"
HEADER_FONT = "FFFFFF"

# 列宽配置（最小、最大、默认）
COL_WIDTH = {"min": 12, "max": 50, "default": 18}

# 边框
THIN_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)


def check_text(value, field, required=True):
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f"{field} 必须是{'非空' if required else ''}字符串")
    if len(value) > 32767:
        raise ValueError(f"{field} 超过 Excel 单元格 32767 字符限制")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", value):
        raise ValueError(f"{field} 含不可导出的控制字符或无效 Unicode")


def check_object(value, allowed_keys, field):
    if not isinstance(value, dict):
        raise ValueError(f"{field} 必须是 JSON 对象")
    unknown = value.keys() - allowed_keys
    if unknown:
        raise ValueError(f"{field} 含未知字段 {sorted(unknown)!r}")


def validate_document(data):
    check_object(data, {"input_mode", "sources", "testcases"}, "JSON")
    mode = data.get("input_mode")
    if not isinstance(mode, str) or mode not in ("prd", "code", "combined"):
        raise ValueError("input_mode 必须是 prd、code 或 combined")
    sources = data.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("sources 必须是非空数组，包含完整的需求点/变更点清单")
    source_by_id = {}
    for index, source in enumerate(sources):
        field = f"sources[{index}]"
        check_object(source, {"id", "type", "description", "location", "status", "reason"}, field)
        for key in ("id", "type", "description", "location", "status"):
            check_text(source.get(key), f"{field}.{key}")
        if source["id"] in source_by_id:
            raise ValueError(f"{field}.id 重复")
        if source["type"] not in ("requirement", "change"):
            raise ValueError(f"{field}.type 必须是 requirement 或 change")
        if source["status"] not in ("ready", "pending", "excluded"):
            raise ValueError(f"{field}.status 必须是 ready、pending 或 excluded")
        check_text(source.get("reason", ""), f"{field}.reason", source["status"] != "ready")
        source_by_id[source["id"]] = source
    expected_types = {"prd": {"requirement"}, "code": {"change"},
                      "combined": {"requirement", "change"}}
    if {source["type"] for source in sources} != expected_types[mode]:
        raise ValueError("sources.type 与 input_mode 不匹配；combined 必须包含两种来源")

    testcases = data.get("testcases")
    if not isinstance(testcases, list) or not testcases:
        raise ValueError("testcases 必须是非空数组；仅有待澄清项时不要导出正式用例")
    seen_ids, seen_titles = set(), set()
    required = {"id", "title", "module", "steps", "expected", "execution_result", "priority"}
    for index, tc in enumerate(testcases):
        field = f"testcases[{index}]"
        check_object(tc, set(FIELD_KEYS), field)
        for key in FIELD_KEYS:
            if key != "source_ids":
                check_text(tc.get(key, ""), f"{field}.{key}", key in required)
        if not re.fullmatch(r"TC-[^\s]+-[0-9]{3,}", tc["id"]):
            raise ValueError(f"{field}.id 必须符合 TC-模块缩写-至少三位序号")
        if tc["id"] in seen_ids:
            raise ValueError(f"{field}.id 重复")
        if tc["title"] in seen_titles:
            raise ValueError(f"{field}.title 重复")
        seen_ids.add(tc["id"])
        seen_titles.add(tc["title"])
        if tc["priority"] not in PRIORITY_COLORS:
            raise ValueError(f"{field}.priority 必须是 P0、P1、P2 或 P3")
        if tc["execution_result"] != "待确认":
            raise ValueError(f"{field}.execution_result 生成时必须是待确认")
        if tc.get("actual_result", "") != "":
            raise ValueError(f"{field}.actual_result 生成时必须留空")
        links = tc.get("source_ids")
        if not isinstance(links, list) or not links:
            raise ValueError(f"{field}.source_ids 必须是非空字符串数组")
        seen_links = set()
        for link in links:
            check_text(link, f"{field}.source_ids")
            if link in seen_links:
                raise ValueError(f"{field}.source_ids 含重复来源")
            if link not in source_by_id or source_by_id[link]["status"] != "ready":
                raise ValueError(f"{field}.source_ids 只能关联 sources 中状态为 ready 的来源")
            seen_links.add(link)
        check_text(", ".join(links), f"{field}.source_ids")


def create_workbook(testcases: list) -> Workbook:
    """创建格式化的 Excel 工作簿"""
    wb = Workbook()
    ws = wb.active
    ws.title = "测试用例清单"

    # ── 第 1 行：标题行（合并单元格） ──
    title_row = 1
    ws.merge_cells(start_row=title_row, start_column=1,
                   end_row=title_row, end_column=len(HEADERS))
    title_cell = ws.cell(row=title_row, column=1, value="测试用例清单")
    title_cell.font = Font(name="微软雅黑", size=16, bold=True, color="FFFFFF")
    title_cell.fill = PatternFill(start_color="2E75B6", end_color="2E75B6", fill_type="solid")
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[title_row].height = 36

    # ── 第 2 行：表头行 ──
    header_row = 2
    header_font = Font(name="微软雅黑", size=11, bold=True, color=HEADER_FONT)
    header_fill = PatternFill(start_color=HEADER_BG, end_color=HEADER_BG, fill_type="solid")
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for col_idx, header in enumerate(HEADERS, start=1):
        cell = ws.cell(row=header_row, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = THIN_BORDER

    ws.row_dimensions[header_row].height = 30

    # ── 第 3 行起：数据行 ──
    data_start_row = 3
    content_font = Font(name="微软雅黑", size=10)
    content_align = Alignment(horizontal="left", vertical="top", wrap_text=True)

    for row_idx, tc in enumerate(testcases, start=data_start_row):
        for col_idx, key in enumerate(FIELD_KEYS, start=1):
            value = ", ".join(tc[key]) if key == "source_ids" else tc.get(key, "")
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.data_type = "s"
            cell.font = content_font
            cell.alignment = content_align
            cell.border = THIN_BORDER

        # 优先级单元格颜色标识
        priority = tc.get("priority", "")
        if priority in PRIORITY_COLORS:
            p_cell = ws.cell(row=row_idx, column=9)  # 优先级在第 9 列
            colors = PRIORITY_COLORS[priority]
            p_cell.fill = PatternFill(
                start_color=colors["bg"], end_color=colors["bg"], fill_type="solid"
            )
            p_cell.font = Font(
                name="微软雅黑", size=10, bold=True, color=colors["font"]
            )
            p_cell.alignment = Alignment(horizontal="center", vertical="top")

    # ── 冻结窗格（冻结标题行和表头行） ──
    ws.freeze_panes = f"A{data_start_row}"

    # ── 自动筛选 ──
    last_col = get_column_letter(len(HEADERS))
    last_row = data_start_row + len(testcases) - 1
    ws.auto_filter.ref = f"A{header_row}:{last_col}{max(last_row, header_row)}"

    # ── 列宽自适应 ──
    for col_idx in range(1, len(HEADERS) + 1):
        max_width = COL_WIDTH["default"]
        # 检查表头宽度
        header_width = len(HEADERS[col_idx - 1]) * 2  # 中文约占 2 字符宽
        max_width = max(max_width, header_width)

        # 检查数据宽度（采样前 50 行）
        for row_idx in range(data_start_row, min(last_row + 1, data_start_row + 50)):
            cell_value = ws.cell(row=row_idx, column=col_idx).value
            if cell_value:
                # 按行分割取最长行
                lines = str(cell_value).split("\n")
                for line in lines:
                    # 中文字符算 2，ASCII 算 1
                    width = sum(2 if ord(c) > 127 else 1 for c in line)
                    max_width = max(max_width, width)

        # 限制范围
        final_width = max(COL_WIDTH["min"], min(max_width + 2, COL_WIDTH["max"]))
        ws.column_dimensions[get_column_letter(col_idx)].width = final_width

    # ── 执行结果数据验证（下拉选择） ──
    dv = DataValidation(
        type="list",
        formula1='"待确认,通过,不通过,阻塞"',
        allow_blank=True
    )
    dv.error = "请选择有效的执行结果"
    dv.errorTitle = "无效输入"
    ws.add_data_validation(dv)
    dv.add(f"H{data_start_row}:H{max(last_row, data_start_row + 100)}")

    # ── 优先级数据验证（下拉选择） ──
    pv = DataValidation(
        type="list",
        formula1='"P0,P1,P2,P3"',
        allow_blank=True
    )
    pv.error = "请选择有效的优先级"
    pv.errorTitle = "无效输入"
    ws.add_data_validation(pv)
    pv.add(f"I{data_start_row}:I{max(last_row, data_start_row + 100)}")

    return wb


def markdown_text(value):
    text = html.escape(value).replace("\\", "\\\\").replace("|", "\\|")
    for character in ("`", "*", "_", "[", "]"):
        text = text.replace(character, "\\" + character)
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")


def generate_coverage_report(data: dict) -> str:
    testcases, sources = data["testcases"], data["sources"]
    linked_cases = {source["id"]: [] for source in sources}
    for tc in testcases:
        for source_id in tc["source_ids"]:
            linked_cases[source_id].append(tc["id"])
    lines = [
        "# 测试用例设计覆盖率报告\n",
        "覆盖率 = 已关联正式用例的来源点数 / 纳入范围的来源点数。",
        "待澄清项计入分母；排除项须有明确理由并单列，不计入分母。",
        "按来源点去重统计，不代表代码执行覆盖率，也不证明测试已通过。\n",
        "| 指标 | 分母 | 已覆盖 | 未覆盖 | 待澄清 | 排除 | 覆盖率 |",
        "|------|------|--------|--------|--------|------|--------|",
    ]
    for kind, label in (("requirement", "需求设计覆盖率"), ("change", "变更点设计覆盖率")):
        group = [source for source in sources if source["type"] == kind]
        included = [source for source in group if source["status"] != "excluded"]
        covered = sum(bool(linked_cases[source["id"]]) for source in included)
        pending = sum(source["status"] == "pending" for source in included)
        excluded = len(group) - len(included)
        uncovered = len(included) - covered - pending
        pct = f"{covered / len(included):.1%}" if included else "不适用"
        lines.append(f"| {label} | {len(included)} | {covered} | {uncovered} | "
                     f"{pending} | {excluded} | {pct} |")
    lines += [
        "\n## 来源-用例映射\n",
        "| 来源ID | 类型 | 描述 | 材料位置/版本 | 状态 | 用例ID | 原因 |",
        "|--------|------|------|---------------|------|--------|------|",
    ]
    for source in sources:
        case_ids = linked_cases[source["id"]]
        status = {"pending": "待澄清", "excluded": "排除"}.get(source["status"])
        if status is None:
            status = "已覆盖" if case_ids else "未覆盖"
        row = [source["id"], source["type"], source["description"], source["location"],
               status, ", ".join(case_ids) or "—", source.get("reason", "")]
        lines.append("| " + " | ".join(markdown_text(value) for value in row) + " |")
    lines.append("\n## 待澄清事项\n")
    pending_sources = [source for source in sources if source["status"] == "pending"]
    for source in pending_sources:
        lines.append(f"- {markdown_text(source['id'])}：{markdown_text(source['reason'])}")
    if not pending_sources:
        lines.append("无。")

    modules = {}
    for tc in testcases:
        modules.setdefault(tc["module"], {"total": 0, "P0": 0, "P1": 0, "P2": 0, "P3": 0})
        modules[tc["module"]]["total"] += 1
        modules[tc["module"]][tc["priority"]] += 1
    lines += ["\n## 按模块统计\n", "| 模块 | 总数 | P0 | P1 | P2 | P3 |",
              "|------|------|----|----|----|----|"]
    for module, stats in modules.items():
        lines.append(f"| {markdown_text(module)} | {stats['total']} | {stats['P0']} | "
                     f"{stats['P1']} | {stats['P2']} | {stats['P3']} |")
    lines.append(f"\n**总计：{len(testcases)} 条测试用例**\n")
    lines.append("## 优先级分布\n")
    for priority in PRIORITY_COLORS:
        count = sum(tc["priority"] == priority for tc in testcases)
        lines.append(f"- {priority}: {count} 条 ({count / len(testcases):.1%})")
    return "\n".join(lines) + "\n"


def reject_duplicate_members(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSON 对象含重复字段：{key!r}")
        result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser(
        description="测试用例 Excel 生成工具",
        epilog="输入 JSON 契约及完整示例：Skill 目录的 references/field-specification.md。"
               "只接受新输出路径，不覆盖已有文件。",
    )
    parser.add_argument("--input", "-i", required=True, help="输入的 JSON 文件路径")
    parser.add_argument("--output", "-o", default="testcases_output.xlsx",
                        help="输出的 Excel 文件路径（默认：testcases_output.xlsx）")
    parser.add_argument("--coverage", "-c", help="覆盖率报告路径（默认：Excel 同目录的 <文件名>_coverage.md）")
    args = parser.parse_args()
    created_paths = []

    try:
        input_path = Path(args.input).resolve()
        output_path = Path(args.output).resolve()
        coverage_path = (Path(args.coverage).resolve() if args.coverage else
                         output_path.with_name(output_path.stem + "_coverage.md"))
        if len({input_path, output_path, coverage_path}) != 3:
            raise ValueError("输入、Excel 输出和覆盖率报告路径必须互不相同")
        with input_path.open(encoding="utf-8-sig") as file:
            data = json.load(file, object_pairs_hook=reject_duplicate_members)
        validate_document(data)
        for path in (output_path, coverage_path):
            if path.exists() or path.is_symlink():
                raise ValueError(f"输出路径已存在，请选择新文件名：{path}")
            if not path.parent.is_dir():
                raise ValueError(f"输出目录不存在：{path.parent}")
        wb = create_workbook(data["testcases"])
        report = generate_coverage_report(data)
        with output_path.open("xb") as workbook_file:
            created_paths.append(output_path)
            with coverage_path.open("x", encoding="utf-8") as report_file:
                created_paths.append(coverage_path)
                wb.save(workbook_file)
                report_file.write(report)
    except json.JSONDecodeError as exc:
        print(f"[ERROR] JSON 格式错误：{exc.msg}（行 {exc.lineno}，列 {exc.colno}）", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        for path in reversed(created_paths):
            try:
                path.unlink(missing_ok=True)
            except OSError as cleanup_error:
                print(f"[ERROR] 无法清理本次未完成的产物 {path}：{cleanup_error}", file=sys.stderr)
        return 1

    print(f"[OK] Excel 已生成：{output_path}（{len(data['testcases'])} 条用例）")
    print(f"[OK] 设计覆盖率报告及待澄清事项已生成：{coverage_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
