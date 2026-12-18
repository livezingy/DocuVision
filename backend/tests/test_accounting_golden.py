"""Accounting golden ratchet (P-054 AC3).

Independent golden file under tests/golden/accounting/ (evidence domain is
untouched). Reads each sample and re-runs the pure parser, asserting the
normalized rows and warnings match the checked-in baseline exactly.

Fixture provenance: budget_qbo.xlsx follows the real QBO "Budget vs. Actuals
(Total)" column layout ("" / Actual / Budget / over Budget / % of Budget,
preamble "Sample company" / report title / period) per agentD channel-scan
2026-12-18 (agent-bus@273352c7, Decipher one-hand structure reference);
sample data is synthetic-illustrative. Regenerate with a workbook of those
rows written via openpyxl (see CHANGELOG [Unreleased] P-054 batch 3).
"""
from __future__ import annotations

import json
from pathlib import Path

from app.services.accounting_ingest.parsers import parse_export

_TESTS_DIR = Path(__file__).resolve().parent
GOLDEN = _TESTS_DIR / "golden" / "accounting" / "samples.jsonl"
FIXTURES = _TESTS_DIR / "fixtures" / "accounting"


def _load():
    return [
        json.loads(line)
        for line in GOLDEN.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


RECORDS = _load()


def test_golden_size() -> None:
    assert len(RECORDS) >= 8


def test_each_sample_reruns_to_expected() -> None:
    for record in RECORDS:
        result = parse_export(
            FIXTURES / record["fixture"],
            source=record["source"],
            report_type=record["report_type"],
            period=record["period"],
            currency=record["currency"],
        )
        assert result.rows == record["expected_rows"], record["sample_id"]
        assert result.warnings == record["expected_warnings"], record["sample_id"]


def test_pinned_report_type_counts() -> None:
    counts: dict[str, int] = {}
    for record in RECORDS:
        report_type = record["report_type"]
        counts[report_type] = counts.get(report_type, 0) + 1
    assert counts == {
        "trial_balance": 2,
        "ar_ap_aging": 2,
        "budget": 2,
        "gl_detail": 2,
    }
