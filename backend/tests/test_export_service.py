"""Unit tests for ExportService table banners (CSV / Markdown / XLSX).

No Paddle / GPU. CSV and Markdown are pure logic; XLSX is skipped when
pandas/openpyxl are unavailable.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from app.services.export_service import (
    ExportService,
    excel_safe_cell,
    format_table_csv_banner,
    format_table_export_title,
    table_confidence_pct,
)


def _table(
    *,
    page: Any = 16,
    confidence: Any = None,
    score: Any = None,
    data: List[List[str]] | None = None,
    rows: int = 2,
    columns: int = 2,
) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "page": page,
        "data": data if data is not None else [["H1", "H2"], ["a", "b"]],
        "rows": rows,
        "columns": columns,
    }
    if confidence is not None:
        item["confidence"] = confidence
    if score is not None:
        item["score"] = score
    return item


class TestTableConfidencePct:
    def test_ratio_rounded_to_percent(self):
        assert table_confidence_pct({"confidence": 0.87}) == 87

    def test_one_is_one_hundred(self):
        assert table_confidence_pct({"confidence": 1.0}) == 100

    def test_zero_is_zero_not_fallback(self):
        assert table_confidence_pct({"confidence": 0.0, "score": 0.9}) == 0

    def test_missing_confidence_falls_back_to_score(self):
        assert table_confidence_pct({"score": 0.5}) == 50

    def test_already_percent_score(self):
        assert table_confidence_pct({"score": 92}) == 92

    def test_neither_is_zero(self):
        assert table_confidence_pct({}) == 0

    def test_invalid_is_zero(self):
        assert table_confidence_pct({"confidence": "n/a"}) == 0


class TestTableBannerFormat:
    def test_title_and_csv_banner(self):
        table = _table(page=16, confidence=0.87)
        assert format_table_export_title(7, table) == "Table 7 (Page 16) confidence=87%"
        assert format_table_csv_banner(7, table) == "=== Table 7 (Page 16) confidence=87% ==="

    def test_score_fallback_in_banner(self):
        table = _table(page=3, score=0.5)
        assert format_table_csv_banner(2, table) == "=== Table 2 (Page 3) confidence=50% ==="

    def test_title_appends_caption(self):
        table = _table(page=16, confidence=0.87)
        table["caption"] = "Table 1: Ablation results"
        assert format_table_export_title(1, table) == (
            "Table 1 (Page 16) confidence=87% — Table 1: Ablation results"
        )
        assert format_table_csv_banner(1, table) == "=== Table 1 (Page 16) confidence=87% ==="


class TestExcelSafeCell:
    def test_plus_prefixed_text(self):
        assert excel_safe_cell("+Accuracy") == "'+Accuracy"

    def test_equals_formula(self):
        assert excel_safe_cell("=SUM(1)") == "'=SUM(1)"

    def test_numeric_minus_kept(self):
        assert excel_safe_cell("-0.5") == "-0.5"

    def test_text_minus_prefixed(self):
        assert excel_safe_cell("-Accuracy") == "'-Accuracy"

    def test_plain_unchanged(self):
        assert excel_safe_cell("hello") == "hello"


class TestExportCsvAndMarkdown:
    def test_csv_banner_per_table(self, tmp_path, monkeypatch):
        from app.core.config import settings as _settings

        monkeypatch.setattr(_settings, "OUTPUT_DIR", str(tmp_path))
        svc = ExportService()
        result = {
            "tables": [
                _table(page=16, confidence=0.87),
                _table(page=3, score=0.5, data=[["X"]], rows=1, columns=1),
            ]
        }
        path = asyncio.run(svc.to_csv(result, "t1"))
        text = open(path, encoding="utf-8-sig").read()
        assert "=== Table 1 (Page 16) confidence=87% ===" in text
        assert "=== Table 2 (Page 3) confidence=50% ===" in text
        assert "H1" in text and "a" in text

    def test_csv_escapes_plus_and_writes_caption(self, tmp_path, monkeypatch):
        from app.core.config import settings as _settings

        monkeypatch.setattr(_settings, "OUTPUT_DIR", str(tmp_path))
        svc = ExportService()
        table = _table(page=16, confidence=0.87, data=[["H", "+pos"], ["a", "b"]])
        table["caption"] = "Table 1: Ablation results"
        path = asyncio.run(svc.to_csv({"tables": [table]}, "t-plus"))
        text = open(path, encoding="utf-8-sig").read()
        assert "=== Table 1 (Page 16) confidence=87% ===" in text
        assert "Caption: Table 1: Ablation results" in text
        assert "'+pos" in text
        assert "### " not in text

    def test_markdown_heading_includes_confidence(self, tmp_path, monkeypatch):
        from app.core.config import settings as _settings

        monkeypatch.setattr(_settings, "OUTPUT_DIR", str(tmp_path))
        svc = ExportService()
        md = asyncio.run(svc.to_markdown({"tables": [_table(page=16, confidence=0.87)]}))
        assert "### Table 1 (Page 16) confidence=87%" in md

    def test_markdown_heading_includes_caption(self, tmp_path, monkeypatch):
        from app.core.config import settings as _settings

        monkeypatch.setattr(_settings, "OUTPUT_DIR", str(tmp_path))
        svc = ExportService()
        table = _table(page=16, confidence=0.87)
        table["caption"] = "Table 1: Ablation results"
        md = asyncio.run(svc.to_markdown({"tables": [table]}))
        assert "### Table 1 (Page 16) confidence=87% — Table 1: Ablation results" in md


class TestExportExcel:
    def test_xlsx_title_row(self, tmp_path, monkeypatch):
        pytest.importorskip("pandas")
        pytest.importorskip("openpyxl")
        from openpyxl import load_workbook

        from app.core.config import settings as _settings

        monkeypatch.setattr(_settings, "OUTPUT_DIR", str(tmp_path))
        svc = ExportService()
        result = {"document_info": {}, "tables": [_table(page=16, confidence=0.87)]}
        path = asyncio.run(svc.to_excel(result, "t-xlsx"))
        wb = load_workbook(path)
        ws = wb["Table_1"]
        assert ws.cell(row=1, column=1).value == "Table 1 (Page 16) confidence=87%"
        assert ws.cell(row=2, column=1).value == "H1"
        assert ws.cell(row=3, column=1).value == "a"


class TestSameSourceSameValue:
    """R-003/P-042 T4 (AC3): the batch's mapping result (``mapped_table_rows``
    + the ``mapped_table_fields`` stamp, R-003 T2) is ONE source flowing to
    three export surfaces — the Google Sheets write path (rows captured at the
    service's worksheet seam, mock level, no network), the aggregate xlsx
    MappedRows sheet, and the per-order CSV files (R-003 T5). Field-by-field
    equality across all three. All fixture data is fictional."""

    _FIELDS = ["po_number", "quantity", "unit_price", "line_total"]
    _TASKS = (("ac3-task-1", "a.png"), ("ac3-task-2", "b.png"))

    @staticmethod
    def _batch():
        from datetime import datetime

        from app.services.batch_service import (
            BatchJob,
            BatchStatus,
            BatchTask,
            TaskStatus,
        )

        def _row(idx, po, qty, price, total):
            return {
                "template": "po_line_schema",
                "source_table_index": 0,
                "page": 1,
                "row_index": idx,
                "po_number": po,
                "quantity": qty,
                "unit_price": price,
                "line_total": total,
            }

        batch = BatchJob(
            batch_id="ac3-batch",
            name="same-source",
            status=BatchStatus.COMPLETED,
            options={"table_template": "po_line_schema"},
            created_at=datetime.now(),
        )
        batch.total_tasks = 2
        t1 = BatchTask(
            task_id="ac3-task-1", file_path="/a.png", file_name="a.png", status=TaskStatus.COMPLETED
        )
        t1.result = {
            "mapped_table_fields": list(TestSameSourceSameValue._FIELDS),
            "mapped_table_rows": [
                _row(0, "PO-1001", "2", "10.50", "21.00"),
                _row(1, "PO-1002", "", "5.00", "5.00"),
            ],
        }
        t2 = BatchTask(
            task_id="ac3-task-2", file_path="/b.png", file_name="b.png", status=TaskStatus.COMPLETED
        )
        t2.result = {
            "mapped_table_fields": list(TestSameSourceSameValue._FIELDS),
            "mapped_table_rows": [_row(0, "PO-1003", "1", "7.25", "7.25")],
        }
        batch.tasks = [t1, t2]
        batch.completed_tasks = 2
        batch.failed_tasks = 0
        return batch

    class _CaptureWorksheet:
        """In-memory gspread worksheet double capturing what the service wrote."""

        def __init__(self):
            self.rows = []

        def get_all_values(self):
            return [list(r) for r in self.rows]

        def update(self, values, range_name=None, **kwargs):
            start = 0
            if range_name and range_name.startswith("A"):
                start = max(int(range_name[1:]) - 1, 0)
            while len(self.rows) < start + len(values):
                self.rows.append([])
            for offset, row_values in enumerate(values):
                self.rows[start + offset] = list(row_values)

        def append_rows(self, values, **kwargs):
            self.rows.extend([list(r) for r in values])

        def delete_rows(self, start_index, end_index=None):
            end = end_index if end_index is not None else start_index
            del self.rows[start_index - 1 : end]

    def _capture_sheets_rows(self, batch):
        """Run the real Sheets write path with the client seam stubbed; return
        the matrix the service handed to the worksheet (mock level, no net)."""
        from app.services.sheets_export_service import export_batch_to_sheets

        worksheet = self._CaptureWorksheet()

        class _Spreadsheet:
            def worksheet(self, title):
                return worksheet

        class _Client:
            def open_by_key(self, key):
                return _Spreadsheet()

        summary = export_batch_to_sheets(
            batch,
            credentials_file="C:/fake/ac3-service-account.json",
            spreadsheet_id="fake-ac3-spreadsheet",
            client_builder=lambda credentials_file: _Client(),
        )
        assert summary["appended"] == 3
        return worksheet.rows

    def test_sheets_csv_xlsx_field_by_field(self, tmp_path):
        pytest.importorskip("pandas")
        pytest.importorskip("openpyxl")
        import csv
        import io

        import pandas as pd

        from app.services.batch_export_service import build_batch_xlsx_bytes
        from app.services.per_order_export_service import export_batch_per_order

        batch = self._batch()

        # (1) Sheets — rows captured from the service write path (mock seam)
        sheet_matrix = self._capture_sheets_rows(batch)
        sheets_header = [str(c) for c in sheet_matrix[0]]
        sheets_rows = [
            dict(zip(sheets_header, (str(c) for c in row))) for row in sheet_matrix[1:]
        ]
        sheets_field_cols = [c for c in sheets_header if c not in ("batch_id", "task_id")]
        assert sheets_field_cols[0] == "file_name"
        assert sheets_field_cols[1:5] == self._FIELDS

        # (2) xlsx — aggregate workbook, MappedRows sheet read back
        payload = build_batch_xlsx_bytes(batch, mode="all")
        xlsx_df = pd.ExcelFile(io.BytesIO(payload)).parse("MappedRows")
        xlsx_cols = [str(c) for c in xlsx_df.columns.tolist()]
        assert xlsx_cols == sheets_field_cols  # same columns, same order

        # (3) csv — per-order split files (one CSV per order, T5 surface)
        export_batch_per_order(batch, str(tmp_path))
        csv_tables = {}
        for name, (task_id, _) in zip(("a.csv", "b.csv"), self._TASKS):
            with open(tmp_path / name, "r", encoding="utf-8", newline="") as fh:
                table = list(csv.reader(fh))
            csv_tables[task_id] = table
            assert [str(c) for c in table[0]] == sheets_field_cols  # set format shared

        # field-by-field: rows aligned per task (order preserved on every surface)
        def _norm(value):
            return "" if pd.isna(value) else str(value)

        def _canon(value):
            """Numeric values canonicalize to float: the xlsx round-trip
            numericises text cells ('2' -> 2.0) — a storage artifact, not a
            value change. Everything else compares as exact text."""
            s = _norm(value)
            try:
                return float(s)
            except ValueError:
                return s

        for task_id, file_name in self._TASKS:
            s_rows = [r for r in sheets_rows if r["task_id"] == task_id]
            x_rows = xlsx_df[xlsx_df["file_name"] == file_name]
            c_table = csv_tables[task_id]
            assert len(x_rows) == len(s_rows) == len(c_table) - 1
            x_records = [
                {col: _norm(v) for col, v in zip(xlsx_cols, row)}
                for row in x_rows.values.tolist()
            ]
            for idx, s_row in enumerate(s_rows):
                x_row = x_records[idx]
                c_row = {col: str(v) for col, v in zip(sheets_field_cols, c_table[idx + 1])}
                for col in sheets_field_cols:
                    assert _canon(s_row[col]) == _canon(x_row[col]) == _canon(c_row[col]), (
                        f"{task_id} row {idx} column {col}: "
                        f"sheets={s_row[col]!r} xlsx={x_row[col]!r} csv={c_row[col]!r}"
                    )

    def test_empty_mapping_rows_agrees_across_surfaces(self, tmp_path):
        pytest.importorskip("pandas")
        pytest.importorskip("openpyxl")
        import io

        import pandas as pd

        from app.services.batch_export_service import build_batch_xlsx_bytes
        from app.services.per_order_export_service import export_batch_per_order
        from app.services.sheets_export_service import export_batch_to_sheets

        batch = self._batch()
        for task in batch.tasks:
            task.result.pop("mapped_table_rows")

        # Sheets: the write is skipped, nothing reaches the worksheet
        worksheet = self._CaptureWorksheet()

        class _Spreadsheet:
            def worksheet(self, title):
                return worksheet

        class _Client:
            def open_by_key(self, key):
                return _Spreadsheet()

        summary = export_batch_to_sheets(
            batch,
            credentials_file="C:/fake/ac3-service-account.json",
            spreadsheet_id="fake-ac3-spreadsheet",
            client_builder=lambda credentials_file: _Client(),
        )
        assert summary.get("skipped") == "no mapping rows"
        assert worksheet.rows == []

        # xlsx: no MappedRows sheet
        sheets = pd.ExcelFile(io.BytesIO(build_batch_xlsx_bytes(batch, mode="all"))).sheet_names
        assert "MappedRows" not in sheets

        # csv: no per-order files
        result = export_batch_per_order(batch, str(tmp_path))
        assert result["written"] == 0
        assert list(tmp_path.iterdir()) == []


# --- P-061: single-task Sheets push — KIE_<doc_type> rows + LineItems ---


class _SheetsWorksheet:
    def __init__(self) -> None:
        self.rows: List[List[str]] = []
        self.calls: List[str] = []

    def get_all_values(self):
        return [list(r) for r in self.rows]

    def update(self, values, range_name=None, **kwargs):
        self.calls.append("update")
        self.rows = [list(r) for r in values]

    def append_rows(self, values, **kwargs):
        self.calls.append("append_rows")
        self.rows.extend([list(r) for r in values])

    def delete_rows(self, start_index, end_index=None):
        self.calls.append(f"delete_rows:{start_index}:{end_index}")
        end = end_index if end_index is not None else start_index
        del self.rows[start_index - 1 : end]


class _SheetsSpreadsheet:
    """gspread-like spreadsheet holding one worksheet per title."""

    def __init__(self) -> None:
        self.worksheets: Dict[str, _SheetsWorksheet] = {}
        self.created: List[str] = []

    def worksheet(self, title):
        import gspread

        if title not in self.worksheets:
            raise gspread.WorksheetNotFound(title)
        return self.worksheets[title]

    def add_worksheet(self, title, rows, cols, index=None):
        self.created.append(title)
        self.worksheets[title] = _SheetsWorksheet()
        return self.worksheets[title]


_CRED = "C:/fake/p061-service-account.json"
_SSID = "fake-p061-spreadsheet"
_ITEMS = [
    {"description": "Consulting", "quantity": "2", "unit_price": "60.00", "amount": "120.00"},
    {"description": {"value": "Printing", "confidence": 0.9, "presence": "present"}, "quantity": "1", "amount": "5.50"},
]


def _kie_schema_loader():
    # the exact callable the router injects (routers/tasks_content.py)
    from app.services.kie.query_fields import load_base_schema

    return load_base_schema


def _kie_result(form: str = "presence") -> Dict[str, Any]:
    """AC8 fixtures: 'presence' = model object form {value, confidence, presence};
    'hitl' = bare strings after a human correction. kie_fields_v2 carries the
    pre-correction value on purpose — the push must never read it."""
    if form == "presence":
        fields: Dict[str, Any] = {
            "invoice_number": {"value": "INV-100", "confidence": 0.98, "presence": "present"},
            "total": {"value": "125.50", "confidence": None, "presence": "uncertain"},
            "currency": {"value": "USD", "confidence": 0.95, "presence": "present"},
            "seller_name": {"value": "", "confidence": None, "presence": "not_present"},
            "items": {"value": _ITEMS, "confidence": 0.9, "presence": "present"},
            "nested_payload": {"value": {"inner": 1}, "confidence": 0.5, "presence": "present"},
        }
    else:
        fields = {
            "invoice_number": "INV-100",
            "total": "125.50",
            "currency": "USD",
            "seller_name": "",
            "items": list(_ITEMS),
            "nested_payload": {"inner": 1},
        }
    return {
        "kie_fields": fields,
        "kie_fields_v2": {"invoice_number": {"value": "INV-STALE-V2", "confidence": 0.9, "presence": "present"}},
        "kie_meta": {"resolved_document_type": "invoice", "stage": "completed"},
    }


def _push(result, spreadsheet, task_id="task-kie", loader="default", **kwargs):
    from app.services.sheets_export_service import export_task_to_sheets

    class _Client:
        def open_by_key(self, key):
            return spreadsheet

    return export_task_to_sheets(
        task_id,
        file_name=kwargs.pop("file_name", "invoice.png"),
        task_result=result,
        credentials_file=_CRED,
        spreadsheet_id=_SSID,
        client_builder=lambda credentials_file: _Client(),
        kie_schema_loader=_kie_schema_loader() if loader == "default" else loader,
        **kwargs,
    )


def _assert_no_container_literals(worksheet: _SheetsWorksheet) -> None:
    for row in worksheet.rows:
        for cell in row:
            assert not cell.startswith(("{", "[")), f"container literal in cell: {cell!r}"


def test_p061_kie_field_columns_follow_base_schema_ac2() -> None:
    """AC2 by construction: invoice 23 / receipt 14 scalar columns in schema order,
    items + output_format dropped — read from the real YAML, nothing hardcoded."""
    from app.services.sheets_export_service import kie_field_columns

    assert kie_field_columns({"a": "x", "items": [], "output_format": {}, "b": "y"}) == ["a", "b"]
    loader = _kie_schema_loader()
    invoice_cols = kie_field_columns(loader("invoice"))
    receipt_cols = kie_field_columns(loader("receipt"))
    assert len(invoice_cols) == 23 and len(receipt_cols) == 14
    assert "items" not in invoice_cols and "output_format" not in invoice_cols
    assert invoice_cols[:3] == ["invoice_number", "invoice_date", "due_date"]
    assert receipt_cols[0] == "receipt_number" and receipt_cols[-1] == "salesperson"


def test_p061_unwrap_cell_value_dual_form() -> None:
    from app.services.sheets_export_service import unwrap_cell_value

    assert unwrap_cell_value({"value": "INV-100", "confidence": 0.98, "presence": "present"}) == "INV-100"
    assert unwrap_cell_value("INV-100") == "INV-100"  # bare string (HITL correction) passes through
    assert unwrap_cell_value(None) is None
    assert unwrap_cell_value({"inner": 1}) == {"inner": 1}  # no "value" key -> untouched


@pytest.mark.parametrize("form", ["presence", "hitl"])
def test_p061_kie_rows_never_read_v2_and_never_str_dict(form: str) -> None:
    """AC8: both fixtures produce clean cells — no container literal, v1 values only."""
    spreadsheet = _SheetsSpreadsheet()
    summary = _push(_kie_result(form), spreadsheet)
    header = spreadsheet.worksheets["KIE_Invoice"].rows[0]
    rows = spreadsheet.worksheets["KIE_Invoice"].rows[1:]
    assert header[:2] == ["task_id", "file_name"] and len(header) == 2 + 23
    assert len(rows) == 1
    row = dict(zip(header, rows[0]))
    assert row["task_id"] == "task-kie" and row["file_name"] == "invoice.png"
    assert row["invoice_number"] == "INV-100" and row["total"] == "125.50" and row["currency"] == "USD"
    assert row["seller_name"] == ""
    written = {c for ws in spreadsheet.worksheets.values() for r in ws.rows for c in r}
    assert "INV-STALE-V2" not in written  # kie_fields_v2 is never the row source
    for ws in spreadsheet.worksheets.values():
        _assert_no_container_literals(ws)
    assert summary.get("skipped") is None and summary["worksheet"] == "KIE_Invoice"
    assert summary["appended"] == 3  # 1 KIE row + 2 line items
    assert [w["worksheet"] for w in summary["worksheets"]] == ["KIE_Invoice", "LineItems"]


def test_p061_line_items_union_columns() -> None:
    from app.services.sheets_export_service import LINE_ITEM_COLUMNS, build_line_item_rows

    header, rows = build_line_item_rows("t", "invoice.png", "invoice", _kie_result("presence")["kie_fields"])
    assert header == ["task_id", "file_name", "doc_type", "line_no"] + list(LINE_ITEM_COLUMNS)
    assert len(LINE_ITEM_COLUMNS) == 9 and "total_price" in LINE_ITEM_COLUMNS
    assert [r["line_no"] for r in rows] == ["1", "2"]
    assert rows[0]["description"] == "Consulting" and rows[0]["amount"] == "120.00"
    assert rows[1]["description"] == "Printing" and rows[1]["total_price"] == ""  # union col absent on invoice
    assert build_line_item_rows("t", "invoice.png", "invoice", {"currency": "USD"}) == ([], [])


def test_p061_kie_push_idempotent_rerun_ac3() -> None:
    spreadsheet = _SheetsSpreadsheet()
    first = _push(_kie_result(), spreadsheet)
    assert first["replaced_tasks"] == 0 and spreadsheet.created == ["KIE_Invoice", "LineItems"]
    second = _push(_kie_result(), spreadsheet)
    assert second["replaced_tasks"] == 1 and second["appended"] == 3
    assert len(spreadsheet.worksheets["KIE_Invoice"].rows) == 2  # header + exactly one row
    assert len(spreadsheet.worksheets["LineItems"].rows) == 3  # header + 2 items, no duplicates
    assert "MappedRows" not in spreadsheet.worksheets  # KIE rows never land in MappedRows


def test_p061_push_into_existing_tabs_with_foreign_tasks_reports_zero_replaced() -> None:
    """AC6 regression (2026-12-28 Cloud round): a push whose rows match nothing
    must report ``replaced_tasks == 0`` even when the tab already exists (a
    shared spreadsheet carries tabs written by earlier tasks of other runs).
    The old implementation returned ``len(current_task_ids)`` whenever a header
    existed, so a zero-replacement push answered 1 and tripped the probe."""
    spreadsheet = _SheetsSpreadsheet()
    first = _push(_kie_result(), spreadsheet, task_id="earlier-task")
    assert first["replaced_tasks"] == 0
    second = _push(_kie_result(), spreadsheet, task_id="new-task")
    assert second["replaced_tasks"] == 0  # nothing matched — the fix under test
    assert second["appended"] == 3  # 1 KIE row + 2 line items still appended
    kie_rows = spreadsheet.worksheets["KIE_Invoice"].rows
    assert [r[0] for r in kie_rows[1:]] == ["earlier-task", "new-task"]  # foreign row untouched
    assert len(spreadsheet.worksheets["LineItems"].rows) == 5  # header + 2 + 2


def test_p061_receipt_routes_to_kie_receipt_ac4() -> None:
    result = _kie_result("hitl")
    result["kie_meta"]["resolved_document_type"] = "receipt"
    result["kie_fields"]["receipt_number"] = "R-7"
    spreadsheet = _SheetsSpreadsheet()
    summary = _push(result, spreadsheet)
    assert spreadsheet.created == ["KIE_Receipt", "LineItems"]
    assert summary["worksheet"] == "KIE_Receipt"
    header = spreadsheet.worksheets["KIE_Receipt"].rows[0]
    assert len(header) == 2 + 14 and "receipt_number" in header
    assert dict(zip(header, spreadsheet.worksheets["KIE_Receipt"].rows[1]))["receipt_number"] == "R-7"


def test_p061_mapping_rows_and_kie_rows_never_share_a_worksheet() -> None:
    result = _kie_result("hitl")
    result["mapped_table_rows"] = [{"po_number": "PO-1", "line_total": "21.00"}]
    spreadsheet = _SheetsSpreadsheet()
    summary = _push(result, spreadsheet)
    assert spreadsheet.created == ["MappedRows", "KIE_Invoice", "LineItems"]
    assert spreadsheet.worksheets["MappedRows"].rows[0][:3] == ["batch_id", "task_id", "file_name"]
    assert spreadsheet.worksheets["MappedRows"].rows[0][3:] == ["po_number", "line_total"]  # mapping face unchanged
    assert summary["worksheet"] == "MappedRows" and summary["appended"] == 4


def test_p061_skipped_reasons_raw_output_empty_and_no_kie() -> None:
    def _never(_credentials):
        raise AssertionError("client must not be built when nothing is writable")

    from app.services.sheets_export_service import export_task_to_sheets

    raw_only = {"kie_fields": {"raw_output": "some free text"}, "kie_meta": {"resolved_document_type": "invoice"}}
    empty_kie = {"kie_fields": {}, "kie_meta": {"resolved_document_type": "invoice", "stage": "skipped_auto_doc_type"}}
    no_doc_type = {"kie_fields": {"invoice_number": "INV-1"}, "kie_meta": {}}
    for result, reason in [
        (raw_only, "no mapping rows, no kie rows"),
        (empty_kie, "no mapping rows, no kie rows"),
        (no_doc_type, "no mapping rows, no kie rows"),
        ({"view": {}}, "no mapping rows"),  # no KIE attempted -> legacy reason string unchanged
    ]:
        summary = export_task_to_sheets(
            "t", file_name="x.png", task_result=result, credentials_file=_CRED, spreadsheet_id=_SSID,
            client_builder=_never, kie_schema_loader=_kie_schema_loader(),
        )
        assert summary == {
            "task_id": "t", "worksheet": "MappedRows", "appended": 0, "replaced_tasks": 0, "skipped": reason,
        }


def test_p061_kie_worksheet_foreign_header_fails_closed() -> None:
    spreadsheet = _SheetsSpreadsheet()
    stale = _SheetsWorksheet()
    stale.rows = [["task_id", "file_name", "something_else"]]
    spreadsheet.worksheets["KIE_Invoice"] = stale
    with pytest.raises(RuntimeError, match="header mismatch"):
        _push(_kie_result(), spreadsheet)
    assert stale.rows == [["task_id", "file_name", "something_else"]]  # never clobbered


def test_p061_without_schema_loader_kie_is_not_written() -> None:
    """The loader is the router's injection: absent -> mapping rows only, KIE untouched."""
    result = _kie_result("hitl")
    result["mapped_table_rows"] = [{"po_number": "PO-1"}]
    spreadsheet = _SheetsSpreadsheet()
    summary = _push(result, spreadsheet, loader=None)
    assert spreadsheet.created == ["MappedRows"] and summary["appended"] == 1


# --- P-061: Cloud replay fixtures — AC8 真源, committed verbatim, never synthesized ---

_P061_REPLAY_DIR = Path(__file__).resolve().parent / "fixtures" / "p061_cloud"


def _cloud_replay_result(doc_type: str) -> Dict[str, Any]:
    """Real Cloud task result, 2026-12-28 02:34 round @ ``e76e245`` (artifact
    ``p4_artifacts_e76e245_20261228_023434.tar.gz``, the ruling-designated AC8
    source; see bus card ``p061-s1b-ruling-and-verification-from-agentd``)."""
    return json.loads((_P061_REPLAY_DIR / f"p4_result_kie_{doc_type}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("doc_type,scalar_cols", [("invoice", 23), ("receipt", 14)])
def test_p061_cloud_replay_fixtures_ac8(doc_type: str, scalar_cols: int) -> None:
    """AC8 replay: the committed Cloud outputs go through the same service path
    the router uses — every cell scalar text (no container literal), real
    header width, real KIE_<DocType> routing, LineItems = real items."""
    from app.services.sheets_export_service import _cell_text, unwrap_cell_value

    result = _cloud_replay_result(doc_type)
    fields = result["kie_fields"]
    assert result["kie_meta"]["resolved_document_type"] == doc_type
    assert len(fields) == scalar_cols + 1  # scalar columns + items (Cloud reading: 24 / 15)
    file_name = result["document_info"]["file_name"]

    spreadsheet = _SheetsSpreadsheet()
    summary = _push(result, spreadsheet, task_id=f"cloud-replay-{doc_type}", file_name=file_name)
    assert summary.get("skipped") is None
    tab = "KIE_" + doc_type[:1].upper() + doc_type[1:]
    assert [w["worksheet"] for w in summary["worksheets"]] == [tab, "LineItems"]

    header = spreadsheet.worksheets[tab].rows[0]
    assert header[:2] == ["task_id", "file_name"] and len(header) == 2 + scalar_cols
    rows = spreadsheet.worksheets[tab].rows[1:]
    assert len(rows) == 1
    row = dict(zip(header, rows[0]))
    assert row["file_name"] == file_name
    assert row["invoice_number"] if doc_type == "invoice" else True

    # real payload flows through unchanged: each schema cell = unwrapped field text
    for col in header[2:]:
        assert row[col] == _cell_text(unwrap_cell_value(fields.get(col))), f"cell mismatch on {col}"

    items = unwrap_cell_value(fields["items"])
    assert isinstance(items, list)
    line_items = spreadsheet.worksheets["LineItems"].rows
    assert len(line_items) == 1 + len(items)

    for ws in spreadsheet.worksheets.values():  # AC8: dict_cells == 0, same judge as the Cloud probe
        _assert_no_container_literals(ws)
