"""P-KIE-P1 B6: bbox backfill assertions.

Pack v2 B6: channel A span match (exact + degraded normalized), channel B
polygon match over view-layer elements, dual-channel-missing -> null (no
fabricated coordinates), stats aggregation. The "envelope-stage call
timing" coverage = the function consumes ONLY the artifacts that exist at
the envelope stage (view elements shaped like build_view_layer output +
text_first page_text); it has no kie-stage dependency.
"""

from app.services.kie.field_bbox import (
    backfill_bbox,
    bbox_backfill_stats,
)
from app.services.kie.field_merge import normalize_v2


def _fields_v2(raw: dict) -> dict:
    return normalize_v2(raw, "invoice")


def _view_element(text: str, polygon=None) -> dict:
    # Shape mirrors envelope_builder.build_view_layer view_element dicts.
    return {
        "id": "p1_b0",
        "kind": "paragraph",
        "polygon": polygon or [10.0, 10.0, 200.0, 10.0, 200.0, 40.0, 10.0, 40.0],
        "reading_order": 0,
        "source": "pp_structure_v3",
        "processing_status": "succeeded",
        "payload": {"text": text, "confidence": 0.9},
    }


def test_channel_a_exact_span_hit() -> None:
    fv2 = _fields_v2({"invoice_number": "INV-100"})
    page_text = "Header junk\nInvoice Number: INV-100\nTotal $110.00"
    out = backfill_bbox(fv2, [], page_text)
    span = out["fields"]["invoice_number"]["bbox"]["spans"][0]
    assert span["offset"] == page_text.find("INV-100")
    assert span["length"] == len("INV-100")
    assert out["fields"]["invoice_number"]["bbox"]["regions"] == []


def test_channel_a_degraded_case_whitespace_hit() -> None:
    fv2 = _fields_v2({"seller_name": "Acme  Industries"})
    page_text = "VENDOR: acme industries LTD"
    out = backfill_bbox(fv2, [], page_text)
    span = out["fields"]["seller_name"]["bbox"]["spans"][0]
    # degraded match resolves to ORIGINAL text offsets, not normalized ones
    assert page_text[span["offset"]:span["offset"] + span["length"]].lower().startswith("acme")


def test_channel_b_polygon_hit_over_view_elements() -> None:
    fv2 = _fields_v2({"total": "$110.00"})
    elements = [
        _view_element("Subtotal 100.00"),
        _view_element("TOTAL AMOUNT $110.00"),
    ]
    out = backfill_bbox(fv2, elements, None, page_number=2)
    region = out["fields"]["total"]["bbox"]["regions"][0]
    assert region["pageNumber"] == 2
    assert region["polygon"] == elements[1]["polygon"]
    assert out["fields"]["total"]["bbox"]["spans"] == []


def test_dual_channel_missing_bbox_null() -> None:
    fv2 = _fields_v2({"invoice_number": "INV-100"})
    out = backfill_bbox(fv2, [], None)
    assert out["fields"]["invoice_number"]["bbox"] is None


def test_no_match_leaves_null_no_fabrication() -> None:
    fv2 = _fields_v2({"invoice_number": "XYZ-999"})
    out = backfill_bbox(fv2, [_view_element("unrelated text")], "no numbers here")
    assert out["fields"]["invoice_number"]["bbox"] is None


def test_empty_value_and_items_not_matched() -> None:
    fv2 = _fields_v2({"payment_terms": "", "items": [{"description": "A"}]})
    page_text = "payment terms due on receipt"
    out = backfill_bbox(fv2, [], page_text)
    assert out["fields"]["payment_terms"]["bbox"] is None
    # items rows not backfilled (MVP top-level only)
    assert out["fields"]["items"]["bbox"] is None


def test_channel_a_preferred_when_both_available() -> None:
    fv2 = _fields_v2({"total": "$110.00"})
    elements = [_view_element("TOTAL AMOUNT $110.00")]
    out = backfill_bbox(fv2, elements, "Total: $110.00")
    bbox = out["fields"]["total"]["bbox"]
    assert bbox["spans"] and not bbox["regions"]


def test_input_not_mutated() -> None:
    fv2 = _fields_v2({"invoice_number": "INV-100"})
    before = fv2["fields"]["invoice_number"]["bbox"]
    backfill_bbox(fv2, [], "INV-100 here")
    assert fv2["fields"]["invoice_number"]["bbox"] is before


def test_stats_aggregation() -> None:
    fv2 = _fields_v2(
        {
            "invoice_number": "INV-100",
            "total": "$110.00",
            "seller_name": "Acme",
            "payment_terms": "",
        }
    )
    elements = [_view_element("VENDOR ACME CO")]
    page_text = "Invoice Number: INV-100   Total: $110.00"
    out = backfill_bbox(fv2, elements, page_text)
    stats = bbox_backfill_stats(out)
    assert stats["backfilled"] == 3
    assert stats["span_channel"] == 2  # invoice_number + total (exact in page_text)
    assert stats["polygon_channel"] == 1  # seller_name via element text
    assert stats["unmatched"] == 0


def test_stats_polygon_channel() -> None:
    fv2 = _fields_v2({"total": "$110.00"})
    elements = [_view_element("TOTAL AMOUNT $110.00")]
    out = backfill_bbox(fv2, elements, None)
    stats = bbox_backfill_stats(out)
    assert stats == {
        "backfilled": 1,
        "span_channel": 0,
        "polygon_channel": 1,
        "unmatched": 0,
    }
