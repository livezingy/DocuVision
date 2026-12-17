"""Fail-loudly validators for accounting exports (P-054).

Zero silent correction, zero decimal guessing (IE-p079 ruling): a bad numeric
value such as ``40.7-4098MHz`` must raise BadNumeric, never be cleaned or
re-scaled. Tolerance constants are frozen by pack v3 §2.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional

BALANCE_TOLERANCE = Decimal("0.005")

_NUM_RE = re.compile(r"^[+-]?(?:\d+)(?:\.\d+)?$")


class AccountingIngestError(ValueError):
    """Base family for all accounting ingest validation failures."""


class MissingColumn(AccountingIngestError):
    """A required source column is absent from the export header."""


class BadNumeric(AccountingIngestError):
    """A numeric cell cannot be parsed without guessing a decimal point."""


class EmptyFile(AccountingIngestError):
    """The export has no header or no data rows."""


class WrongFileType(AccountingIngestError):
    """The upload suffix is not one of the supported CSV/XLSX formats."""


class UnbalancedReport(AccountingIngestError):
    """A control total (balance / aging bucket sum) breaks its invariant."""


class DuplicateRow(AccountingIngestError):
    """A duplicate business key was found where uniqueness is required."""


def numeric(value: Any, *, field: str, row: int) -> Decimal:
    """Parse a numeric cell strictly; raise BadNumeric on any ambiguity."""
    if value is None:
        raise BadNumeric(f"row {row}: {field} is empty")
    if isinstance(value, bool):
        raise BadNumeric(f"row {row}: {field} boolean is not numeric ({value!r})")
    text = str(value).strip()
    if text == "":
        raise BadNumeric(f"row {row}: {field} is empty")
    if not _NUM_RE.match(text):
        raise BadNumeric(f"row {row}: {field} bad numeric value {value!r}")
    try:
        return Decimal(text)
    except InvalidOperation as exc:  # pragma: no cover - regex guards this
        raise BadNumeric(f"row {row}: {field} bad numeric value {value!r}") from exc


def require_columns(header: Iterable[str], required: Iterable[str], *, report_type: str) -> dict[str, str]:
    """Map required canonical columns to their exact source header names."""
    available = list(header)
    missing = [column for column in required if column not in available]
    if missing:
        raise MissingColumn(f"{report_type}: missing required column(s): {', '.join(missing)}")
    return {column: column for column in required}


def balance(total_debit: Decimal, total_credit: Decimal) -> Decimal:
    """Return the signed debit-credit difference; raise if beyond tolerance."""
    difference = total_debit - total_credit
    if abs(difference) > BALANCE_TOLERANCE:
        raise UnbalancedReport(
            f"debit/credit imbalance {difference:.2f} "
            f"(debit={total_debit}, credit={total_credit}, tolerance={BALANCE_TOLERANCE})"
        )
    return difference


def bucket_sum_equal(parts: list[Decimal], stated: Decimal, *, label: str) -> None:
    """Assert aging buckets sum to the stated invoice balance."""
    total = sum(parts, Decimal("0"))
    difference = total - stated
    if abs(difference) > BALANCE_TOLERANCE:
        raise UnbalancedReport(f"{label} bucket sum {total} != balance {stated} (diff {difference:.2f})")


def ensure_unique(keys: Iterable[str], *, label: str) -> None:
    """Raise DuplicateRow on the first repeated business key."""
    seen: set[str] = set()
    for key in keys:
        if key in seen:
            raise DuplicateRow(f"{label}: duplicate key {key!r}")
        seen.add(key)


def require_non_empty(value: Optional[str], *, field: str) -> str:
    """Return a stripped non-empty string or raise the matching family error."""
    if value is None or not str(value).strip():
        raise BadNumeric(f"{field} is empty")
    return str(value).strip()
