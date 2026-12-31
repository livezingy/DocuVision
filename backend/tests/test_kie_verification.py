"""P-063 S1/G2a: verification judge contract (mock, no paddle).

Covers the contract acceptance bucket G2a plus the F2/F3 closures:
quote_match three-tier table + non-str skip; verdict sequence (step-0
source=none short-circuit, conservation/format granularity, threshold);
items never produce verification; four-bucket identity; verification_step
wiring (flag off -> zero behavior; flag on -> judge + input_basis + report
payload written).
"""

import asyncio
from types import SimpleNamespace

from app.core.config import settings
from app.orchestration.steps.governance import verification_step
from app.services.kie.verification import (
    KIE_VERIFICATION_SCORE_THRESHOLD,
    QUOTE_SCORE_MISS,
    QUOTE_SCORE_NEAR,
    QUOTE_SCORE_VERBATIM,
    QUOTE_TIER_MISS,
    QUOTE_TIER_NEAR,
    QUOTE_TIER_VERBATIM,
    VERIFICATION_SOURCE_NONE,
    VERIFICATION_SOURCE_PADDLEX,
    VERIFICATION_SOURCE_QUOTE,
    VERDICT_CONSISTENCY,
    VERDICT_FLAGGED,
    VERDICT_GROUNDED,
    assign_verdict,
    quote_match,
    verification_counts,
    verification_summary,
)


def _field(value, bbox=None, bbox_page=None):
    out = {"value": value}
    if bbox is not None:
        out["bbox"] = bbox
    if bbox_page is not None:
        out["bbox_page"] = bbox_page
    return out


def _fv2(fields):
    return {"schema_version": 2, "doc_type": "pico", "fields": fields}


# ---------------------------------------------------------------------------
# quote_match three-tier closed table (F2; never reuses Gate A labels)
# ---------------------------------------------------------------------------


def test_quote_match_verbatim() -> None:
    tier, score = quote_match("Total: $110.00", "invoice Total: $110.00 thanks")
    assert (tier, score) == (QUOTE_TIER_VERBATIM, QUOTE_SCORE_VERBATIM)


def test_quote_match_near_whitespace_compressed_only() -> None:
    # Normalized substring misses; the whitespace-compressed form hits.
    tier, score = quote_match("ACME Industries", "ACMEIndustries LTD")
    assert (tier, score) == (QUOTE_TIER_NEAR, QUOTE_SCORE_NEAR)


def test_quote_match_miss() -> None:
    assert quote_match("INV-999", "no such token here") == (QUOTE_TIER_MISS, QUOTE_SCORE_MISS)


def test_quote_match_normalizer_zero_width_and_casefold() -> None:
    page = "A\u200bB \u2013 profile \ufeffSECTION"
    assert quote_match("AB", page)[0] == QUOTE_TIER_VERBATIM
    assert quote_match("ab – Profile section", page)[0] == QUOTE_TIER_VERBATIM


def test_quote_match_empty_value_misses() -> None:
    assert quote_match("", "text") == (QUOTE_TIER_MISS, QUOTE_SCORE_MISS)


# ---------------------------------------------------------------------------
# assign_verdict: verdict sequence + closures
# ---------------------------------------------------------------------------


def _quote_env(value="Study Title"):
    fields = _fv2({"title": _field(value, {"spans": [{"offset": 0, "length": 5}], "regions": []}, bbox_page=1)})
    sources = {1: "text_layer"}
    texts = {1: "[p1_b0] Study Title\n[p1_b1] rest"}
    return fields, sources, texts


def test_verdict_verbatim_grounded() -> None:
    fields, sources, texts = _quote_env()
    out = assign_verdict(fields, sources, texts, {})
    verification = out["fields"]["title"]["verification"]
    assert verification == {
        "source": VERIFICATION_SOURCE_QUOTE,
        "score": QUOTE_SCORE_VERBATIM,
        "verdict": VERDICT_GROUNDED,
    }


def test_verdict_miss_flags_at_threshold_step() -> None:
    fields, sources, texts = _quote_env(value="Unrelated Value")
    out = assign_verdict(fields, sources, texts, {})
    verification = out["fields"]["title"]["verification"]
    assert verification["source"] == VERIFICATION_SOURCE_QUOTE
    assert verification["score"] == QUOTE_SCORE_MISS
    assert verification["verdict"] == VERDICT_FLAGGED


def test_source_none_short_circuit_no_verdict_key() -> None:
    # Non-str field value skips quote matching (R4-P2-3) -> source none with
    # NO score and NO verdict key (R4-P0-1/R5-P2-1).
    fields, sources, texts = _quote_env(value=["line", "items"])
    out = assign_verdict(fields, sources, texts, {})
    assert out["fields"]["title"]["verification"] == {"source": VERIFICATION_SOURCE_NONE}


