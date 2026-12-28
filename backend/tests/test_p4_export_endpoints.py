"""P-KIE-P4 W2/W3 task export endpoints.

GET  /api/v1/tasks/{task_id}/proofpack    -> proof pack zip download
POST /api/v1/tasks/{task_id}/sheets-push   -> single-task Google Sheets push
"""

from __future__ import annotations

import io
import json
import os
import zipfile
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import tasks_content


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(tasks_content.router)
    return TestClient(app)


def _fake_settings(tmp_path, **overrides):
    base = dict(
        OUTPUT_DIR=str(tmp_path / "outputs"),
        APP_VERSION="p4-test",
        GOOGLE_SERVICE_ACCOUNT_FILE="",
        GOOGLE_SHEETS_SPREADSHEET_ID="",
    )
    base.update(overrides)
    os.makedirs(base["OUTPUT_DIR"], exist_ok=True)
    return SimpleNamespace(**base)


def _task(task_id: str = "task-1") -> dict:
    return {
        "task_id": task_id,
        "status": "completed",
        "file_path": "",
        "file_name": "invoice.png",
        "options": {},
        "result": {
            "tables": [{"page": 1, "data": [["ITEM", "AMOUNT"], ["Consulting", "60.00"]]}],
            "view": {
                "fields_v2": {
                    "schema_version": 2,
                    "doc_type": "invoice",
                    "fields": {
                        "invoice_number": {"value": "INV-100", "confidence": None, "presence": "present"},
                    },
                }
            },
            "kie_validation_conservation": [
                {
                    "equation": "total == subtotal + tax_total",
                    "lhs": 110,
                    "rhs": 120,
                    "passed": False,
                    "note": "tax mismatch",
                },
            ],
            "kie_meta": {"resolved_document_type": "invoice", "items_count": 1, "stage": "completed"},
        },
    }


