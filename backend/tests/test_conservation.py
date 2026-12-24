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
    assert entry["note"] == "parse failed"

    fields2 = dict(_INVOICE_V1)
    fields2["items"] = [
        {"description": "X", "amount": "$25.00"},
        {"description": "Y", "amount": "n/a"},
    ]
    results2 = validate_conservation("invoice", fields2)
    by_eq2 = _by_equation(results2)
    entry2 = by_eq2["subtotal == Σ items.amount"]
    assert entry2["passed"] is False
    assert entry2["note"] == "parse failed"


def test_missing_operand_equation_omitted() -> None:
    fields = {"subtotal": "$100.00", "total": "$110.00", "items": []}
    results = validate_conservation("invoice", fields)
    equations = {r["equation"] for r in results}
    # tax_total and amount_due/previous_unpaid_balance absent -> omitted
    assert "total == subtotal + tax_total" not in equations
    assert "amount_due == total + previous_unpaid_balance" not in equations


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


def test_unsupported_doc_type_returns_empty() -> None:
    assert validate_conservation("id_card", _INVOICE_V1) == []
    assert validate_conservation("", _INVOICE_V1) == []
    assert validate_conservation("invoice", None) == []
