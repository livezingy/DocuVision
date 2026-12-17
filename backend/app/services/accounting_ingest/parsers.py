"""Four accounting export specs -> AccountingIngest (P-054).

Column *aliases* are configurable; canonical row field names are frozen by
pack v3 §2 and must not be renamed. Pandas/openpyxl are imported inside the
read function so test collection stays light (no eager heavy import).
"""
from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from app.services.accounting_ingest.models import AccountingIngest, ReportType, Source
from app.services.accounting_ingest.validators import (
    AccountingIngestError,
    BadNumeric,
    EmptyFile,
    MissingColumn,
    WrongFileType,
    balance,
    bucket_sum_equal,
    ensure_unique,
    numeric,
    require_columns,
)

# Canonical field -> accepted source header spellings (xero/qbo variants).
# A caller may override via `column_map`: canonical -> exact source header.
DEFAULT_ALIASES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "trial_balance": {
        "account_code": ("Account Code", "AccountCode", "Code"),
        "account_name": ("Account Name", "AccountName"),
        "debit": ("Debit",),
        "credit": ("Credit",),
    },
    "ar_ap_aging": {
        "invoice_no": ("Invoice", "Invoice No", "Invoice Number"),
        "party": ("Party", "Customer", "Supplier", "Contact"),
        "current": ("Current",),
        "bucket_30": ("30", "30 days", "1-30"),
        "bucket_60": ("60", "60 days", "31-60"),
        "bucket_90": ("90+", "90 days", "90+ days"),
        "balance": ("Balance", "Invoice Balance", "Amount Due"),
    },
    "budget": {
        "account_code": ("Account Code", "AccountCode", "Code"),
        "account_name": ("Account Name", "AccountName"),
    },
    "gl_detail": {
        "date": ("Date", "Transaction Date"),
        "account": ("Account", "Account Code", "Account Name"),
        "debit": ("Debit",),
        "credit": ("Credit",),
        "summary": ("Summary", "Description", "Memo"),
    },
}

BUDGET_PERIOD_ALIASES: Tuple[str, ...] = tuple(
    "Month " + str(month) for month in range(1, 13)
) + tuple(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
)

_SUPPORTED_SUFFIXES = {".csv", ".xlsx", ".xlsm"}