class _FakeExportService:
    def __init__(self, out_dir: str) -> None:
        self.out_dir = out_dir

    async def to_json(self, result, task_id, pretty=True):
        path = os.path.join(self.out_dir, f"{task_id}_result.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(result, fh)
        return path


def _write_png(tmp_path, name: str = "invoice.png"):
    from PIL import Image

    path = tmp_path / name
    Image.new("RGB", (120, 80), "white").save(str(path))
    return path


def test_proofpack_missing_task_404(monkeypatch) -> None:
    monkeypatch.setattr(tasks_content, "tasks", {})
    resp = _client().get("/api/v1/tasks/nope/proofpack")
    assert resp.status_code == 404


def test_proofpack_task_not_completed_400(tmp_path, monkeypatch) -> None:
    task = _task()
    task["status"] = "processing"
    monkeypatch.setattr(tasks_content, "tasks", {"task-1": task})
    monkeypatch.setattr(tasks_content, "settings", _fake_settings(tmp_path))
    resp = _client().get("/api/v1/tasks/task-1/proofpack")
    assert resp.status_code == 400


def test_proofpack_returns_zip(tmp_path, monkeypatch) -> None:
    task = _task()
    image = _write_png(tmp_path)
    task["file_path"] = str(image)
    settings = _fake_settings(tmp_path)
    monkeypatch.setattr(tasks_content, "tasks", {"task-1": task})
    monkeypatch.setattr(tasks_content, "settings", settings)
    monkeypatch.setattr(
        tasks_content, "export_service", _FakeExportService(settings.OUTPUT_DIR)
    )

    resp = _client().get("/api/v1/tasks/task-1/proofpack")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/zip")
    assert "invoice_task-1_proofpack.zip" in resp.headers.get("content-disposition", "")
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = set(zf.namelist())
    assert {"annotated.pdf", "report.html", "report.json", "original.png", "manifest.json"} <= names


def test_proofpack_empty_evidence_422(tmp_path, monkeypatch) -> None:
    task = _task()
    image = _write_png(tmp_path)
    task["file_path"] = str(image)
    task["result"] = {"quality": {"kie_stage": "completed"}}  # no evidence -> never silently empty
    settings = _fake_settings(tmp_path)
    monkeypatch.setattr(tasks_content, "tasks", {"task-1": task})
    monkeypatch.setattr(tasks_content, "settings", settings)
    monkeypatch.setattr(
        tasks_content, "export_service", _FakeExportService(settings.OUTPUT_DIR)
    )

    resp = _client().get("/api/v1/tasks/task-1/proofpack")
    assert resp.status_code == 422
    assert "empty proof pack" in resp.json()["detail"]


def test_sheets_push_unconfigured_credentials_409(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(tasks_content, "tasks", {"task-1": _task()})
    monkeypatch.setattr(
        tasks_content, "settings", _fake_settings(tmp_path, GOOGLE_SERVICE_ACCOUNT_FILE="")
    )
    resp = _client().post("/api/v1/tasks/task-1/sheets-push")
    assert resp.status_code == 409
    assert "not configured" in resp.json()["detail"]


def test_sheets_push_missing_spreadsheet_409(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(tasks_content, "tasks", {"task-1": _task()})
    monkeypatch.setattr(
        tasks_content,
        "settings",
        _fake_settings(tmp_path, GOOGLE_SERVICE_ACCOUNT_FILE="C:/fake/cred.json"),
    )
    resp = _client().post("/api/v1/tasks/task-1/sheets-push")
    assert resp.status_code == 409
    assert "not configured" in resp.json()["detail"]


def test_sheets_push_success(tmp_path, monkeypatch) -> None:
    from app.services import sheets_export_service

    task = _task()
    task["result"]["mapped_table_rows"] = [{"po_number": "PO-1", "line_total": "21.00"}]
    settings = _fake_settings(
        tmp_path,
        GOOGLE_SERVICE_ACCOUNT_FILE="C:/fake/cred.json",
        GOOGLE_SHEETS_SPREADSHEET_ID="sheet-abc",
    )
    monkeypatch.setattr(tasks_content, "tasks", {"task-1": task})
    monkeypatch.setattr(tasks_content, "settings", settings)

    calls: dict = {}

    def fake_export(task_id, **kwargs):
        calls["task_id"] = task_id
        calls.update(kwargs)
        return {"worksheet": kwargs.get("worksheet_name", "MappedRows"), "appended": 1, "replaced_tasks": 1}

    monkeypatch.setattr(sheets_export_service, "export_task_to_sheets", fake_export)

    resp = _client().post("/api/v1/tasks/task-1/sheets-push", json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["task_id"] == "task-1"
    assert body["appended"] == 1
    assert body["spreadsheet_id"] == "sheet-abc"
    assert body["spreadsheet_url"] == "https://docs.google.com/spreadsheets/d/sheet-abc"
    assert calls["task_id"] == "task-1"
    assert calls["credentials_file"] == "C:/fake/cred.json"
    assert calls["spreadsheet_id"] == "sheet-abc"
    # P-061: the router injects the real base-schema reader (services may not
    # import it across domains — lint_services S1b)
    from app.services.kie.query_fields import load_base_schema

    assert calls["kie_schema_loader"] is load_base_schema
    assert "cred" not in json.dumps(body).lower()  # credential material never returned


class _SheetsWorksheet:
    def __init__(self) -> None:
        self.rows: list = []

    def get_all_values(self):
        return [list(r) for r in self.rows]

    def update(self, values, range_name=None, **kwargs):
        self.rows = [list(r) for r in values]

    def append_rows(self, values, **kwargs):
        self.rows.extend([list(r) for r in values])

    def delete_rows(self, start_index, end_index=None):
        end = end_index if end_index is not None else start_index
        del self.rows[start_index - 1 : end]


class _SheetsSpreadsheet:
    def __init__(self) -> None:
        self.worksheets: dict = {}
        self.created: list = []

    def worksheet(self, title):
        import gspread

        if title not in self.worksheets:
            raise gspread.WorksheetNotFound(title)
        return self.worksheets[title]

    def add_worksheet(self, title, rows, cols, index=None):
        self.created.append(title)
        self.worksheets[title] = _SheetsWorksheet()
        return self.worksheets[title]


def _kie_task(task_id: str = "task-1") -> dict:
    task = _task(task_id)
    task["result"].pop("view", None)
    task["result"]["kie_fields"] = {
        "invoice_number": {"value": "INV-100", "confidence": 0.98, "presence": "present"},
        "total": {"value": "125.50", "confidence": None, "presence": "uncertain"},
        "currency": {"value": "USD", "confidence": 0.95, "presence": "present"},
        "items": {
            "value": [{"description": "Consulting", "quantity": "2", "unit_price": "60.00", "amount": "120.00"}],
            "confidence": 0.9,
            "presence": "present",
        },
    }
    task["result"]["kie_fields_v2"] = {"invoice_number": {"value": "INV-STALE-V2", "confidence": 0.9}}
    return task


def _sheets_client(monkeypatch, spreadsheet) -> None:
    from app.services import sheets_export_service

    class _Client:
        def open_by_key(self, key):
            return spreadsheet

    monkeypatch.setattr(sheets_export_service, "_build_client", lambda credentials_file: _Client())


def test_sheets_push_writes_kie_and_line_items_worksheets(tmp_path, monkeypatch) -> None:
    """P-061 AC1/AC2/AC8 through the real service + the router's real schema
    injection: an Invoice KIE result lands in KIE_Invoice (+ LineItems), never
    in MappedRows, with 23 schema columns and clean cells."""
    spreadsheet = _SheetsSpreadsheet()
    _sheets_client(monkeypatch, spreadsheet)
    settings = _fake_settings(
        tmp_path,
        GOOGLE_SERVICE_ACCOUNT_FILE="C:/fake/cred.json",
        GOOGLE_SHEETS_SPREADSHEET_ID="sheet-abc",
    )
    monkeypatch.setattr(tasks_content, "tasks", {"task-1": _kie_task()})
    monkeypatch.setattr(tasks_content, "settings", settings)

    resp = _client().post("/api/v1/tasks/task-1/sheets-push", json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["appended"] == 2 and body["replaced_tasks"] == 0 and body["skipped"] is None
    assert body["worksheet"] == "KIE_Invoice"
    assert body["worksheets"] == [
        {"worksheet": "KIE_Invoice", "appended": 1},
        {"worksheet": "LineItems", "appended": 1},
    ]
    assert spreadsheet.created == ["KIE_Invoice", "LineItems"]
    header, row = spreadsheet.worksheets["KIE_Invoice"].rows
    assert len(header) == 2 + 23 and header[:2] == ["task_id", "file_name"]
    written = dict(zip(header, row))
    assert written["invoice_number"] == "INV-100" and written["total"] == "125.50"
    assert "INV-STALE-V2" not in row and not any(c.startswith("{") for c in row)
    assert "cred" not in json.dumps(body).lower()


def test_sheets_push_kie_without_rows_reports_skipped_reason(tmp_path, monkeypatch) -> None:
    """P-061 乙 backend side: a KIE task with nothing writable answers 200 with
    an explicit reason — the frontend renders it as a warning, never as success."""
    spreadsheet = _SheetsSpreadsheet()
    _sheets_client(monkeypatch, spreadsheet)
    settings = _fake_settings(
        tmp_path,
        GOOGLE_SERVICE_ACCOUNT_FILE="C:/fake/cred.json",
        GOOGLE_SHEETS_SPREADSHEET_ID="sheet-abc",
    )
    task = _kie_task()
    task["result"]["kie_fields"] = {}
    monkeypatch.setattr(tasks_content, "tasks", {"task-1": task})
    monkeypatch.setattr(tasks_content, "settings", settings)

    resp = _client().post("/api/v1/tasks/task-1/sheets-push", json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["appended"] == 0 and body["skipped"] == "no mapping rows, no kie rows"
    assert body["worksheets"] == [] and spreadsheet.created == []  # Google was never written


def test_sheets_push_runtime_error_502(tmp_path, monkeypatch) -> None:
    from app.services import sheets_export_service

    settings = _fake_settings(
        tmp_path,
        GOOGLE_SERVICE_ACCOUNT_FILE="C:/fake/cred.json",
        GOOGLE_SHEETS_SPREADSHEET_ID="sheet-abc",
    )
    monkeypatch.setattr(tasks_content, "tasks", {"task-1": _task()})
    monkeypatch.setattr(tasks_content, "settings", settings)

    def boom(*args, **kwargs):
        raise RuntimeError("sheets export failed: worksheet header mismatch")

    monkeypatch.setattr(sheets_export_service, "export_task_to_sheets", boom)

    resp = _client().post("/api/v1/tasks/task-1/sheets-push", json={})
    assert resp.status_code == 502
    assert "header mismatch" in resp.json()["detail"]
