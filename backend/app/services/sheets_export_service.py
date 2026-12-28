"""Google Sheets direct-write for batch exports (R-003/P-042 T1+T3, AC2).

Binds to ``batch.completed``: the routers layer composes this service into the
batch ``on_complete`` closure (``routers/batch.py`` — the same injection
pattern that dissolved the batch->infra frozen edge; routers may import any
service), so the whole batch's mapping-result rows land in the target
worksheet once the batch finishes, each row carrying ``task_id``.

Idempotency (AC2): rows are upserted per ``task_id`` — when the same task
re-runs (``retry_failed_tasks`` -> resume -> ``batch.completed`` fires again),
that task's existing rows are replaced in place and never duplicated.
``BatchTask.task_id`` is a uuid4 (``batch_service.py:125``), so rewrites from
different batches sharing a worksheet can never collide.

Credentials: injected as a parameter (service-account JSON *path* only). The
real value lives in the operator's local ``.env``
(``GOOGLE_SERVICE_ACCOUNT_FILE`` / ``GOOGLE_APPLICATION_CREDENTIALS`` alias)
and never enters the repo, logs, return values or exception text (kernel red
line): client/wrapping errors are re-raised as sanitized ``RuntimeError`` with
the original context dropped (``from None``). ``gspread`` is imported lazily
so the services layer imports clean without it. The gspread client gets an
explicit requests timeout (``HTTPClient.set_timeout``; 6.2.1 defaults to
``None`` = unbounded) so a hung endpoint cannot stall the calling thread —
the dispatch runs off the event loop via ``asyncio.to_thread``
(``routers/batch.py``), where an unbounded hang would still leak a worker
thread per batch.

Row source: the mapping result (``mapped_table_rows``, T2 stamp honored) —
the same rows the MappedRows xlsx face carries, with identity columns
``batch_id`` / ``task_id`` / ``file_name`` prepended, so the T4
same-source-same-value comparison lines up field by field.

Single-task push (P-061): the task's KIE result is written too — ``kie_fields`` v1
becomes one row in ``KIE_<doc_type>`` (columns = the base schema's scalar keys) and its
line items become rows in ``LineItems``; KIE rows never share a worksheet with mapping
rows (``_upsert_rows`` fails closed on a foreign header). The schema loader is injected
by the caller (``routers/tasks_content.py`` passes ``kie.query_fields.load_base_schema``):
services may not import across domains (``lint_services.py`` S1b, allowlist frozen at 0).
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from app.services.batch_service import BatchJob, BatchTask, TaskStatus

__all__ = [
    "DEFAULT_WORKSHEET",
    "SheetsNotConfiguredError",
    "build_sheets_rows",
    "build_task_sheets_rows",
    "build_kie_field_rows",
    "build_line_item_rows",
    "kie_field_columns",
    "unwrap_cell_value",
    "export_batch_to_sheets",
    "export_task_to_sheets",
    "push_task_to_sheets_summary",
]

# Identity columns always first; field columns follow in mapping-result order.
_IDENTITY_COLUMNS = ("batch_id", "task_id", "file_name")
DEFAULT_WORKSHEET = "MappedRows"
# P-061 KIE faces: KIE_<doc_type> main sheet (one row per task) + LineItems.
KIE_WORKSHEET_PREFIX = "KIE_"
LINE_ITEMS_WORKSHEET = "LineItems"
_KIE_IDENTITY_COLUMNS = ("task_id", "file_name")
_LINE_ITEM_IDENTITY_COLUMNS = ("task_id", "file_name", "doc_type", "line_no")
_KIE_NON_FIELD_KEYS = ("items", "output_format")  # schema keys that are not scalar fields
# Column union of invoice items (8 keys) and receipt items (adds total_price).
LINE_ITEM_COLUMNS = (
    "description", "quantity", "unit", "unit_price", "tax", "amount",
    "total_price", "product_code", "item_date",
)

# Per-call HTTPS cap (connect, read) seconds, via HTTPClient.set_timeout.
# gspread 6.2.1 defaults to None = requests' unbounded wait; without this a
# hung endpoint leaks one blocked thread per batch (review round 1).
_GSPREAD_REQUEST_TIMEOUT_SECONDS = (10, 60)

# Test seam: builds the gspread client from the credential file path.
ClientBuilder = Callable[[str], Any]
# Injected base-schema reader (kie.query_fields.load_base_schema at the router).
SchemaLoader = Callable[[str], Dict[str, Any]]


def build_sheets_rows(batch: BatchJob) -> Tuple[List[str], List[Dict[str, str]]]:
    """(header, rows) for the Sheets export from the batch's mapping result.

    Column order: identity columns first, then the mapping-result field
    columns (``mapped_table_fields`` stamp wins; legacy first-seen order
    otherwise — identical to the MappedRows xlsx face). Completed tasks only;
    empty when the batch produced no mapping rows.
    """
    # same-domain family reuse (batch): the export face's column derivation.
    from app.services.batch_export_service import _mapped_rows_columns

    plain: List[Dict[str, Any]] = []
    keyed: List[Tuple[BatchTask, Dict[str, Any]]] = []
    for task in batch.tasks:
        if task.status != TaskStatus.COMPLETED or not isinstance(task.result, dict):
            continue
        mapped = task.result.get("mapped_table_rows")
        if not isinstance(mapped, list):
            continue
        for entry in mapped:
            if isinstance(entry, dict):
                row = dict(entry)
                row["file_name"] = task.file_name
                plain.append(row)
                keyed.append((task, row))

    if not plain:
        return [], []
    field_columns = [c for c in _mapped_rows_columns(batch, plain) if c != "file_name"]
    header: List[str] = list(_IDENTITY_COLUMNS) + field_columns

    rows: List[Dict[str, str]] = []
    for task, row in keyed:
        out: Dict[str, str] = {
            "batch_id": batch.batch_id,
            "task_id": task.task_id,
            "file_name": task.file_name,
        }
        for col in field_columns:
            value = row.get(col, "")
            out[col] = "" if value is None else str(value)
        rows.append(out)
    return header, rows


class _TaskColumnsView:
    """Minimal duck-typed view for ``batch_export_service._mapped_rows_columns``:
    that helper only reads ``batch.tasks[*].result['mapped_table_fields']``."""

    def __init__(self, result: Optional[Dict[str, Any]]) -> None:
        self.tasks = [self]
        self.result = result


def build_task_sheets_rows(
    task_id: str, file_name: str, result: Optional[Dict[str, Any]]
) -> Tuple[List[str], List[Dict[str, str]]]:
    """(header, rows) for a single task's mapping result (P-KIE-P4 W3).

    Same row source and column order as ``build_sheets_rows`` (T2 stamp wins,
    legacy first-seen order otherwise), in 1-task form: identity columns
    ``batch_id`` (empty — a single-task push has no batch) / ``task_id`` /
    ``file_name``, then the mapping-result field columns.
    """
    # same-domain family reuse (batch): the export face's column derivation.
    from app.services.batch_export_service import _mapped_rows_columns

    result_dict = result if isinstance(result, dict) else {}
    mapped = result_dict.get("mapped_table_rows")
    if not isinstance(mapped, list):
        return [], []

    plain: List[Dict[str, Any]] = []
    for entry in mapped:
        if isinstance(entry, dict):
            row = dict(entry)
            row["file_name"] = file_name
            plain.append(row)
    if not plain:
        return [], []

    field_columns = [
        c for c in _mapped_rows_columns(_TaskColumnsView(result_dict), plain) if c != "file_name"
    ]
    header: List[str] = list(_IDENTITY_COLUMNS) + field_columns
    rows: List[Dict[str, str]] = []
    for row in plain:
        out: Dict[str, str] = {"batch_id": "", "task_id": task_id, "file_name": file_name}
        for col in field_columns:
            value = row.get(col, "")
            out[col] = "" if value is None else str(value)
        rows.append(out)
    return header, rows


def unwrap_cell_value(value: Any) -> Any:
    """v1/v2 dual-form unwrap: ``{"value": ...}`` -> inner value, bare scalars pass
    through. Same semantics as ``kie.field_merge._unwrap_value``, kept in-domain on
    purpose (S1b: a batch -> kie import is an ERROR)."""
    if isinstance(value, dict) and "value" in value:
        return value["value"]
    return value


def _cell_text(value: Any) -> str:
    """Scalar -> ``str``; None -> ``""``; a dict / list that survived the unwrap ->
    ``""`` — a container literal never lands in a cell (P-061 AC8: no ``str(dict)``)."""
    if value is None or isinstance(value, (dict, list)):
        return ""
    return str(value)


def kie_field_columns(schema: Dict[str, Any]) -> List[str]:
    """Base-schema scalar keys in schema order (``items`` / ``output_format`` dropped)."""
    return [str(key) for key in schema if key not in _KIE_NON_FIELD_KEYS]


def build_kie_field_rows(task_id: str, file_name: str, doc_type: str, fields: Dict[str, Any], columns: List[str]) -> Tuple[List[str], List[Dict[str, str]]]:
    """(header, one row) for ``KIE_<doc_type>`` from ``kie_fields`` v1 — never
    ``kie_fields_v2``: HITL corrections land in v1 only."""
    header = list(_KIE_IDENTITY_COLUMNS) + list(columns)
    row: Dict[str, str] = {"task_id": task_id, "file_name": file_name}
    for col in columns:
        row[col] = _cell_text(unwrap_cell_value(fields.get(col)))
    return header, [row]


def build_line_item_rows(task_id: str, file_name: str, doc_type: str, fields: Dict[str, Any]) -> Tuple[List[str], List[Dict[str, str]]]:
    """(header, rows) for ``LineItems``: one row per ``kie_fields["items"]`` entry
    (v2 object form ``{"value": rows}`` unwrapped first); no items -> no table."""
    items = unwrap_cell_value(fields.get("items"))
    if not isinstance(items, list):
        return [], []
    header = list(_LINE_ITEM_IDENTITY_COLUMNS) + list(LINE_ITEM_COLUMNS)
    rows: List[Dict[str, str]] = []
    for line_no, item in enumerate(items, start=1):
        if isinstance(item, dict):
            row: Dict[str, str] = {"task_id": task_id, "file_name": file_name, "doc_type": doc_type, "line_no": str(line_no)}
            for col in LINE_ITEM_COLUMNS:
                row[col] = _cell_text(unwrap_cell_value(item.get(col)))
            rows.append(row)
    return (header, rows) if rows else ([], [])


def _kie_tables(task_id: str, file_name: str, result: Dict[str, Any], schema_loader: Optional[SchemaLoader]) -> Tuple[List[Tuple[str, List[str], List[Dict[str, str]]]], bool]:
    """(tables, kie_attempted) for the single-task push: tables are ``(worksheet_name,
    header, rows)`` in write order — ``KIE_<doc_type>`` (first letter upper-cased:
    invoice -> KIE_Invoice) first, ``LineItems`` only when the task carries line items.
    A ``raw_output``-only fallback or an unresolvable doc type / schema -> no tables."""
    fields = result.get("kie_fields")
    attempted = schema_loader is not None and isinstance(fields, dict)
    if not attempted or not fields or set(fields) == {"raw_output"}:
        return [], attempted
    meta = result.get("kie_meta")
    doc_type = str(meta.get("resolved_document_type") or "").strip() if isinstance(meta, dict) else ""
    if not doc_type:
        return [], True
    try:
        schema = schema_loader(doc_type)
    except ValueError:  # unknown doc type / invalid schema -> nothing writable
        return [], True
    columns = kie_field_columns(schema) if isinstance(schema, dict) else []
    if not columns:
        return [], True
    header, rows = build_kie_field_rows(task_id, file_name, doc_type, fields, columns)
    tables: List[Tuple[str, List[str], List[Dict[str, str]]]] = [(f"{KIE_WORKSHEET_PREFIX}{doc_type[:1].upper()}{doc_type[1:]}", header, rows)]
    li_header, li_rows = build_line_item_rows(task_id, file_name, doc_type, fields)
    if li_rows:
        tables.append((LINE_ITEMS_WORKSHEET, li_header, li_rows))
    return tables, True


def _open_client(builder: ClientBuilder, credentials_file: str) -> Any:
    """Build the gspread client; failures are sanitized so credential-file
    paths / contents can never surface in error text."""
    try:
        return builder(credentials_file)
    except RuntimeError:
        raise
    except Exception as exc:  # noqa: BLE001 — sanitized on purpose (credential red line)
        raise RuntimeError(
            f"sheets export failed: gspread client error ({type(exc).__name__})"
        ) from None


def _ensure_worksheet(
    spreadsheet: Any,
    worksheet_name: str,
    header: List[str],
) -> Tuple[Any, bool]:
    """Return (worksheet, created). Creates a generous grid when missing."""
    import gspread

    try:
        return spreadsheet.worksheet(worksheet_name), False
    except gspread.WorksheetNotFound:
        pass
    except Exception as exc:  # noqa: BLE001 — sanitized (credential red line)
        raise RuntimeError(
            f"sheets export failed: worksheet lookup error ({type(exc).__name__})"
        ) from None
    try:
        created = spreadsheet.add_worksheet(
            worksheet_name, rows=1000, cols=max(len(header) + 8, 26)
        )
    except Exception as exc:  # noqa: BLE001 — sanitized
        raise RuntimeError(
            f"sheets export failed: worksheet create error ({type(exc).__name__})"
        ) from None
    return created, True


def _upsert_rows(
    worksheet: Any,
    header: List[str],
    rows: List[Dict[str, str]],
) -> Dict[str, Any]:
    """Task-scoped upsert (AC2): existing rows whose ``task_id`` cell matches
    a task of this export are replaced (bottom-up deletion), the fresh rows
    are appended. Fresh/empty sheets get header+rows in one write. A foreign
    header fails closed — never guess, never clobber. ``replaced_tasks``
    counts the tasks whose rows were actually replaced (0 if nothing matched)."""
    matrix = [[row[c] for c in header] for row in rows]
    existing = worksheet.get_all_values()
    existing_header = [str(c).strip() for c in existing[0]] if existing else []
    if not any(existing_header):
        worksheet.update(values=[header] + matrix, range_name="A1")
        return {"appended": len(matrix), "replaced_tasks": 0, "created_header": True}

    if existing_header[: len(header)] != header:
        raise RuntimeError(
            "sheets export failed: worksheet header mismatch — align the "
            "sheet with the batch mapping template or use a fresh worksheet"
        )

    key_index = header.index("task_id")
    current_task_ids = {row["task_id"] for row in rows}
    stale, replaced = [], set()  # stale = 1-based sheet rows; data starts at 2
    for sheet_index, sheet_row in enumerate(existing[1:], start=2):
        cell = str(sheet_row[key_index]).strip() if key_index < len(sheet_row) else ""
        if cell in current_task_ids:
            stale.append(sheet_index)
            replaced.add(cell)
    for sheet_index in sorted(stale, reverse=True):
        worksheet.delete_rows(sheet_index)
    worksheet.append_rows(matrix)
    return {
        "appended": len(matrix),
        "replaced_tasks": len(replaced),
        "created_header": False,
    }


def export_batch_to_sheets(
    batch: BatchJob,
    *,
    credentials_file: str,
    spreadsheet_id: str,
    worksheet_name: str = DEFAULT_WORKSHEET,
    client_builder: Optional[ClientBuilder] = None,
) -> Dict[str, Any]:
    """Upsert the batch's mapping-result rows into the target worksheet.

    Credentials travel by parameter only and are never logged / returned /
    embedded in errors. Batches without mapping rows are a no-op (summary
    carries ``skipped``). Returns a summary dict with no credential material.
    """
    if not str(credentials_file or "").strip():
        raise RuntimeError("sheets export failed: no service-account credentials configured")
    if not str(spreadsheet_id or "").strip():
        raise RuntimeError("sheets export failed: no target spreadsheet configured")

    header, rows = build_sheets_rows(batch)
    if not header:
        return {
            "worksheet": worksheet_name,
            "appended": 0,
            "replaced_tasks": 0,
            "skipped": "no mapping rows",
        }

    builder: ClientBuilder = client_builder or _build_client
    client = _open_client(builder, credentials_file)
    spreadsheet = client.open_by_key(spreadsheet_id)
    worksheet, created = _ensure_worksheet(spreadsheet, worksheet_name, header)
    summary = _upsert_rows(worksheet, header, rows)
    summary.update({"worksheet": worksheet_name, "created_worksheet": created})
    return summary


def export_task_to_sheets(
    task_id: str,
    *,
    file_name: str,
    task_result: Optional[Dict[str, Any]],
    credentials_file: str,
    spreadsheet_id: str,
    worksheet_name: str = DEFAULT_WORKSHEET,
    client_builder: Optional[ClientBuilder] = None,
    kie_schema_loader: Optional[SchemaLoader] = None,
) -> Dict[str, Any]:
    """Upsert one task's rows into the target spreadsheet (W3 + P-061).

    Single-task form of ``export_batch_to_sheets``: mapping-result rows go to
    ``worksheet_name`` (same row mapping and ``task_id``-scoped idempotent upsert);
    the KIE result goes to ``KIE_<doc_type>`` (+ ``LineItems``) when ``kie_schema_loader``
    is injected and the task carries ``kie_fields``. Each worksheet is upserted on its
    own — a foreign header on any of them fails closed (an earlier worksheet may already
    be written; a re-push heals it). Credentials travel by parameter only and are never
    logged / returned / embedded in errors. Nothing writable -> no-op (``skipped``).
    """
    if not str(credentials_file or "").strip():
        raise RuntimeError("sheets export failed: no service-account credentials configured")
    if not str(spreadsheet_id or "").strip():
        raise RuntimeError("sheets export failed: no target spreadsheet configured")

    header, rows = build_task_sheets_rows(task_id, file_name, task_result)
    result_dict = task_result if isinstance(task_result, dict) else {}
    kie_tables, kie_attempted = _kie_tables(task_id, file_name, result_dict, kie_schema_loader)
    if not header and not kie_tables:
        reasons = ["no mapping rows"] + (["no kie rows"] if kie_attempted else [])
        return {
            "task_id": task_id,
            "worksheet": worksheet_name,
            "appended": 0,
            "replaced_tasks": 0,
            "skipped": ", ".join(reasons),
        }

    builder: ClientBuilder = client_builder or _build_client
    client = _open_client(builder, credentials_file)
    spreadsheet = client.open_by_key(spreadsheet_id)
    writes = ([(worksheet_name, header, rows)] if header else []) + kie_tables
    summary: Dict[str, Any] = {"task_id": task_id, "appended": 0, "replaced_tasks": 0, "worksheets": []}
    for index, (name, table_header, table_rows) in enumerate(writes):
        worksheet, created = _ensure_worksheet(spreadsheet, name, table_header)
        upsert = _upsert_rows(worksheet, table_header, table_rows)
        summary["appended"] += upsert["appended"]
        # one task per push: 0 or 1 regardless of how many worksheets carried it
        summary["replaced_tasks"] = max(summary["replaced_tasks"], upsert["replaced_tasks"])
        summary["worksheets"].append({"worksheet": name, "appended": upsert["appended"]})
        if index == 0:  # headline worksheet = first written (mapping rows first)
            summary.update({"worksheet": name, "created_worksheet": created})
    return summary


def _build_client(credentials_file: str) -> Any:
    """Lazily import gspread and build the service-account client with an
    explicit per-call timeout (real path; tests monkeypatch this seam — no
    network in unit tests)."""
    import gspread

    client = gspread.service_account(filename=credentials_file)
    client.http_client.set_timeout(_GSPREAD_REQUEST_TIMEOUT_SECONDS)
    return client


class SheetsNotConfiguredError(RuntimeError):
    """Missing credentials or target spreadsheet → HTTP 409 not-configured."""


def push_task_to_sheets_summary(
    task_id: str,
    *,
    file_name: str,
    task_result: Optional[Dict[str, Any]],
    payload: Optional[Dict[str, Any]] = None,
    credentials_file: Optional[str] = None,
    default_spreadsheet_id: Optional[str] = None,
    kie_schema_loader: Optional[SchemaLoader] = None,
) -> Dict[str, Any]:
    """HTTP-ready single-task Sheets push summary (P-KIE-P4 W3 + P-061).

    Validates credentials / target spreadsheet (``SheetsNotConfiguredError`` →
    409; export failures stay ``RuntimeError`` → 502) and returns the JSON body
    with ``spreadsheet_url`` derived from the id (never credential material);
    ``kie_schema_loader`` (injected by the router) enables the KIE worksheets.
    """
    credentials = str(credentials_file or "").strip()
    if not credentials:
        raise SheetsNotConfiguredError(
            "Sheets export not configured: missing GOOGLE_SERVICE_ACCOUNT_FILE credentials"
        )
    body = payload if isinstance(payload, dict) else {}
    spreadsheet_id = str(
        body.get("spreadsheet_id") or default_spreadsheet_id or ""
    ).strip()
    if not spreadsheet_id:
        raise SheetsNotConfiguredError(
            "Sheets export not configured: no target spreadsheet "
            "(set GOOGLE_SHEETS_SPREADSHEET_ID or pass spreadsheet_id)"
        )
    worksheet_name = str(body.get("worksheet") or "").strip() or DEFAULT_WORKSHEET
    summary = export_task_to_sheets(
        task_id,
        file_name=file_name,
        task_result=task_result,
        credentials_file=credentials,
        spreadsheet_id=spreadsheet_id,
        worksheet_name=worksheet_name,
        kie_schema_loader=kie_schema_loader,
    )
    return {
        "task_id": task_id,
        "spreadsheet_id": spreadsheet_id,
        "spreadsheet_url": f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}",
        "worksheet": summary.get("worksheet", worksheet_name),
        "appended": summary.get("appended", 0),
        "replaced_tasks": summary.get("replaced_tasks", 0),
        "skipped": summary.get("skipped"),
        "worksheets": summary.get("worksheets", []),
    }
