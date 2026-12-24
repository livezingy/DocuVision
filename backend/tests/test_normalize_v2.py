"""P-KIE-P1 B3: normalize_v2 object-form normalization + v1->v2 wrapping.

Pack v2 B3 / §2.0: missing confidence/presence backfilled by rule; v1 plain
values wrapped with the pinned empty/real mapping (confidence=None); items
row-level structure; meta keys dropped; presence_counts aggregation.
"""

from app.services.kie.field_merge import (
    PRESENCE_NOT_PRESENT,
    PRESENCE_PRESENT,
    PRESENCE_UNCERTAIN,
    mean_present_confidence,
    normalize_v2,
    presence_counts,
)


def test_v1_plain_values_wrapped_with_pinned_mapping() -> None:
    raw = {
        "invoice_number": "INV-100",
        "payment_terms": "",
        "items": [],
    }
    out = normalize_v2(raw, "invoice")
    assert out["schema_version"] == 2
    assert out["doc_type"] == "invoice"

    fields = out["fields"]
    inv = fields["invoice_number"]
    assert inv == {
        "value": "INV-100",
        "confidence": None,
        "presence": PRESENCE_PRESENT,
        "bbox": None,
    }
    assert fields["payment_terms"]["presence"] == PRESENCE_NOT_PRESENT
    assert fields["payment_terms"]["confidence"] is None
    assert fields["items"]["value"] == []
    assert fields["items"]["presence"] == PRESENCE_NOT_PRESENT


def test_v2_object_form_missing_presence_backfilled_by_rule() -> None:
    raw = {
        "invoice_number": {"value": "INV-100", "confidence": 0.98},
        "purchase_order": {"value": "", "confidence": 0.9},
        "total": {"value": "$110.00"},
    }
    out = normalize_v2(raw, "invoice")["fields"]
    inv = out["invoice_number"]
    assert inv["presence"] == PRESENCE_PRESENT
    assert inv["confidence"] == 0.98
    assert inv["bbox"] is None
    # empty + no page_text (image channel) -> not_present
    assert out["purchase_order"]["presence"] == PRESENCE_NOT_PRESENT
    # missing confidence -> None; non-empty -> present
    assert out["total"]["confidence"] is None
    assert out["total"]["presence"] == PRESENCE_PRESENT


def test_v2_empty_value_label_signal_with_page_text() -> None:
    raw = {"purchase_order": {"value": ""}}
    page = "PURCHASE ORDER P.O. 3333   REMIT TO: ACME"
    fields = normalize_v2(raw, "invoice", page_text=page)["fields"]
    assert fields["purchase_order"]["presence"] == PRESENCE_UNCERTAIN


def test_items_row_structure_and_row_low_confidence() -> None:
    raw = {
        "items": [
            {
                "description": {"value": "Widget", "confidence": 0.9},
                "quantity": "2",
                "amount": {"value": ""},
                "low_confidence": True,
            }
        ]
    }
    fields = normalize_v2(raw, "invoice")["fields"]
    item = fields["items"]
    assert item["presence"] == PRESENCE_PRESENT
    row = item["value"][0]
    assert row["description"]["presence"] == PRESENCE_PRESENT
    assert row["description"]["confidence"] == 0.9
    # v1 plain cell wrapped; row-level low_confidence -> uncertain band
    assert row["quantity"]["confidence"] == 0.3
    assert row["quantity"]["presence"] == PRESENCE_UNCERTAIN
    # empty cell stays not_present even with row-level low_confidence
    assert row["amount"]["presence"] == PRESENCE_NOT_PRESENT
    # row-level meta keys stripped
    assert "low_confidence" not in row
    assert "presence" not in row


def test_meta_keys_dropped() -> None:
    raw = {
        "raw_output": "junk",
        "output_format": {"invoice_number": {"value": "x"}},
        "_infer_ms": 123,
        "invoice_number": "INV-100",
    }
    fields = normalize_v2(raw, "invoice")["fields"]
    assert set(fields.keys()) == {"invoice_number"}


def test_invalid_presence_and_confidence_coerced() -> None:
    raw = {
        "total": {"value": "$110.00", "presence": "bogus", "confidence": 7},
    }
    fields = normalize_v2(raw, "invoice")["fields"]
    assert fields["total"]["presence"] == PRESENCE_PRESENT
    assert fields["total"]["confidence"] is None


def test_presence_counts_aggregation() -> None:
    out = normalize_v2(
        {
            "invoice_number": "INV-100",
            "payment_terms": "",
            "note": {"value": "maybe", "confidence": 0.2},
        },
        "invoice",
    )
    counts = presence_counts(out)
    assert counts == {
        "present": 1,
        "not_present": 1,
        "uncertain": 1,
    }
    # bare {name: field_v2} dict also accepted
    assert presence_counts(out["fields"]) == counts


def test_mean_present_confidence() -> None:
    out = normalize_v2(
        {
            "invoice_number": {"value": "INV-100", "confidence": 0.9},
            "total": {"value": "$110.00", "confidence": 0.8},
            "purchase_order": {"value": "PO-3333", "confidence": 0.4},
            "payment_terms": "",
        },
        "invoice",
    )
    # only present fields averaged: (0.9 + 0.8) / 2 = 0.85
    assert mean_present_confidence(out) == 0.85
    assert mean_present_confidence({"invoice_number": ""}) is None
