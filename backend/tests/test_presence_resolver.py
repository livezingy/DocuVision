"""P-KIE-P1 B3: resolve_presence full-branch assertions.

Pack v2 B3: rule-first three-state resolution; page_text=None (image
channel) degraded honest boundary; label-signal branch for empty values;
threshold boundary; v1/v2 dual-form unwrap.
"""

from app.services.kie.field_merge import (
    PRESENCE_CONFIDENCE_THRESHOLD,
    PRESENCE_NOT_PRESENT,
    PRESENCE_PRESENT,
    PRESENCE_UNCERTAIN,
    resolve_presence,
)


def test_non_empty_high_confidence_is_present() -> None:
    assert resolve_presence("INV-100", 0.98) == PRESENCE_PRESENT


def test_non_empty_low_confidence_is_uncertain() -> None:
    assert resolve_presence("INV-100", 0.4) == PRESENCE_UNCERTAIN


def test_threshold_boundary() -> None:
    # >= threshold -> present; just below -> uncertain
    assert resolve_presence("x", PRESENCE_CONFIDENCE_THRESHOLD) == PRESENCE_PRESENT
    assert (
        resolve_presence("x", PRESENCE_CONFIDENCE_THRESHOLD - 0.01)
        == PRESENCE_UNCERTAIN
    )
    assert resolve_presence("x", 0.6, threshold=0.7) == PRESENCE_UNCERTAIN


def test_non_empty_unknown_confidence_is_present() -> None:
    # confidence None (model did not emit one) treated as attaining
    assert resolve_presence("INV-100", None) == PRESENCE_PRESENT


def test_empty_value_image_channel_degrades_to_not_present() -> None:
    # page_text=None (image channel): honest degraded boundary
    assert resolve_presence("", 0.9, None) == PRESENCE_NOT_PRESENT
    assert resolve_presence("", None, None) == PRESENCE_NOT_PRESENT


def test_empty_value_no_signal_not_present() -> None:
    assert resolve_presence("", None, "some unrelated page text") == (
        PRESENCE_NOT_PRESENT
    )


def test_empty_value_label_signal_uncertain() -> None:
    text = "Invoice Number: ____    Total: $100.00"
    assert (
        resolve_presence("", None, text, field_name="invoice_number")
        == PRESENCE_UNCERTAIN
    )
    assert (
        resolve_presence("", None, text, field_name="purchase_order")
        == PRESENCE_NOT_PRESENT
    )


def test_empty_value_label_signal_custom_aliases() -> None:
    text = "Buyer Order Ref: 12345"
    assert (
        resolve_presence(
            "",
            None,
            text,
            field_name="purchase_order",
            label_aliases={"purchase_order": ("buyer order ref",)},
        )
        == PRESENCE_UNCERTAIN
    )


def test_dual_form_unwrap_v2_dict_input() -> None:
    assert resolve_presence({"value": "INV-100", "confidence": 0.98}, 0.98) == (
        PRESENCE_PRESENT
    )
    assert resolve_presence({"value": ""}, None, None) == PRESENCE_NOT_PRESENT


def test_whitespace_only_value_is_empty() -> None:
    assert resolve_presence("   ", None, None) == PRESENCE_NOT_PRESENT
    assert resolve_presence("   ", None, "plain text") == PRESENCE_NOT_PRESENT
