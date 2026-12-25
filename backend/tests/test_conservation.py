"""P-KIE-P1 B4: conservation validator assertions.

Pack v2 B4: doc_type-dispatched equation sets; v1/v2 dual-form input;
parse-fail never silent; tolerance; tax-rate band; row completeness.

A3 numeric fixtures = spec §3 measured readings transcribed (SYNTHETIC
inline values, never written to real/): invoice subtotal=100 / total=110 /
amount_due=610 / PO-3333 / previous_unpaid_balance=500; receipt chain
2,516.28 / salesperson=Paul.
"""

from app.services.kie.field_validation import validate_conservation

# SYNTHETIC — A3 fixture values transcribed from spec §3 measured readings.
_INVOICE_V1 = {
    "invoice_number": "INV-100",
    "subtotal": "$100.00",
    "tax_total": "$10.00",
    "total": "$110.00",
    "amount_due": "$610.00",
    "previous_unpaid_balance": "$500.00",
    "items": [
        {"description": "Widget A", "quantity": "1", "amount": "$25.00"},
        {"description": "Widget B", "quantity": "2", "amount": "$50.00"},
        {"description": "Widget C", "quantity": "1", "amount": "$25.00"},
    ],
}

# SYNTHETIC — receipt chain from spec §3 (total 2,516.28).
_RECEIPT_V1 = {
    "receipt_number": "",
    "subtotal": "$2,340.28",
    "tax": "$116.00",
    "tip": "$60.00",
    "total": "$2,516.28",
    "salesperson": "Paul",
    "items": [
        {"description": "Table d'hôte", "quantity": "2", "total_price": "$1,170.14"},
        {"description": "Beverage", "quantity": "1", "total_price": "$1,170.14"},
    ],
}


def _by_equation(results):
    return {r["equation"]: r for r in results}


def test_invoice_chain_all_green_v1() -> None:
    results = validate_conservation("invoice", _INVOICE_V1)
    by_eq = _by_equation(results)
    assert by_eq["subtotal == Σ items.amount"]["passed"] is True
    assert by_eq["subtotal == Σ items.amount"]["rhs"] == 100.0
    assert by_eq["total == subtotal + tax_total"]["passed"] is True
    assert by_eq["amount_due == total + previous_unpaid_balance"]["passed"] is True
    rate_eq = [k for k in by_eq if k.startswith("tax_total / subtotal")]
    assert by_eq[rate_eq[0]]["passed"] is True
    assert by_eq["len(items) == sum_items_count"]["passed"] is True
    assert len(results) == 5


def test_invoice_chain_all_green_v2_wrapper() -> None:
    v2 = {
        "schema_version": 2,
        "doc_type": "invoice",
        "fields": {
            name: {"value": val, "confidence": None, "presence": "present", "bbox": None}
            if not isinstance(val, list)
            else {"value": val, "confidence": None, "presence": "present", "bbox": None}
            for name, val in _INVOICE_V1.items()
        },
    }
    # items rows stay plain dicts (cell-level unwrapping handled per column)
    results = validate_conservation("invoice", v2)
    by_eq = _by_equation(results)
    assert by_eq["subtotal == Σ items.amount"]["passed"] is True
    assert by_eq["total == subtotal + tax_total"]["passed"] is True
    assert by_eq["amount_due == total + previous_unpaid_balance"]["passed"] is True
    # P-058: row completeness must unwrap v2 object-form items.value.
    assert by_eq["len(items) == sum_items_count"]["passed"] is True
    assert by_eq["len(items) == sum_items_count"]["lhs"] == 3
    assert by_eq["len(items) == sum_items_count"]["rhs"] == 3
    assert len(results) == 5


def test_receipt_chain_all_green_v2_wrapper() -> None:
    v2 = {
        "schema_version": 2,
        "doc_type": "receipt",
        "fields": {
            name: {"value": val, "confidence": None, "presence": "present", "bbox": None}
            for name, val in _RECEIPT_V1.items()
        },
    }
    results = validate_conservation("receipt", v2)
    by_eq = _by_equation(results)
    assert all(entry["passed"] is True for entry in results)
    assert by_eq["len(items) == sum_items_count"]["lhs"] == 2
    assert by_eq["len(items) == sum_items_count"]["rhs"] == 2
    assert len(results) == 4


def test_receipt_chain_all_green() -> None:
    results = validate_conservation("receipt", _RECEIPT_V1)
    by_eq = _by_equation(results)
    assert by_eq["subtotal == Σ items.total_price"]["passed"] is True
    assert by_eq["subtotal == Σ items.total_price"]["rhs"] == 2340.28
    assert by_eq["total == subtotal + tax + tip"]["passed"] is True
    assert by_eq["len(items) == sum_items_count"]["passed"] is True


def test_receipt_without_tip_uses_two_term_equation() -> None:
    fields = dict(_RECEIPT_V1)
    fields["tip"] = ""
    fields["total"] = "$2,456.28"  # subtotal + tax, no tip
    results = validate_conservation("receipt", fields)
    by_eq = _by_equation(results)
    assert "total == subtotal + tax" in by_eq
    assert by_eq["total == subtotal + tax"]["passed"] is True
    # P9 Q3: the dispatch-level exclusion is noted, never silent
    assert by_eq["total == subtotal + tax"]["note"] == "tip missing"


def test_broken_total_fails_and_flags() -> None:
    fields = dict(_INVOICE_V1)
    fields["total"] = "$999.00"
    results = validate_conservation("invoice", fields)
    by_eq = _by_equation(results)
    assert by_eq["total == subtotal + tax_total"]["passed"] is False


