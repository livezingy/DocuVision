"""Accounting ingest contract tests (P-054 AC2 + AC4).

Pure logic: no paddle, no torch, no live server. Fixtures are written to
tmp_path only — tracked fixture/golden directories are never mutated.
"""
from __future__ import annotations

import csv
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


def test_preamble_and_xero_tb_aliases(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "xero_tb.csv",
        "Trial Balance\nDemo Company (US)\nAs at 31 October 2025\n\n"
        "Account Code,Account,Debit - Year to date,Credit - Year to date\n"
        '400,Sales,"2,340.00",0.00\n'
        '500,Bank,0.00,"2,340.00"\n',
    )
    result = _parse(path, "trial_balance")
    assert len(result.rows) == 2
    assert result.rows[0]["debit"] == "2340.00"
    assert result.warnings == []


def test_preamble_aging_five_bucket_rollup(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "qbo_aging.csv",
        "A/R Aging Summary Report\nSandbox Company_US_2\nAs of March 4, 2026\n\n"
        "Customer,CURRENT,1 - 30,31 - 60,61 - 90,91 AND OVER,Total\n"
        'Acme,100.00,0.00,0.00,0.00,"-1,000.00","-900.00"\n',
    )
    result = _parse(path, "ar_ap_aging", source="qbo")
    assert result.rows[0]["bucket_90"] == "-1000.00"
    assert result.rows[0]["balance"] == "-900.00"


def test_qbo_gl_signed_amount_becomes_debit_or_credit(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "qbo_gl.csv",
        "General Ledger\nSandbox Company_US_2\nJanuary 1, 2023\n\n"
        "Distribution account,Transaction date,Memo/Description,Amount,Balance\n"
        "Checking,Beginning Balance,,,\n"
        "Accounts Payable,01/06/2023,Bill,-645.16,100.00\n"
        'Sales,01/07/2023,Deposit,"1,234.56",200.00\n'
        "Sales,01/08/2023,Zero,0.00,200.00\n",
    )
    result = _parse(path, "gl_detail", source="qbo")
    assert len(result.rows) == 2
    assert result.rows[0]["credit"] == "645.16"
    assert result.rows[1]["debit"] == "1234.56"


def test_two_level_tb_header_selects_first_period(tmp_path: Path) -> None:
    path = tmp_path / "qbo_tb.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Trial Balance"])
        writer.writerow(["Sandbox Company_US_2"])
        writer.writerow(["As of December 31, 2025"])
        writer.writerow(["Full name", "January 2023", "", "February 2023", ""])
        writer.writerow(["", "Debit", "Credit", "Debit", "Credit"])
        writer.writerow(["1000 - Sales", "100.00", "0.00", "200.00", "0.00"])
        writer.writerow(["2000 - Bank", "0.00", "100.00", "0.00", "200.00"])
    result = _parse(path, "trial_balance", source="qbo")
    assert len(result.rows) == 2
    assert result.rows[0]["debit"] == "100.00"
    assert result.rows[1]["credit"] == "100.00"


def test_budget_preamble_and_dynamic_period_columns(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "xero_budget.csv",
        "Budget Comparison\nDemo Company (US)\n1 November 2025\n\n"
        "Account Code,Account Name,Nov 2025 Budget,Nov 2025 Actual,Nov 2025 Variance\n"
        '400,Sales,"3,150.00",0.00,0.00\n'
        "500,Costs,-50.00,0.00,0.00\n",
    )
    result = _parse(path, "budget")
    assert result.rows[0]["Nov 2025 Budget"] == "3150.00"
    assert "Nov 2025 Actual" not in result.rows[0]
    assert len(result.warnings) == 1


def test_bad_numeric_still_fails_behind_preamble(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "bad_preamble.csv",
        "Trial Balance\nDemo Company (US)\nAs at 31 October 2025\n\n"
        "Account Code,Account,Debit - Year to date,Credit - Year to date\n"
        "400,Sales,40.7-4098MHz,0.00\n",
    )
    with pytest.raises(BadNumeric, match="40.7-4098MHz"):
        _parse(path, "trial_balance")


def test_qbo_budget_vs_actuals_total_columns(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "qbo_budget.csv",
        "Sample company\n"
        "Budget vs. Actuals: FY_2026 Budget - FY26 P&L\n"
        "October 2026\n\n"
        ",Actual,Budget,over Budget,% of Budget\n"
        'Sales,1000.00,"1,200.00",-200.00,-16.7%\n'
        "Costs,800.00,700.00,100.00,14.3%\n",
    )
    result = _parse(path, "budget", source="qbo")
    assert result.rows[0]["account_code"] == "Sales"
    assert result.rows[0]["account_name"] == "Sales"
    assert result.rows[0]["Budget"] == "1200.00"
    assert "Actual" not in result.rows[0]
    assert "over Budget" not in result.rows[0]
    assert result.warnings == []


def test_qbo_budget_without_budget_column_fails_loudly(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "qbo_budget_no_budget.csv",
        "Sample company\n"
        "Budget vs. Actuals: FY_2026 Budget - FY26 P&L\n"
        "October 2026\n\n"
        ",Actual,over Budget,% of Budget\n"
        "Sales,1000.00,-200.00,-16.7%\n",
    )
    with pytest.raises(AccountingIngestError, match="no period columns resolvable"):
        _parse(path, "budget", source="qbo")