def test_source_none_when_page_text_missing() -> None:
    fields, sources, _texts = _quote_env()
    out = assign_verdict(fields, sources, {}, {})
    assert out["fields"]["title"]["verification"] == {"source": VERIFICATION_SOURCE_NONE}


def test_missing_bbox_page_lowers_to_none() -> None:
    fields = _fv2({"title": _field("Study Title", {"spans": [{"offset": 0, "length": 5}], "regions": []})})
    out = assign_verdict(fields, {1: "text_layer"}, {1: "Study Title"}, {})
    assert out["fields"]["title"]["verification"] == {"source": VERIFICATION_SOURCE_NONE}


def test_conservation_failure_flags_all_fields() -> None:
    fields, sources, texts = _quote_env()
    fields["fields"]["subtitle"] = _field("Sub", {"spans": [{"offset": 0, "length": 3}], "regions": []}, bbox_page=1)
    out = assign_verdict(
        fields, sources, texts, {},
        conservation=[{"equation": "e", "lhs": 1, "rhs": 2, "passed": False}],
    )
    for name in ("title", "subtitle"):
        assert out["fields"][name]["verification"]["verdict"] == VERDICT_FLAGGED


def test_format_failure_flags_only_that_field() -> None:
    fields, sources, texts = _quote_env()
    fields["fields"]["date"] = _field("2026-13-40", {"spans": [{"offset": 0, "length": 3}], "regions": []}, bbox_page=1)
    validation = {
        "validation_field_results": {
            "title": {"valid": True, "rule": "none"},
            "date": {"valid": False, "rule": "date"},
        }
    }
    out = assign_verdict(fields, sources, texts, {}, validation=validation)
    assert out["fields"]["title"]["verification"]["verdict"] == VERDICT_GROUNDED
    assert out["fields"]["date"]["verification"]["verdict"] == VERDICT_FLAGGED


def test_items_never_produce_verification() -> None:
    fields, sources, texts = _quote_env()
    fields["fields"]["items"] = _field([{"description": "A"}])
    out = assign_verdict(fields, sources, texts, {})
    assert "verification" not in out["fields"]["items"]


def test_input_not_mutated() -> None:
    fields, sources, texts = _quote_env()
    before = dict(fields["fields"]["title"])
    assign_verdict(fields, sources, texts, {})
    assert fields["fields"]["title"] == before


def test_non_text_layer_page_join_gives_consistency() -> None:
    fields = _fv2(
        {
            "total": _field(
                "$110.00",
                {"spans": [], "regions": [{"pageNumber": 1, "polygon": [10, 10, 50, 10, 50, 30, 10, 30]}]},
                bbox_page=1,
            )
        }
    )
    rec = {1: {"boxes": [[10.0, 10.0, 50.0, 30.0]], "scores": [0.8], "width": 100, "height": 100}}
    out = assign_verdict(fields, {1: "fused_ocr"}, {}, rec)
    verification = out["fields"]["total"]["verification"]
    assert verification["source"] == VERIFICATION_SOURCE_PADDLEX
    assert verification["verdict"] == VERDICT_CONSISTENCY


# ---------------------------------------------------------------------------
# Four-bucket identity + report summary (R4-P0-1 / R5-P2-3)
# ---------------------------------------------------------------------------


def test_four_bucket_identity() -> None:
    fields, sources, texts = _quote_env()
    fields["fields"]["flagged_one"] = _field("nope", {"spans": [{"offset": 0, "length": 2}], "regions": []}, bbox_page=1)
    # The join line only opens to NON-text_layer pages: page 2 is absent from
    # page_sources (image channel) and joined against the page-2 rec entry.
    fields["fields"]["joined"] = _field(
        "$1",
        {"spans": [], "regions": [{"pageNumber": 2, "polygon": [10, 10, 50, 10, 50, 30, 10, 30]}]},
        bbox_page=2,
    )
    fields["fields"]["items"] = _field([{"x": 1}])
    rec = {2: {"boxes": [[10.0, 10.0, 50.0, 30.0]], "scores": [0.8], "width": 100, "height": 100}}
    out = assign_verdict(fields, sources, texts, rec)
    counts = verification_counts(out)
    # Field set = fields keys minus items -> 3 total fields
    assert counts["field_total"] == 3
    three_state = counts["verdict_counts"][VERDICT_GROUNDED] + counts["verdict_counts"][VERDICT_CONSISTENCY] + counts["verdict_counts"][VERDICT_FLAGGED]
    assert three_state + counts["verdict_counts"]["unverified"] == counts["field_total"]
    assert counts["verdict_counts"][VERDICT_GROUNDED] == 1  # title
    assert counts["verdict_counts"][VERDICT_FLAGGED] == 1  # flagged_one (miss)
    assert counts["verdict_counts"][VERDICT_CONSISTENCY] == 1  # joined
    assert counts["verdict_counts"]["unverified"] == 0
    assert counts["source_counts"] == {
        VERIFICATION_SOURCE_QUOTE: 2,
        VERIFICATION_SOURCE_PADDLEX: 1,
    }