def test_parse_failure_never_silent() -> None:
    fields = dict(_INVOICE_V1)
    fields["total"] = "see attached"
    results = validate_conservation("invoice", fields)
    by_eq = _by_equation(results)
    entry = by_eq["total == subtotal + tax_total"]
    assert entry["passed"] is False
    # P9b (pack-p2b-v1 §0.5 Q2): the note names the failure class, no
    # longer the bare "parse failed" wording.
    assert entry["note"] == "non-numeric"

    fields2 = dict(_INVOICE_V1)
    fields2["items"] = [
        {"description": "X", "amount": "$25.00"},
        {"description": "Y", "amount": "n/a"},
    ]
    results2 = validate_conservation("invoice", fields2)
    by_eq2 = _by_equation(results2)
    entry2 = by_eq2["subtotal == Σ items.amount"]
    assert entry2["passed"] is False
    assert entry2["note"] == "non-numeric"


def test_missing_operand_subset_comparison_noted() -> None:
    # P9 Q3: a missing rhs operand no longer omits the equation -- it is
    # excluded from the sum (subset comparison) and noted. Here tax_total
    # is absent, so the equation compares total == subtotal and the 10.00
    # mismatch is flagged with the missing note.
    fields = {"subtotal": "$100.00", "total": "$110.00", "items": []}
    results = validate_conservation("invoice", fields)
    by_eq = _by_equation(results)
    entry = by_eq["total == subtotal + tax_total"]
    assert entry["passed"] is False
    assert entry["note"] == "tax_total missing"
    # amount_due equation stays dispatch-gated on previous_balance presence
    # (B4 pre-existing gate, ahead of the P9 subset logic): absent here ->
    # the whole equation is not dispatched.
    assert "amount_due == total + previous_unpaid_balance" not in by_eq


def test_all_operands_missing_fails_closed() -> None:
    # P9 Q3: an empty run must never pass silently (A3 guard) -- the
    # equation is emitted as a failure when every operand is missing.
    fields = {"items": []}
    results = validate_conservation("invoice", fields)
    by_eq = _by_equation(results)
    entry = by_eq["total == subtotal + tax_total"]
    assert entry["passed"] is False
    assert entry["note"] == "all operands missing"


def test_lhs_present_without_addends_omitted() -> None:
    # B4 omission contract kept: total-only extraction is legitimate; a
    # sum equation with no addends verifies nothing and stays omitted.
    fields = {"total": "$110.00", "items": []}
    results = validate_conservation("invoice", fields)
    equations = {r["equation"] for r in results}
    assert "total == subtotal + tax_total" not in equations


def test_p9_epsilon_absorbs_float_tail_only() -> None:
    # P9a: abs <= 0.005 absorbs the float tail (4.5e-13) ...
    fields = dict(_RECEIPT_V1)
    fields["tip"] = ""
    fields["subtotal"] = "$2,297.97"
    fields["tax"] = "$218.31"
    fields["total"] = "$2,516.28"  # 2297.97 + 218.31 = 2516.2799999999997
    results = validate_conservation("receipt", fields)
    by_eq = _by_equation(results)
    assert by_eq["total == subtotal + tax"]["passed"] is True
    # ... but a real 0.01-grade difference is no longer masked (the old
    # tolerance*2 = 0.02 would have absorbed it) ...
    fields["tax"] = "$218.30"
    results2 = validate_conservation("receipt", fields)
    by_eq2 = _by_equation(results2)
    assert by_eq2["total == subtotal + tax"]["passed"] is False
    # ... and the perturbed sample (total 999) must still fail.
    fields["tax"] = "$218.31"
    fields["total"] = "$999.00"
    results3 = validate_conservation("receipt", fields)
    by_eq3 = _by_equation(results3)
    assert by_eq3["total == subtotal + tax"]["passed"] is False


def test_tax_rate_band() -> None:
    fields = dict(_INVOICE_V1)
    fields["tax_total"] = "$45.00"  # 45% > 30% band
    results = validate_conservation("invoice", fields)
    by_eq = _by_equation(results)
    rate_eq = [k for k in by_eq if k.startswith("tax_total / subtotal")]
    assert by_eq[rate_eq[0]]["passed"] is False


def test_row_completeness_broken() -> None:
    fields = dict(_INVOICE_V1)
    fields["items"] = fields["items"][:1]
    results = validate_conservation("invoice", fields)
    by_eq = _by_equation(results)
    assert by_eq["len(items) == sum_items_count"]["passed"] is True  # 1 == 1
    fields["items"] = {"corrupted": True}
    results2 = validate_conservation("invoice", fields)
    by_eq2 = _by_equation(results2)
    assert by_eq2["len(items) == sum_items_count"]["passed"] is True  # 0 == 0


def test_row_completeness_v2_non_list_items_no_false_negative() -> None:
    # P-058: v2 object-form items without a list value behaves like the v1
    # corrupted-items case (0 == 0), never the old 3 == 0 false negative.
    for bad_items in ({"corrupted": True}, {"value": "garbled"}):
        v2 = {
            "schema_version": 2,
            "doc_type": "invoice",
            "fields": {
                "subtotal": {"value": "$100.00"},
                "items": bad_items,
            },
        }
        by_eq = _by_equation(validate_conservation("invoice", v2))
        assert by_eq["len(items) == sum_items_count"]["lhs"] == 0
        assert by_eq["len(items) == sum_items_count"]["rhs"] == 0
        assert by_eq["len(items) == sum_items_count"]["passed"] is True


def test_unsupported_doc_type_returns_empty() -> None:
    assert validate_conservation("id_card", _INVOICE_V1) == []
    assert validate_conservation("", _INVOICE_V1) == []
    assert validate_conservation("invoice", None) == []