def _read_table(path: Path) -> Tuple[List[str], List[List[str]]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with open(path, newline="", encoding="utf-8-sig") as handle:
            rows = [list(row) for row in csv.reader(handle)]
    elif suffix in {".xlsx", ".xlsm"}:
        import pandas as pd

        frame = pd.read_excel(path, engine="openpyxl", dtype=str, keep_default_na=False)
        rows = [list(frame.columns)] + [list(row) for row in frame.values.tolist()]
    else:
        raise WrongFileType(f"unsupported file suffix {suffix!r}; expected csv/xlsx")

    if not rows or not [cell for cell in rows[0] if str(cell).strip()]:
        raise EmptyFile(f"{path.name}: no header row")
    header = [str(cell).strip() for cell in rows[0]]
    data = [row for row in rows[1:] if any(str(cell).strip() for cell in row)]
    if not data:
        raise EmptyFile(f"{path.name}: no data rows")
    return header, data


def _resolve_columns(
    header: List[str],
    report_type: str,
    column_map: Optional[Mapping[str, str]],
) -> Dict[str, str]:
    aliases = DEFAULT_ALIASES[report_type]
    resolved: Dict[str, str] = {}
    for field, accepted in aliases.items():
        if column_map and field in column_map:
            name = column_map[field]
            if name not in header:
                raise MissingColumn(f"{report_type}: mapped column {name!r} absent from header")
            resolved[field] = name
            continue
        match = next((candidate for candidate in accepted if candidate in header), None)
        if match is None:
            raise MissingColumn(
                f"{report_type}: cannot resolve column for {field!r} "
                f"(accepted: {', '.join(accepted)})"
            )
        resolved[field] = match
    return resolved


def _cells(row: List[str], header: List[str], columns: Mapping[str, str]) -> Dict[str, str]:
    index = {name: position for position, name in enumerate(header)}
    return {field: str(row[index[name]]).strip() for field, name in columns.items()}


def _parse_trial_balance(
    header: List[str], data: List[List[str]], columns: Mapping[str, str]
) -> Tuple[List[Dict[str, Any]], List[str]]:
    rows: List[Dict[str, Any]] = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for number, raw in enumerate(data, start=2):
        cells = _cells(raw, header, columns)
        debit = numeric(cells["debit"], field="debit", row=number)
        credit = numeric(cells["credit"], field="credit", row=number)
        total_debit += debit
        total_credit += credit
        rows.append(
            {
                "account_code": cells["account_code"],
                "account_name": cells["account_name"],
                "debit": str(debit),
                "credit": str(credit),
            }
        )
    ensure_unique((row["account_code"] for row in rows), label="trial_balance.account_code")
    balance(total_debit, total_credit)
    return rows, []


def _parse_ar_ap_aging(
    header: List[str], data: List[List[str]], columns: Mapping[str, str]
) -> Tuple[List[Dict[str, Any]], List[str]]:
    rows: List[Dict[str, Any]] = []
    buckets = ("current", "bucket_30", "bucket_60", "bucket_90")
    for number, raw in enumerate(data, start=2):
        cells = _cells(raw, header, columns)
        parts = [numeric(cells[field], field=field, row=number) for field in buckets]
        stated = numeric(cells["balance"], field="balance", row=number)
        bucket_sum_equal(parts, stated, label=f"row {number}")
        rows.append(
            {
                "invoice_no": cells["invoice_no"],
                "party": cells["party"],
                **{field: str(value) for field, value in zip(buckets, parts)},
                "balance": str(stated),
            }
        )
    ensure_unique((row["invoice_no"] for row in rows), label="ar_ap_aging.invoice_no")
    return rows, []


def _parse_budget(
    header: List[str],
    data: List[List[str]],
    columns: Mapping[str, str],
    period_columns: Optional[Iterable[str]],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    periods = list(period_columns) if period_columns else [
        name for name in BUDGET_PERIOD_ALIASES if name in header
    ]
    if not periods:
        raise AccountingIngestError("budget: no period columns resolvable")
    needed = {**columns, **{f"period_{index}": name for index, name in enumerate(periods)}}
    warnings: List[str] = []
    rows: List[Dict[str, Any]] = []
    for number, raw in enumerate(data, start=2):
        cells = _cells(raw, header, needed)
        row: Dict[str, Any] = {
            "account_code": cells["account_code"],
            "account_name": cells["account_name"],
        }
        for index, source_name in enumerate(periods):
            value = numeric(cells[f"period_{index}"], field=source_name, row=number)
            if value < 0:
                warnings.append(f"row {number}: negative budget in {source_name} ({value}) kept as-is")
            row[source_name] = str(value)
        rows.append(row)
    ensure_unique((row["account_code"] for row in rows), label="budget.account_code")
    return rows, warnings


def _parse_gl_detail(
    header: List[str], data: List[List[str]], columns: Mapping[str, str]
) -> Tuple[List[Dict[str, Any]], List[str]]:
    rows: List[Dict[str, Any]] = []
    for number, raw in enumerate(data, start=2):
        cells = _cells(raw, header, columns)
        debit = numeric(cells["debit"], field="debit", row=number)
        credit = numeric(cells["credit"], field="credit", row=number)
        if debit == 0 and credit == 0:
            raise BadNumeric(f"row {number}: gl_detail double-zero debit/credit line")
        rows.append(
            {
                "date": cells["date"],
                "account": cells["account"],
                "debit": str(debit),
                "credit": str(credit),
                "summary": cells["summary"],
            }
        )
    ensure_unique(
        (f"{row['date']}|{row['account']}|{row['summary']}" for row in rows),
        label="gl_detail.date+account+summary",
    )
    return rows, []


def parse_export(
    path: str | Path,
    *,
    source: Source,
    report_type: ReportType,
    period: str,
    currency: str,
    column_map: Optional[Mapping[str, str]] = None,
    period_columns: Optional[Iterable[str]] = None,
) -> AccountingIngest:
    """Parse one CSV/XLSX export into the frozen AccountingIngest schema."""
    target = Path(path)
    if not target.is_file():
        raise EmptyFile(f"file not found: {target}")
    header, data = _read_table(target)
    columns = _resolve_columns(header, report_type, column_map)
    require_columns(header, columns.values(), report_type=report_type)

    if report_type == "trial_balance":
        rows, warnings = _parse_trial_balance(header, data, columns)
    elif report_type == "ar_ap_aging":
        rows, warnings = _parse_ar_ap_aging(header, data, columns)
    elif report_type == "budget":
        rows, warnings = _parse_budget(header, data, columns, period_columns)
    elif report_type == "gl_detail":
        rows, warnings = _parse_gl_detail(header, data, columns)
    else:  # pragma: no cover - schema Literal guards this
        raise AccountingIngestError(f"unsupported report_type {report_type!r}")

    return AccountingIngest(
        source=source,
        report_type=report_type,
        period=period,
        currency=currency,
        rows=rows,
        warnings=warnings,
    )
