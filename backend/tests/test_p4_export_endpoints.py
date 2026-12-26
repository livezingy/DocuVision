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
    assert "cred" not in json.dumps(body).lower()  # credential material never returned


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
