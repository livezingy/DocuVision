"""Accounting ingest contract tests (P-054 AC2 + AC4).

Pure logic: no paddle, no torch, no live server. Fixtures are written to
tmp_path only — tracked fixture/golden directories are never mutated.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.services.accounting_ingest.models import AccountingIngest
from app.services.accounting_ingest.parsers import parse_export
from app.services.accounting_ingest.validators import (
    AccountingIngestError,
    BadNumeric,
    DuplicateRow,
    EmptyFile,
    MissingColumn,
    UnbalancedReport,
    WrongFileType,
)

SIX = (
    MissingColumn,
    BadNumeric,
    EmptyFile,
    WrongFileType,
    UnbalancedReport,
    DuplicateRow,
)


def _write(tmp_path: Path, name: str, content: str) -> Path:
    target = tmp_path / name
    target.write_text(content, encoding="utf-8")
    return target


def _parse(path: Path, report_type: str, **overrides):
    return parse_export(
        path,
        source=overrides.get("source", "xero"),
        report_type=report_type,
        period=overrides.get("period", "2026-01"),
        currency=overrides.get("currency", "USD"),
    )


def test_six_exceptions_share_one_family() -> None:
    assert all(issubclass(exc, AccountingIngestError) for exc in SIX)
    assert all(issubclass(exc, ValueError) for exc in SIX)
    assert len(set(SIX)) == 6


def test_ac2_missing_column(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "missing.csv",
        "Account Name,Debit,Credit\nSales,10.00,10.00\n",
    )
    with pytest.raises(MissingColumn, match="Account Code"):
        _parse(path, "trial_balance")


def test_ac2_bad_numeric_never_guesses_decimal(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "bad.csv",
        "Account Code,Account Name,Debit,Credit\n1000,Sales,40.7-4098MHz,0.00\n",
    )
    with pytest.raises(BadNumeric, match="40.7-4098MHz"):
        _parse(path, "trial_balance")


def test_ac2_empty_file(tmp_path: Path) -> None:
    path = _write(tmp_path, "empty.csv", "")
    with pytest.raises(EmptyFile):
        _parse(path, "trial_balance")


def test_ac2_wrong_file_type(tmp_path: Path) -> None:
    path = _write(tmp_path, "report.txt", "Account Code,Account Name,Debit,Credit\n")
    with pytest.raises(WrongFileType, match="unsupported file suffix"):
        _parse(path, "trial_balance")


def test_ac4_unbalanced_message_carries_difference(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "unbalanced.csv",
        "Account Code,Account Name,Debit,Credit\n1000,Sales,100.03,100.00\n",
    )
    with pytest.raises(UnbalancedReport, match=r"imbalance 0\.03"):
        _parse(path, "trial_balance")


def test_ac2_duplicate_key(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "dupe.csv",
        "Account Code,Account Name,Debit,Credit\n1000,Sales,10.00,0.00\n1000,Sales,0.00,10.00\n",
    )
    with pytest.raises(DuplicateRow, match="duplicate key"):
        _parse(path, "trial_balance")


def test_balance_tolerance_allows_small_rounding(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "rounding.csv",
        "Account Code,Account Name,Debit,Credit\n1000,Sales,100.004,100.00\n",
    )
    result = _parse(path, "trial_balance")
    assert isinstance(result, AccountingIngest)
    assert result.warnings == []


def test_budget_negative_is_warning_not_error(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "budget.csv",
        "Account Code,Account Name,Month 1\n1000,Sales,-5.00\n",
    )
    result = _parse(path, "budget")
    assert result.rows[0]["Month 1"] == "-5.00"
    assert len(result.warnings) == 1


def test_ar_ap_bucket_sum_mismatch_fails(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "aging.csv",
        "Invoice,Party,Current,30,60,90+,Balance\nINV-1,Acme,10.00,0.00,0.00,0.00,20.00\n",
    )
    with pytest.raises(UnbalancedReport, match="bucket sum"):
        _parse(path, "ar_ap_aging")


def test_gl_double_zero_line_fails(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "gl.csv",
        "Date,Account,Debit,Credit,Summary\n2026-01-01,1000,0.00,0.00,Empty line\n",
    )
    with pytest.raises(BadNumeric, match="double-zero"):
        _parse(path, "gl_detail")


def test_schema_forbids_unknown_fields() -> None:
    with pytest.raises(ValueError):
        AccountingIngest(
            source="xero",
            report_type="trial_balance",
            period="2026-01",
            currency="USD",
            rows=[],
            warnings=[],
            unknown="field",
        )
