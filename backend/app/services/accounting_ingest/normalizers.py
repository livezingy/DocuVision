"""Normalize real Xero/QBO exports into parser-ready tables (P-054).

Scope is deliberately structural: find the real header behind report preambles,
map known export spellings to frozen canonical fields, normalize accounting
number formatting (thousands separators, parenthesised negatives, blank
debit/credit), aggregate 5-bucket aging into the frozen 4-bucket schema and
derive debit/credit from QBO's signed ``Amount`` column.

No decimal guessing and no semantic repair: any value that is not a valid
number after formatting normalization is left untouched so ``validators.numeric``
still raises ``BadNumeric``.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from app.services.accounting_ingest.validators import EmptyFile, MissingColumn

_PREAMBLE_SCAN = 12
_TOTAL_PREFIXES = ("total", "totals", "grand total", "percentage of total")

_HEADER_MARKERS: Dict[str, Tuple[str, ...]] = {
    "trial_balance": (
        "Account Code", "AccountCode", "Code", "Account Name", "AccountName",
        "Account", "Full name", "Debit", "Credit",
    ),
    "ar_ap_aging": (
        "Invoice", "Invoice No", "Invoice Number", "Contact", "Customer",
        "Supplier", "Vendor", "Party", "Current",
    ),
    "budget": (
        "Account Code", "AccountCode", "Code", "Account Name", "AccountName",
        "Account", "Actual", "over Budget",
    ),
    "gl_detail": ("Date", "Transaction Date", "Transaction date", "Account", "Debit", "Credit"),
}

_NUMERIC_FIELDS: Dict[str, Tuple[str, ...]] = {
    "trial_balance": ("debit", "credit"),
    "ar_ap_aging": ("current", "bucket_30", "bucket_60", "bucket_90", "balance"),
    "gl_detail": ("debit", "credit"),
}


@dataclass
class NormalizedTable:
    """Parser-ready table plus the canonical-to-source column map."""

    header: List[str]
    data: List[List[str]]
    column_map: Dict[str, str] = field(default_factory=dict)
    period_columns: Optional[List[str]] = None


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _key(value: Any) -> str:
    return re.sub(r"\s+", " ", _text(value)).lower()


def _find(header: Sequence[str], names: Sequence[str]) -> Optional[str]:
    wanted = {_key(name) for name in names}
    for cell in header:
        if _key(cell) in wanted:
            return cell
    return None


def _index(header: Sequence[str], name: Optional[str]) -> Optional[int]:
    if name is None:
        return None
    target = _key(name)
    for position, cell in enumerate(header):
        if _key(cell) == target:
            return position
    return None


def _read_rows(path: Path) -> List[List[str]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with open(path, newline="", encoding="utf-8-sig") as handle:
            return [[_text(cell) for cell in row] for row in csv.reader(handle)]
    if suffix in {".xlsx", ".xlsm"}:
        import pandas as pd

        frame = pd.read_excel(
            path, engine="openpyxl", dtype=str, keep_default_na=False, header=None
        )
        return [[_text(cell) for cell in row] for row in frame.values.tolist()]
    from app.services.accounting_ingest.validators import WrongFileType

    raise WrongFileType(f"unsupported file suffix {suffix!r}; expected csv/xlsx")


def _find_header(rows: Sequence[Sequence[str]], report_type: str) -> int:
    markers = {_key(name) for name in _HEADER_MARKERS[report_type]}
    for position, row in enumerate(rows[:_PREAMBLE_SCAN]):
        if any(_key(cell) in markers for cell in row):
            return position
    raise MissingColumn(
        f"{report_type}: no export header found in first {_PREAMBLE_SCAN} rows"
    )


def _blank(row: Sequence[str]) -> bool:
    return not any(cell for cell in row)


def _total(row: Sequence[str]) -> bool:
    first = _key(row[0]) if row else ""
    return any(first.startswith(prefix) for prefix in _TOTAL_PREFIXES)


def _numeric(value: Any) -> str:
    text = _text(value)
    if not text:
        return "0"
    text = text.replace(",", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    return text


def _decimal(value: Any) -> Decimal:
    return Decimal(_numeric(value))


def _sum(*values: Any) -> str:
    try:
        return format(sum((_decimal(value) for value in values), Decimal("0")), "f")
    except InvalidOperation:
        return _text(values[0])


def _set_default(mapping: Dict[str, str], field_name: str, source: Optional[str]) -> None:
    if source is not None and field_name not in mapping:
        mapping[field_name] = source


def _append_column(table: NormalizedTable, name: str, values: Sequence[str]) -> str:
    if name in table.header:
        return name
    table.header.append(name)
    for row, value in zip(table.data, values):
        row.append(value)
    return name


def _flatten_two_level_tb(
    rows: Sequence[Sequence[str]], header_index: int
) -> Optional[NormalizedTable]:
    header = rows[header_index]
    subheader = rows[header_index + 1] if header_index + 1 < len(rows) else []
    debits = [i for i, cell in enumerate(subheader) if _key(cell) == "debit"]
    credits = [i for i, cell in enumerate(subheader) if _key(cell) == "credit"]
    if not debits or not credits:
        return None
    name = _find(header, ("Full name", "Account Code", "Account"))
    name_index = _index(header, name)
    if name_index is None:
        return None
    debit_index = debits[0]
    credit_index = credits[0]
    new_header = ["Full name", "Debit", "Credit"]
    data: List[List[str]] = []
    for row in rows[header_index + 2 :]:
        if _blank(row) or _total(row):
            continue
        data.append([_text(row[name_index]), _numeric(row[debit_index]), _numeric(row[credit_index])])
    return NormalizedTable(
        header=new_header,
        data=data,
        column_map={
            "account_code": "Full name",
            "account_name": "Full name",
            "debit": "Debit",
            "credit": "Credit",
        },
    )


def _normalize_trial_balance(table: NormalizedTable) -> None:
    _set_default(table.column_map, "account_code", _find(table.header, ("Account Code", "Code", "Full name")))
    _set_default(table.column_map, "account_name", _find(table.header, ("Account Name", "Account", "Full name")))
    _set_default(table.column_map, "debit", _find(table.header, ("Debit", "Debit - Year to date")))
    _set_default(table.column_map, "credit", _find(table.header, ("Credit", "Credit - Year to date")))


def _normalize_aging(table: NormalizedTable) -> None:
    party = _find(table.header, ("Contact", "Customer", "Supplier", "Vendor", "Party"))
    invoice = _find(
        table.header, ("Invoice", "Invoice No", "Invoice Number", "Invoice Date")
    )
    if invoice is None and party is not None:
        party_index = _index(table.header, party)
        invoice = _append_column(
            table, "__invoice_no", [_text(row[party_index]) for row in table.data]
        )
    _set_default(table.column_map, "invoice_no", invoice)
    _set_default(table.column_map, "party", party)

    current = _find(table.header, ("Current", "CURRENT"))
    if current is None:
        current = _append_column(table, "__current", ["0"] * len(table.data))
    _set_default(table.column_map, "current", current)

    _set_default(table.column_map, "bucket_30", _find(table.header, ("1 - 30 Days", "1 - 30", "30 days", "1-30")))
    _set_default(table.column_map, "bucket_60", _find(table.header, ("31 - 60 Days", "31 - 60", "60 days", "31-60")))

    older = _find(table.header, ("Older", "91 AND OVER", "90+ days"))
    middle = _find(table.header, ("61 - 90 Days", "61 - 90"))
    if older is not None and middle is not None:
        middle_index = _index(table.header, middle)
        older_index = _index(table.header, older)
        bucket_90 = _append_column(
            table,
            "__bucket_90",
            [_sum(row[middle_index], row[older_index]) for row in table.data],
        )
    else:
        bucket_90 = _find(table.header, ("90+", "90+ days", "61 - 90 Days", "61 - 90"))
    _set_default(table.column_map, "bucket_90", bucket_90)

    _set_default(
        table.column_map,
        "balance",
        _find(table.header, ("Total", "Balance", "Invoice Balance", "Amount Due")),
    )


def _normalize_budget(table: NormalizedTable) -> None:
    qbo_total = _find(table.header, ("over Budget",)) is not None
    code = _find(table.header, ("Account Code", "Code", "Account"))
    name = _find(table.header, ("Account Name", "Account"))
    if (
        qbo_total
        and code is None
        and name is None
        and table.header
        and not _text(table.header[0])
    ):
        # Real QBO Budget vs. Actuals (Total) leaves the account column header
        # cell empty while data rows carry the account name in column 0
        # (agentD channel-scan 2026-12-18, Decipher structure). account_code
        # falls back to the same column (two-level TB flatten precedent).
        table.header[0] = "Account Name"
        code = name = "Account Name"
    _set_default(table.column_map, "account_code", code)
    _set_default(table.column_map, "account_name", name)
    if table.period_columns is None:
        if qbo_total:
            # Total-budget layout: keep only the primary budget measure; the
            # derived "over Budget" and ratio "% of Budget" columns are not
            # period columns (a "%" value would fail numeric fail-loudly).
            budget_column = _find(table.header, ("Budget",))
            table.period_columns = [budget_column] if budget_column else None
        else:
            table.period_columns = [
                cell for cell in table.header if re.search(r"\bBudget\b", cell, re.I)
            ]


def _normalize_gl_detail(table: NormalizedTable) -> None:
    _set_default(table.column_map, "date", _find(table.header, ("Date", "Transaction date", "Transaction Date")))
    account = _find(table.header, ("Account", "Related account", "Distribution account", "Item split account full name"))
    _set_default(table.column_map, "account", account)
    _set_default(table.column_map, "summary", _find(table.header, ("Summary", "Description", "Memo", "Memo/Description")))

    debit = _find(table.header, ("Debit",))
    credit = _find(table.header, ("Credit",))
    amount = _find(table.header, ("Amount",))
    if debit is None and credit is None and amount is not None:
        amount_index = _index(table.header, amount)
        debit = _append_column(table, "__debit", ["0"] * len(table.data))
        credit = _append_column(table, "__credit", ["0"] * len(table.data))
        debit_index = _index(table.header, debit)
        credit_index = _index(table.header, credit)
        filtered: List[List[str]] = []
        for row in table.data:
            raw = _text(row[amount_index])
            if not raw:
                continue
            value = _sum(raw)
            try:
                if Decimal(value) == 0:
                    continue
            except InvalidOperation:
                pass
            negative = value.startswith("-")
            row[debit_index] = "0" if negative else value
            row[credit_index] = value.lstrip("-") if negative else "0"
            filtered.append(row)
        table.data = filtered
    elif debit is not None and credit is not None:
        debit_index = _index(table.header, debit)
        credit_index = _index(table.header, credit)
        table.data = [
            row
            for row in table.data
            if _text(row[debit_index]) or _text(row[credit_index])
        ]
    _set_default(table.column_map, "debit", debit)
    _set_default(table.column_map, "credit", credit)


def _apply_number_formatting(table: NormalizedTable, report_type: str) -> None:
    sources: List[str] = []
    for canonical in _NUMERIC_FIELDS.get(report_type, ()):
        source = table.column_map.get(canonical)
        if source:
            sources.append(source)
    if report_type == "budget":
        sources.extend(table.period_columns or [])
    for source in dict.fromkeys(sources):
        position = _index(table.header, source)
        if position is None:
            continue
        for row in table.data:
            row[position] = _numeric(row[position])


def normalize_table(
    path: str | Path,
    report_type: str,
    column_map: Optional[Mapping[str, str]] = None,
    period_columns: Optional[Sequence[str]] = None,
) -> NormalizedTable:
    """Return a parser-ready table for one real or synthetic export."""
    target = Path(path)
    rows = _read_rows(target)
    if not rows:
        raise EmptyFile(f"{target.name}: no header row")
    header_index = _find_header(rows, report_type)

    table: Optional[NormalizedTable] = None
    if report_type == "trial_balance":
        table = _flatten_two_level_tb(rows, header_index)
    if table is None:
        table = NormalizedTable(
            header=[_text(cell) for cell in rows[header_index]],
            data=[
                [_text(cell) for cell in row]
                for row in rows[header_index + 1 :]
                if not _blank(row) and not _total(row)
            ],
            column_map=dict(column_map or {}),
            period_columns=list(period_columns) if period_columns else None,
        )

    if report_type == "trial_balance":
        _normalize_trial_balance(table)
    elif report_type == "ar_ap_aging":
        _normalize_aging(table)
    elif report_type == "budget":
        _normalize_budget(table)
    elif report_type == "gl_detail":
        _normalize_gl_detail(table)

    _apply_number_formatting(table, report_type)
    return table
