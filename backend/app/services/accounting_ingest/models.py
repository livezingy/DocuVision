"""AccountingIngest schema contract (P-054).

Field names are frozen by pack v3 §2. ``extra="forbid"`` keeps the contract
fail-closed: an unknown field is a contract error, never silently dropped.
Warnings stay independent of rows (review-01 P2-3).
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal

from pydantic import BaseModel, ConfigDict, field_validator

Source = Literal["xero", "qbo"]
ReportType = Literal["trial_balance", "ar_ap_aging", "budget", "gl_detail"]

SOURCES: tuple[str, str] = ("xero", "qbo")
REPORT_TYPES: tuple[str, str, str, str] = (
    "trial_balance",
    "ar_ap_aging",
    "budget",
    "gl_detail",
)


class AccountingIngest(BaseModel):
    """Normalized result of one accounting export file."""

    model_config = ConfigDict(extra="forbid")

    source: Source
    report_type: ReportType
    period: str
    currency: str
    rows: List[Dict[str, Any]]
    warnings: List[str]

    @field_validator("source")
    @classmethod
    def _source_in_contract(cls, value: str) -> str:
        if value not in SOURCES:
            raise ValueError(f"source must be one of {SOURCES}, got {value!r}")
        return value

    @field_validator("report_type")
    @classmethod
    def _report_type_in_contract(cls, value: str) -> str:
        if value not in REPORT_TYPES:
            raise ValueError(f"report_type must be one of {REPORT_TYPES}, got {value!r}")
        return value

    @field_validator("period")
    @classmethod
    def _period_non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("period must be a non-empty string")
        return value

    @field_validator("currency")
    @classmethod
    def _currency_shape(cls, value: str) -> str:
        if not (len(value) == 3 and value.isascii() and value.isalpha() and value.isupper()):
            raise ValueError("currency must be a 3-letter uppercase ISO 4217 code")
        return value

    @field_validator("rows")
    @classmethod
    def _rows_are_mappings(cls, value: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        for index, row in enumerate(value):
            if not isinstance(row, dict):
                raise ValueError(f"rows[{index}] must be a mapping")
        return value