def test_four_bucket_unverified_for_absent_page() -> None:
    # A field whose bbox_page has no rec/text entry lands in unverified.
    fields = _fv2(
        {
            "orphan": _field("$1", {"spans": [], "regions": [{"pageNumber": 2, "polygon": [0, 0, 5, 0, 5, 5, 0, 5]}]}, bbox_page=2),
        }
    )
    out = assign_verdict(fields, {1: "fused_ocr"}, {}, {})
    counts = verification_counts(out)
    assert counts["field_total"] == 1
    assert counts["verdict_counts"]["unverified"] == 1
    assert counts["source_counts"] == {VERIFICATION_SOURCE_NONE: 1}


def test_summary_threshold_single_source() -> None:
    summary = verification_summary(_fv2({}), "mixed")
    assert summary["enabled"] is True
    assert summary["score_threshold"] == KIE_VERIFICATION_SCORE_THRESHOLD
    assert summary["input_basis"] == "mixed"
    assert summary["field_total"] == 0
    assert summary["verdict_counts"]["unverified"] == 0


# ---------------------------------------------------------------------------
# verification_step wiring (G2a: flag off -> zero behavior)
# ---------------------------------------------------------------------------


class _FakeOrchestrator:
    def ensure_not_cancelled(self, ctx):
        return None

    async def update_progress(self, ctx, pct, msg):
        return None


def _step_ctx():
    view_fields = _fv2(
        {
            "title": _field("Study Title", {"spans": [{"offset": 0, "length": 5}], "regions": []}, bbox_page=1),
            "items": _field([{"description": "A"}]),
        }
    )
    task = {
        "file_name": "s.pdf",
        "envelope": {"view": {"fields_v2": view_fields}},
    }
    result = {
        "kie_meta": {"resolved_document_type": "pico", "kie_pages_processed": [1]},
        "kie_text_first_sources": {1: "text_layer"},
        "kie_text_first_pages": {1: "[p1_b0] Study Title"},
        "kie_validation": None,
        "kie_validation_conservation": [],
    }
    return {
        "task_id": "t-verify",
        "file_path": "s.pdf",
        "task": task,
        "options": {},
        "result": result,
        "orchestrator": _FakeOrchestrator(),
    }


def test_verification_step_flag_off_zero_behavior(monkeypatch) -> None:
    monkeypatch.setattr(settings, "KIE_VERIFICATION_ENABLED", False)
    ctx = _step_ctx()
    asyncio.run(verification_step(ctx))
    fields = ctx["task"]["envelope"]["view"]["fields_v2"]["fields"]
    assert "verification" not in fields["title"]
    assert "input_basis" not in ctx["task"]["envelope"]["view"]["fields_v2"]
    assert "verification" not in ctx["result"]


def test_verification_step_flag_on_judge_and_report(monkeypatch) -> None:
    monkeypatch.setattr(settings, "KIE_VERIFICATION_ENABLED", True)
    monkeypatch.setattr(settings, "EVIDENCE_TEXT_FIRST", True)
    ctx = _step_ctx()
    asyncio.run(verification_step(ctx))
    fields = ctx["task"]["envelope"]["view"]["fields_v2"]["fields"]
    assert fields["title"]["verification"]["verdict"] == VERDICT_GROUNDED
    assert "verification" not in fields["items"]  # R5-P2-3
    fields_v2 = ctx["task"]["envelope"]["view"]["fields_v2"]
    assert fields_v2["input_basis"] == "text_layer"
    summary = ctx["result"]["verification"]
    assert summary["enabled"] is True
    assert summary["input_basis"] == "text_layer"
    assert summary["score_threshold"] == KIE_VERIFICATION_SCORE_THRESHOLD


def test_verification_step_non_whitelist_doc_type_no_quote_source(monkeypatch) -> None:
    # R5-P2-6: flag on + non-whitelisted doc type -> sources in
    # {paddlex_rec, none}; the quote line is unavailable.
    monkeypatch.setattr(settings, "KIE_VERIFICATION_ENABLED", True)
    monkeypatch.setattr(settings, "EVIDENCE_TEXT_FIRST", True)
    ctx = _step_ctx()
    ctx["result"]["kie_meta"]["resolved_document_type"] = "invoice"
    asyncio.run(verification_step(ctx))
    fields = ctx["task"]["envelope"]["view"]["fields_v2"]["fields"]
    assert fields["title"]["verification"] == {"source": VERIFICATION_SOURCE_NONE}
