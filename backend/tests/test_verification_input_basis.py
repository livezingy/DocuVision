"""P-063 P2-1: input_basis denominator = kie_step's actual selected_pages.

Covers ``resolve_input_basis(page_sources, selected_pages)`` clarifications:
denominator is ``kie_meta.kie_pages_processed`` (existing key, zero new
persistence); pages missing from ``page_sources`` count as non-text_layer;
empty/missing selected_pages -> visual_only (conservative, G3); string-keyed
sources (JSON round-trip) resolve identically.
"""

from app.services.kie.verification import (
    INPUT_BASIS_MIXED,
    INPUT_BASIS_TEXT_LAYER,
    INPUT_BASIS_VISUAL_ONLY,
    resolve_input_basis,
)


def test_all_text_layer() -> None:
    assert resolve_input_basis({1: "text_layer", 2: "text_layer"}, [1, 2]) == INPUT_BASIS_TEXT_LAYER


def test_all_non_text_layer() -> None:
    assert resolve_input_basis({1: "fused_ocr"}, [1]) == INPUT_BASIS_VISUAL_ONLY


def test_mixed() -> None:
    assert (
        resolve_input_basis({1: "text_layer", 2: "fused_ocr"}, [1, 2])
        == INPUT_BASIS_MIXED
    )


def test_missing_page_counts_non_text_layer() -> None:
    # Absent pages fall back to the image channel (text_first "absent").
    assert resolve_input_basis({1: "text_layer"}, [1, 2]) == INPUT_BASIS_MIXED


def test_pages_spec_subset_denominator() -> None:
    # Denominator = selected_pages, NOT the page_sources key set: pages 3-4
    # exist in sources but were excluded by an explicit pages spec.
    sources = {1: "text_layer", 2: "text_layer", 3: "fused_ocr", 4: "fused_ocr"}
    assert resolve_input_basis(sources, [1, 2]) == INPUT_BASIS_TEXT_LAYER


def test_max_pages_truncation_denominator() -> None:
    sources = {1: "text_layer", 2: "text_layer", 3: "fused_ocr"}
    assert resolve_input_basis(sources, [1, 2]) == INPUT_BASIS_TEXT_LAYER


def test_no_sources_at_all() -> None:
    assert resolve_input_basis({}, [1, 2]) == INPUT_BASIS_VISUAL_ONLY
    assert resolve_input_basis(None, [1, 2]) == INPUT_BASIS_VISUAL_ONLY


def test_empty_selected_pages_conservative() -> None:
    assert resolve_input_basis({1: "text_layer"}, []) == INPUT_BASIS_VISUAL_ONLY
    assert resolve_input_basis({1: "text_layer"}, None) == INPUT_BASIS_VISUAL_ONLY


def test_non_list_selected_pages_conservative() -> None:
    assert resolve_input_basis({1: "text_layer"}, "1") == INPUT_BASIS_VISUAL_ONLY


def test_string_keys_resolve_identically() -> None:
    # kie_text_first_sources persists int keys, but a JSON round-trip
    # stringifies them; lookups must be tolerant.
    assert resolve_input_basis({"1": "text_layer"}, [1]) == INPUT_BASIS_TEXT_LAYER
