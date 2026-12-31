"""P-063 P2-4: paddlex_rec join same-source guard (fail-closed, mock).

Same-source judgment implemented as bounds containment: the OCR entry's
probed ``width``/``height`` (the actual OCR'd page image) must contain every
field region coordinate (1px tolerance); plus positive overlap area against
the word boxes. ``frame`` is a label only — never a join criterion. Any
guard failure lowers the field to ``{"source": "none"}`` (G3).
"""

from app.services.kie.verification import (
    KIE_VERIFICATION_SCORE_THRESHOLD,
    VERIFICATION_SOURCE_NONE,
    VERIFICATION_SOURCE_PADDLEX,
    VERDICT_CONSISTENCY,
    VERDICT_FLAGGED,
    _regions_within_page,
    assign_verdict,
)

_REC_ENTRY = {
    "boxes": [[10.0, 10.0, 50.0, 30.0]],
    "scores": [0.92],
    "frame": "layout_raster",
    "width": 100,
    "height": 100,
}


def _fields_v2(regions, bbox_page=1, spans=None):
    return {
        "schema_version": 2,
        "doc_type": "invoice",
        "fields": {
            "total": {
                "value": "$110.00",
                "bbox": {"spans": spans or [], "regions": regions or []},
                "bbox_page": bbox_page,
            }
        },
    }


def _region(x1, y1, x2, y2):
    return {"pageNumber": 1, "polygon": [x1, y1, x2, y1, x2, y2, x1, y2]}


def test_regions_within_page_true() -> None:
    assert _regions_within_page([_region(10, 10, 50, 50)], 100, 100) is True


def test_regions_within_page_tolerance_one_px() -> None:
    assert _regions_within_page([_region(0, 0, 101, 50)], 100, 100) is True
    assert _regions_within_page([_region(0, 0, 102, 50)], 100, 100) is False


def test_regions_within_page_empty_or_unusable() -> None:
    assert _regions_within_page([], 100, 100) is False
    assert _regions_within_page([{"pageNumber": 1}], 100, 100) is False
    assert _regions_within_page(None, 100, 100) is False


def test_join_in_page_region_scores() -> None:
    out = assign_verdict(_fields_v2([_region(20, 15, 45, 25)]), {}, {}, {1: _REC_ENTRY})
    verification = out["fields"]["total"]["verification"]
    assert verification["source"] == VERIFICATION_SOURCE_PADDLEX
    assert verification["score"] == 0.92
    assert verification["verdict"] == VERDICT_CONSISTENCY


def test_join_out_of_bounds_lowers_to_none() -> None:
    # Region coordinate outside the probed page size -> same-source guard
    # fails -> none (fail-closed, never relaxes).
    out = assign_verdict(
        _fields_v2([_region(20, 15, 150, 25)]), {}, {}, {1: _REC_ENTRY}
    )
    assert out["fields"]["total"]["verification"] == {"source": VERIFICATION_SOURCE_NONE}


def test_join_missing_or_zero_size_lowers_to_none() -> None:
    for entry in ({"boxes": [[10, 10, 50, 30]], "scores": [0.9]}, {"width": 0, "height": 0}):
        out = assign_verdict(_fields_v2([_region(20, 15, 45, 25)]), {}, {}, {1: entry})
        assert out["fields"]["total"]["verification"] == {"source": VERIFICATION_SOURCE_NONE}


def test_join_span_only_lowers_to_none() -> None:
    # span-only fields carry no polygon geometry and never join (fail-closed).
    spans = [{"offset": 0, "length": 7}]
    out = assign_verdict(_fields_v2([], spans=spans), {}, {}, {1: _REC_ENTRY})
    assert out["fields"]["total"]["verification"] == {"source": VERIFICATION_SOURCE_NONE}


def test_join_empty_intersection_lowers_to_none() -> None:
    entry = dict(_REC_ENTRY, boxes=[[80.0, 80.0, 99.0, 99.0]], scores=[0.5])
    out = assign_verdict(_fields_v2([_region(20, 15, 45, 25)]), {}, {}, {1: entry})
    assert out["fields"]["total"]["verification"] == {"source": VERIFICATION_SOURCE_NONE}


def test_join_low_score_flags() -> None:
    entry = dict(_REC_ENTRY, scores=[KIE_VERIFICATION_SCORE_THRESHOLD - 0.1])
    out = assign_verdict(_fields_v2([_region(20, 15, 45, 25)]), {}, {}, {1: entry})
    verification = out["fields"]["total"]["verification"]
    assert verification["verdict"] == VERDICT_FLAGGED
    assert verification["score"] < KIE_VERIFICATION_SCORE_THRESHOLD


def test_join_frame_never_a_criterion() -> None:
    for frame in ("layout_raster", "preprocessed_page", "source_image", "bogus"):
        entry = dict(_REC_ENTRY, frame=frame)
        out = assign_verdict(_fields_v2([_region(20, 15, 45, 25)]), {}, {}, {1: entry})
        assert out["fields"]["total"]["verification"]["source"] == VERIFICATION_SOURCE_PADDLEX


def test_join_missing_page_entry_lowers_to_none() -> None:
    out = assign_verdict(_fields_v2([_region(20, 15, 45, 25)]), {}, {}, {})
    assert out["fields"]["total"]["verification"] == {"source": VERIFICATION_SOURCE_NONE}


def test_min_aggregate_over_overlapping_boxes() -> None:
    entry = {
        "boxes": [[20.0, 15.0, 45.0, 25.0], [30.0, 15.0, 40.0, 25.0]],
        "scores": [0.9, 0.4],
        "width": 100,
        "height": 100,
    }
    out = assign_verdict(_fields_v2([_region(20, 15, 45, 25)]), {}, {}, {1: entry})
    assert out["fields"]["total"]["verification"]["score"] == 0.4
