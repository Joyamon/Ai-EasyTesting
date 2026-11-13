import contextlib
import copy
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import load_workbook

import generate_excel


SCRIPT = Path(__file__).with_name("generate_excel.py")


def example_document(mode="prd"):
    source_type = "change" if mode == "code" else "requirement"
    source_id = "CHG-001" if mode == "code" else "REQ-001"
    sources = [{
        "id": source_id,
        "type": source_type,
        "description": "接受21至60岁的整数年龄",
        "location": "src/eligibility.py:is_eligible@abc123" if mode == "code" else "PRD §1",
        "status": "ready",
    }]
    source_ids = [source_id]
    if mode == "combined":
        sources.append({
            "id": "CHG-001", "type": "change", "description": "最小年龄改为21",
            "location": "src/eligibility.py:is_eligible@abc123", "status": "ready",
        })
        source_ids.append("CHG-001")
    return {
        "input_mode": mode,
        "sources": sources,
        "testcases": [{
            "id": "TC-age-001", "title": "验证年龄21被接受", "module": "年龄校验",
            "steps": "1. 输入年龄21\n2. 执行校验", "expected": "返回接受",
            "execution_result": "待确认", "priority": "P0", "source_ids": source_ids,
        }],
    }


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.input = self.root / "input.json"
        self.output = self.root / "cases.xlsx"
        self.coverage = self.root / "cases_coverage.md"

    def run_export(self, document=None, extra=(), raw=None):
        self.input.write_text(
            raw if raw is not None else json.dumps(document, ensure_ascii=False),
            encoding="utf-8",
        )
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--input", str(self.input),
             "--output", str(self.output), *extra],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )

    def assert_rejected(self, document, error_field):
        result = self.run_export(document)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("[ERROR]", result.stderr)
        self.assertIn(error_field, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.coverage.exists())

    def test_valid_export_preserves_layout_and_source_links(self):
        result = self.run_export(example_document())
        self.assertEqual(result.returncode, 0, result.stderr)
        wb = load_workbook(self.output)
        self.addCleanup(wb.close)
        ws = wb.active
        self.assertEqual((ws.max_row, ws.max_column), (3, 13))
        self.assertEqual(ws.freeze_panes, "A3")
        self.assertEqual(ws.auto_filter.ref, "A2:M3")
        self.assertEqual(ws["I3"].fill.fgColor.rgb[-6:], "FF4444")
        self.assertEqual(ws["J2"].value, "关联来源ID")
        self.assertEqual(ws["J3"].value, "REQ-001")
        self.assertEqual(ws["H3"].value, "待确认")
        self.assertIn("需求设计覆盖率", self.coverage.read_text(encoding="utf-8"))

    def test_code_only_export_does_not_require_or_invent_prd(self):
        result = self.run_export(example_document("code"))
        self.assertEqual(result.returncode, 0, result.stderr)
        wb = load_workbook(self.output)
        self.addCleanup(wb.close)
        self.assertEqual(wb.active["J3"].value, "CHG-001")
        report = self.coverage.read_text(encoding="utf-8")
        self.assertIn("src/eligibility.py:is\\_eligible@abc123", report)
        self.assertIn("| 需求设计覆盖率 | 0 | 0 | 0 | 0 | 0 | 不适用 |", report)
        self.assertNotIn("REQ-001", report)

    def test_formula_like_text_roundtrips_as_literal_text(self):
        document = example_document()
        for field, value in {"precondition": "=1+1", "remark": "=SUM(1,2)",
                             "expected": "+1", "steps": "@sample"}.items():
            document["testcases"][0][field] = value
        result = self.run_export(document)
        self.assertEqual(result.returncode, 0, result.stderr)
        wb = load_workbook(self.output, data_only=False)
        self.addCleanup(wb.close)
        for address, expected in {"D3": "=1+1", "M3": "=SUM(1,2)",
                                  "F3": "+1", "E3": "@sample"}.items():
            with self.subTest(address=address):
                self.assertEqual(wb.active[address].value, expected)
                self.assertEqual(wb.active[address].data_type, "s")

    def test_rejects_invalid_case_fields_before_writing(self):
        changes = [
            ("id", "", "id"), ("id", "not-an-id", "id"),
            ("title", " ", "title"), ("module", None, "module"),
            ("steps", ["操作"], "steps"), ("expected", "", "expected"),
            ("priority", "P9", "priority"),
            ("execution_result", "通过", "execution_result"),
            ("actual_result", "已执行", "actual_result"),
            ("source_ids", [], "source_ids"),
            ("source_ids", ["MISSING"], "source_ids"),
            ("source_ids", ["REQ-001", "REQ-001"], "source_ids"),
            ("source_ids", "REQ-001", "source_ids"),
            ("remark", "bad\x00text", "remark"),
            ("expected", "x" * 32768, "expected"),
        ]
        for field, value, error in changes:
            with self.subTest(field=field, value=repr(value)[:60]):
                document = example_document()
                document["testcases"][0][field] = value
                self.assert_rejected(document, error)

    def test_rejects_missing_required_case_fields(self):
        for field in ("id", "title", "module", "steps", "expected",
                      "execution_result", "priority", "source_ids"):
            with self.subTest(field=field):
                document = example_document()
                del document["testcases"][0][field]
                self.assert_rejected(document, field)

    def test_rejects_duplicate_case_ids_and_titles(self):
        for duplicate in ("id", "title"):
            with self.subTest(duplicate=duplicate):
                document = example_document()
                second = copy.deepcopy(document["testcases"][0])
                second.update(id="TC-age-002", title="验证年龄60被接受")
                second[duplicate] = document["testcases"][0][duplicate]
                document["testcases"].append(second)
                self.assert_rejected(document, duplicate)

    def test_rejects_invalid_document_shapes(self):
        for document, field in [
            ([], "JSON"), ({}, "input_mode"),
            ({**example_document(), "input_mode": "unknown"}, "input_mode"),
            ({**example_document(), "sources": []}, "sources"),
            ({**example_document(), "testcases": []}, "testcases"),
            ({**example_document(), "testcases": [None]}, "testcases[0]"),
            ({**example_document(), "sorces": []}, "sorces"),
        ]:
            with self.subTest(field=field):
                self.assert_rejected(document, field)

    def test_rejects_invalid_sources_and_mode_mismatch(self):
        changes = [
            ("type", "other", "type"), ("location", "", "location"),
            ("description", "", "description"), ("status", "unknown", "status"),
            ("id", "", "id"), ("status", "pending", "reason"),
            ("status", "excluded", "reason"), ("type", "change", "input_mode"),
        ]
        for field, value, error in changes:
            with self.subTest(field=field, value=value):
                document = example_document()
                document["sources"][0][field] = value
                self.assert_rejected(document, error)
        document = example_document()
        document["sources"].append(copy.deepcopy(document["sources"][0]))
        self.assert_rejected(document, "sources[1].id")
        document = example_document()
        document["input_mode"] = "combined"
        self.assert_rejected(document, "input_mode")

    def test_pending_or_excluded_source_cannot_count_as_covered(self):
        for status in ("pending", "excluded"):
            with self.subTest(status=status):
                document = example_document()
                document["sources"][0].update(status=status, reason="预期未明确")
                self.assert_rejected(document, "source_ids")

    def test_malformed_json_has_actionable_error_without_traceback(self):
        result = self.run_export(raw="{broken json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("[ERROR]", result.stderr)
        self.assertIn("JSON", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.output.exists())

    def test_existing_output_is_not_overwritten(self):
        self.output.write_bytes(b"keep existing workbook")
        result = self.run_export(example_document())
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.output.read_bytes(), b"keep existing workbook")
        self.assertFalse(self.coverage.exists())

    def test_coverage_path_cannot_overwrite_input(self):
        document = example_document()
        result = self.run_export(document, extra=("--coverage", str(self.input)))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(self.input.read_text(encoding="utf-8")), document)
        self.assertFalse(self.output.exists())

    def test_coverage_contains_full_inventory_and_honest_denominators(self):
        document = example_document("combined")
        for source_id, status, reason in [
            ("REQ-002", "ready", ""), ("REQ-003", "pending", "错误提示未定义"),
            ("REQ-004", "excluded", "用户明确排除旧版界面"),
        ]:
            document["sources"].append({
                "id": source_id, "type": "requirement", "description": "另一个需求",
                "location": "PRD §2", "status": status, "reason": reason,
            })
        document["sources"].append({
            "id": "CHG-002", "type": "change", "description": "其他变更",
            "location": "src/other.py@abc123", "status": "ready",
        })
        second = copy.deepcopy(document["testcases"][0])
        second.update(id="TC-age-002", title="验证年龄60被接受")
        document["testcases"].append(second)
        result = self.run_export(document)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.coverage.exists(), "覆盖率报告未自动生成")
        report = self.coverage.read_text(encoding="utf-8")
        self.assertIn("| 需求设计覆盖率 | 3 | 1 | 1 | 1 | 1 | 33.3% |", report)
        self.assertIn("| 变更点设计覆盖率 | 2 | 1 | 1 | 0 | 0 | 50.0% |", report)
        for value in ("REQ-001", "REQ-002", "REQ-003", "REQ-004", "CHG-001", "CHG-002",
                      "TC-age-001", "TC-age-002", "错误提示未定义", "用户明确排除旧版界面",
                      "待澄清事项", "未覆盖", "不代表代码执行覆盖率"):
            self.assertIn(value, report)

    def test_report_escapes_markdown_and_honors_custom_path(self):
        document = example_document()
        document["sources"][0]["description"] = "左|右\n下一行 <b>文本</b>"
        custom = self.root / "custom.md"
        result = self.run_export(document, extra=("--coverage", str(custom)))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = custom.read_text(encoding="utf-8")
        self.assertIn("左\\|右<br>下一行 &lt;b&gt;文本&lt;/b&gt;", report)
        self.assertFalse(self.coverage.exists())

    def test_public_contract_example_is_executable(self):
        reference = SCRIPT.parent.parent / "references" / "field-specification.md"
        examples = re.findall(r"```json\n(.*?)\n```", reference.read_text(encoding="utf-8"), re.S)
        self.assertEqual(len(examples), 1)
        document = json.loads(examples[0])
        result = self.run_export(document)
        self.assertEqual(result.returncode, 0, result.stderr)
        wb = load_workbook(self.output)
        self.addCleanup(wb.close)
        self.assertEqual(wb.active["A3"].value, document["testcases"][0]["id"])
        self.assertEqual(wb.active["J3"].value, "CHG-001")

    def test_excluded_only_requirement_denominator_is_not_one_hundred_percent(self):
        document = example_document("combined")
        document["sources"][0].update(status="excluded", reason="用户明确排除该需求")
        document["testcases"][0]["source_ids"] = ["CHG-001"]
        result = self.run_export(document)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.coverage.read_text(encoding="utf-8")
        self.assertIn("| 需求设计覆盖率 | 0 | 0 | 0 | 0 | 1 | 不适用 |", report)
        self.assertIn("用户明确排除该需求", report)

    def test_existing_report_is_preserved_without_creating_workbook(self):
        self.coverage.write_text("keep report", encoding="utf-8")
        result = self.run_export(example_document())
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.coverage.read_text(encoding="utf-8"), "keep report")
        self.assertFalse(self.output.exists())

    def test_duplicate_json_members_cannot_discard_sources_or_change_ids(self):
        document = example_document()
        full_sources = document["sources"] + [{
            "id": "REQ-002", "type": "requirement", "description": "待确认规则",
            "location": "PRD §2", "status": "pending", "reason": "预期未定义",
        }]
        raw = json.dumps(document)
        specimens = [
            ('{"sources": ' + json.dumps(full_sources) + ', ' + raw[1:], "sources"),
            (raw.replace('"id": "REQ-001"', '"id": "discarded", "id": "REQ-001"'), "id"),
        ]
        for text, key in specimens:
            with self.subTest(key=key):
                self.output = self.root / f"{key}.xlsx"
                self.coverage = self.root / f"{key}_coverage.md"
                result = self.run_export(raw=text)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("重复", result.stderr)
                self.assertIn(key, result.stderr)
                self.assertFalse(self.output.exists())
                self.assertFalse(self.coverage.exists())

    def test_report_reservation_and_write_failures_leave_no_owned_artifacts(self):
        real_open = Path.open
        for failure in ("reservation", "write"):
            with self.subTest(failure=failure):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    source = root / "input.json"
                    output = root / "output.xlsx"
                    report = root / "output_coverage.md"
                    source.write_text(json.dumps(example_document()), encoding="utf-8")

                    @contextlib.contextmanager
                    def fail_during_report_write(file):
                        with file:
                            with patch.object(file, "write", side_effect=OSError("simulated disk failure")):
                                yield file

                    def intercepted_open(path, mode="r", *args, **kwargs):
                        if path == report and mode == "x":
                            if failure == "reservation":
                                with real_open(path, "x", encoding="utf-8") as competitor:
                                    competitor.write("competing report")
                                return real_open(path, mode, *args, **kwargs)
                            return fail_during_report_write(real_open(path, mode, *args, **kwargs))
                        return real_open(path, mode, *args, **kwargs)

                    stderr, stdout = io.StringIO(), io.StringIO()
                    with patch.object(sys, "argv", [str(SCRIPT), "--input", str(source),
                                                    "--output", str(output)]):
                        with patch.object(Path, "open", intercepted_open):
                            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(stdout):
                                result = generate_excel.main()
                    self.assertEqual(result, 1)
                    self.assertIn("[ERROR]", stderr.getvalue())
                    self.assertNotIn("[OK]", stdout.getvalue())
                    self.assertFalse(output.exists(), "Failed export left an orphan workbook")
                    self.assertEqual(json.loads(source.read_text(encoding="utf-8")), example_document())
                    if failure == "reservation":
                        self.assertEqual(report.read_text(encoding="utf-8"), "competing report")
                    else:
                        self.assertFalse(report.exists(), "Failed export left a partial report")


if __name__ == "__main__":
    unittest.main()
