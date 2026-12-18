"""Accounting golden ratchet (P-054 AC3).

Independent golden file under tests/golden/accounting/ (evidence domain is
untouched). Reads each sample and re-runs the pure parser, asserting the
normalized rows and warnings match the checked-in baseline exactly.

Ruling 乙-B (Ying 2026-12-18): synthetic budget samples are banned from the
golden baseline ("synthetic 禁入金样" covers the AC3 regression golden too).
The two synthetic budget entries were unloaded in the batch-3 closeout and
budget regression coverage now lives in test_accounting_ingest.py contract
tests. HARD OBLIGATION: when real Xero/QBO budget exports arrive (AC1),
re-baseline the golden with real-sample entries to restore the budget
ratchet (see PENDING P-054).

Fixture provenance: budget_qbo.xlsx follows the real QBO "Budget vs. Actuals
(Total)" column layout ("" / Actual / Budget / over Budget / % of Budget,
preamble "Sample company" / report title / period) per agentD channel-scan
2026-12-18 (agent-bus@273352c7, Decipher one-hand structure reference);
sample data is synthetic-illustrative. Regenerate with a workbook of those
rows written via openpyxl (see CHANGELOG [Unreleased] P-054 batch 3). The
budget_xero.csv / budget_qbo.xlsx fixtures are currently unreferenced by
the golden (kept as real-shape artifacts for the future re-baseline; not
deleted per dead-code rules).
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
    # Ratchet shrinks only: 8 -> 6 on ruling 乙-B (synthetic budget unload,
    # 2026-12-18); back to >= 8 when real budget samples re-baseline AC1.
    assert len(RECORDS) >= 6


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
    assert {key: counts.get(key, 0) for key in (
        "trial_balance", "ar_ap_aging", "budget", "gl_detail",
    )} == {
        "trial_balance": 2,
        "ar_ap_aging": 2,
        # Ruling 乙-B: synthetic budget banned from golden; restored when
        # real budget samples re-baseline (hard obligation in PENDING P-054).
        "budget": 0,
        "gl_detail": 2,
    }
