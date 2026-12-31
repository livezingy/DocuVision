"""P-063 field-level verification (kie domain, S1).

Pure judge for the contract ``P-063-field-verification-contract-v1.5``
(FINAL, hash-lock 3c404f13). Zero outbound imports of evidence / layout /
ocr_service (F0); the orchestration layer injects the four contract params.
``KIE_VERIFICATION_ENABLED`` (default False) gates the whole feature: with
the flag off this module is never invoked and zero new keys reach any
result (G1).

Key contracts implemented here:
- F1 ``input_basis`` three-value closure (P2-1: denominator = kie_step's
  actual ``selected_pages`` — ``kie_meta.kie_pages_processed``, zero new
  persistence; pages missing from ``page_sources`` count as non-text_layer;
  empty/missing selected_pages -> ``visual_only``, conservative G3).
- F2 ``verification`` object ``{source, score, verdict}`` on
  ``fields_v2.fields[name]`` (the legacy numeric ``confidence`` key is the
  model-confidence contract and is NEVER touched — V12-P1-1);
  ``score`` is always ``round(float, 4)``.
- F2 quote grounding: built-in field-value -> page-text matching, three
  closed tiers (verbatim=1.0 / near=0.7 / miss=0.0, never reusing Gate A
  labels); non-str inputs skip matching -> quote source unavailable -> none.
- F2 paddlex_rec join (P2-4): width/height same-source guard implemented as
  BOUNDS CONTAINMENT (all field-region coordinates inside the OCR entry's
  probed page size, 1px tolerance) + positive overlap area against the word
  boxes; aggregate = ``min`` of the overlapping ``rec_scores`` (never
  mean/max). Any guard failure -> ``none`` (fail-closed G3). ``frame`` is a
  provenance LABEL ONLY, never a join criterion.
- F3 verdict sequence with step-0 short-circuit (R5-P2-1): source=none
  fields write ``{"source": "none"}`` and never carry score/verdict keys.
- Semantics note (mandatory): ``verification.score`` is a verification
  channel reading, NOT a correctness probability (never render as %).
  Threshold note: the pinned ``KIE_VERIFICATION_SCORE_THRESHOLD`` only
  discriminates the continuous paddlex_rec score; in the quote tiers
  verbatim/near always pass and miss always flags.
- Deviation candidates pending D confirmation (review-06 trace): the
  ``frame="source_image"`` fallback label and the keyword-only
  ``validation``/``conservation`` params on ``assign_verdict`` (F3 step 1
  needs the conservation/format rows; the contract pins four positional
  params, so these ride as optional keyword-only args — signature compatible).
"""

from __future__ import annotations

import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from app.services.text_first_contract import SOURCE_TEXT_LAYER

# Closed tables (F1/F2/F3) — never extended ad hoc.
INPUT_BASIS_TEXT_LAYER = "text_layer"
INPUT_BASIS_VISUAL_ONLY = "visual_only"
INPUT_BASIS_MIXED = "mixed"

VERIFICATION_SOURCE_QUOTE = "quote_grounding"
VERIFICATION_SOURCE_PADDLEX = "paddlex_rec"
VERIFICATION_SOURCE_NONE = "none"

VERDICT_GROUNDED = "verified_grounding"
VERDICT_CONSISTENCY = "consistency_checked"
VERDICT_FLAGGED = "flagged"

QUOTE_TIER_VERBATIM = "verbatim"
QUOTE_TIER_NEAR = "near"
QUOTE_TIER_MISS = "miss"
QUOTE_SCORE_VERBATIM = 1.0
QUOTE_SCORE_NEAR = 0.7
QUOTE_SCORE_MISS = 0.0

# C1 calibration note: conservative initial line; follow-up calibration is a
# separate PR (contract §7). Single source of truth — report surface and the
# verdict step must reference THIS constant, never a second literal.
KIE_VERIFICATION_SCORE_THRESHOLD = 0.60

# Region coordinate containment tolerance (px), P2-4.
_REGION_TOLERANCE_PX = 1.0

_ZERO_WIDTH_CHARS = frozenset({"\u200b", "\u200c", "\u200d", "\ufeff"})


def _normalize(value: str) -> str:
    """F2 pinned normalizer: NFKC -> casefold -> collapse whitespace runs to
    single spaces -> strip zero-width characters (U+200B-200D / FEFF)."""
    text = unicodedata.normalize("NFKC", str(value))
    text = text.casefold()
    text = " ".join(text.split())
    return "".join(ch for ch in text if ch not in _ZERO_WIDTH_CHARS)


def quote_match(field_value: Any, page_text: Any) -> Tuple[str, float]:
    """Built-in quote grounding match (F2). Returns ``(tier, score)`` from
    the closed three-tier table; callers gate non-str inputs upstream
    (R4-P2-3: non-str value/text -> quote source unavailable -> none)."""
    norm_value = _normalize(field_value)
    norm_text = _normalize(page_text)
    if norm_value and norm_text and norm_value in norm_text:
        return QUOTE_TIER_VERBATIM, QUOTE_SCORE_VERBATIM
    compact_value = norm_value.replace(" ", "")
    compact_text = norm_text.replace(" ", "")
    if compact_value and compact_text and compact_value in compact_text:
        return QUOTE_TIER_NEAR, QUOTE_SCORE_NEAR
    return QUOTE_TIER_MISS, QUOTE_SCORE_MISS


def resolve_input_basis(page_sources: Any, selected_pages: Any) -> str:
    """Three-value ``input_basis`` (F1 / P2-1 clarifications).

    Denominator = ``kie_step``'s actual ``selected_pages`` (persisted as
    ``kie_meta.kie_pages_processed`` — existing key, zero new persistence).
    A selected page missing from ``page_sources`` counts as NON-text_layer
    (text_first docstring "absent" caliber). Empty/missing/unparseable
    ``selected_pages`` -> ``visual_only`` (conservative, G3).
    """
    if not isinstance(selected_pages, (list, tuple)):
        return INPUT_BASIS_VISUAL_ONLY
    try:
        pages = [int(p) for p in selected_pages]
    except (TypeError, ValueError):
        return INPUT_BASIS_VISUAL_ONLY
    if not pages:
        return INPUT_BASIS_VISUAL_ONLY
    sources = page_sources if isinstance(page_sources, dict) else {}
    text_layer_flags: List[bool] = []
    for page in pages:
        raw = sources.get(page) if page in sources else sources.get(str(page))
        text_layer_flags.append(str(raw or "") == SOURCE_TEXT_LAYER)
    if all(text_layer_flags):
        return INPUT_BASIS_TEXT_LAYER
    if not any(text_layer_flags):
        return INPUT_BASIS_VISUAL_ONLY
    return INPUT_BASIS_MIXED


def _polygon_coords(polygon: Any) -> List[float]:
    """Flat [x1, y1, x2, y2, ...] coordinates from a view-layer polygon
    (flat 8-number list or a list of [x, y] points); [] when unusable."""
    if not isinstance(polygon, (list, tuple)) or not polygon:
        return []
    if isinstance(polygon[0], (list, tuple)):
        coords: List[float] = []
        for point in polygon:
            if not isinstance(point, (list, tuple)) or len(point) < 2:
                return []
            try:
                coords.extend([float(point[0]), float(point[1])])
            except (TypeError, ValueError):
                return []
        return coords
    try:
        coords = [float(c) for c in polygon]
    except (TypeError, ValueError):
        return []
    return coords if len(coords) >= 4 and len(coords) % 2 == 0 else []


def _coords_within(coords: List[float], width: float, height: float, tol: float) -> bool:
    for x in coords[0::2]:
        if x < -tol or x > width + tol:
            return False
    for y in coords[1::2]:
        if y < -tol or y > height + tol:
            return False
    return True


def _regions_within_page(
    regions: Any,
    width: int,
    height: int,
    tol: float = _REGION_TOLERANCE_PX,
) -> bool:
    """P2-4 same-source guard: every field region's coordinates fall inside
    the OCR page-image bounds (``width`` x ``height`` probed from the actual
    OCR'd image). Empty/unusable regions -> False (fail-closed)."""
    if not isinstance(regions, list) or not regions:
        return False
    for region in regions:
        if not isinstance(region, dict):
            return False
        coords = _polygon_coords(region.get("polygon"))
        if not coords:
            return False
        if not _coords_within(coords, float(width), float(height), tol):
            return False
    return True


def _region_rects(regions: List[Any]) -> List[List[float]]:
    """Reduce field regions to ``[x1, y1, x2, y2]`` rectangles for the
    overlap test (bounding box of each polygon)."""
    rects: List[List[float]] = []
    for region in regions:
        if not isinstance(region, dict):
            continue
        coords = _polygon_coords(region.get("polygon"))
        if not coords:
            continue
        xs, ys = coords[0::2], coords[1::2]
        rects.append([min(xs), min(ys), max(xs), max(ys)])
    return rects


def _overlap_area(rect_a: List[float], rect_b: List[float]) -> float:
    overlap_w = min(rect_a[2], rect_b[2]) - max(rect_a[0], rect_b[0])
    overlap_h = min(rect_a[3], rect_b[3]) - max(rect_a[1], rect_b[1])
    return max(0.0, overlap_w) * max(0.0, overlap_h)


def _join_score(field: Dict[str, Any], entry: Any) -> Optional[float]:
    """paddlex_rec join (F2 / P2-4): guards + min rec_scores of overlapping
    word boxes. Any guard failure -> None (caller lowers to ``none``).

    Guards: entry exists; probed ``width``/``height`` positive integers; the
    field bbox carries polygon regions (span-only fields do not join); all
    region coordinates inside the page bounds (same-source containment);
    at least one word box overlaps a field region with area > 0.
    """
    if not isinstance(field, dict) or not isinstance(entry, dict):
        return None
    try:
        width = int(entry.get("width") or 0)
        height = int(entry.get("height") or 0)
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    bbox = field.get("bbox")
    regions = bbox.get("regions") if isinstance(bbox, dict) else None
    if not isinstance(regions, list) or not regions:
        return None
    if not _regions_within_page(regions, width, height):
        return None
    rects = _region_rects(regions)
    if not rects:
        return None
    boxes = entry.get("boxes") if isinstance(entry.get("boxes"), list) else []
    scores = entry.get("scores") if isinstance(entry.get("scores"), list) else []
    matched: List[float] = []
    for idx, box in enumerate(boxes):
        if not isinstance(box, (list, tuple)) or len(box) < 4:
            continue
        try:
            box_rect = [float(box[0]), float(box[1]), float(box[2]), float(box[3])]
        except (TypeError, ValueError):
            continue
        if not any(_overlap_area(rect, box_rect) > 0.0 for rect in rects):
            continue
        try:
            matched.append(float(scores[idx]))
        except (TypeError, ValueError, IndexError):
            matched.append(0.0)
    if not matched:
        return None
    return min(matched)


def _valid_page(raw: Any) -> Optional[int]:
    try:
        page = int(raw)
    except (TypeError, ValueError):
        return None
    return page if page > 0 else None


def _dict_lookup(mapping: Dict[str, Any], page: int) -> Any:
    return mapping.get(page) if page in mapping else mapping.get(str(page))


def _verify_one_field(
    name: str,
    field: Dict[str, Any],
    sources: Dict[str, Any],
    texts: Dict[str, Any],
    rec: Dict[str, Any],
    doc_conservation_failed: bool,
    field_results: Dict[str, Any],
) -> Dict[str, Any]:
    """Source determination + verdict sequence (F2/F3, single pass)."""
    bbox_page = _valid_page(field.get("bbox_page"))
    if bbox_page is None:
        # F1: missing/illegal page -> the field joins neither line (G3 none).
        return {"source": VERIFICATION_SOURCE_NONE}
    page_source = _dict_lookup(sources, bbox_page)
    is_text_layer = str(page_source or "") == SOURCE_TEXT_LAYER

    if is_text_layer:
        # Quote grounding line: gated on page presence in the persisted
        # text (doc-type whitelist is enforced upstream by the step, which
        # passes an empty ``texts`` map for non-whitelisted types — R5-P2-6).
        page_text = _dict_lookup(texts, bbox_page)
        value = field.get("value")
        if not isinstance(page_text, str) or not isinstance(value, str):
            return {"source": VERIFICATION_SOURCE_NONE}
        tier, score = quote_match(value, page_text)
        source = VERIFICATION_SOURCE_QUOTE
    else:
        # paddlex_rec line: open to every non-text_layer page (fused_ocr /
        # visual_only), guarded fail-closed by the same-source join.
        entry = _dict_lookup(rec, bbox_page)
        score = _join_score(field, entry)
        if score is None:
            return {"source": VERIFICATION_SOURCE_NONE}
        source = VERIFICATION_SOURCE_PADDLEX
        tier = None

    # Verdict sequence (F3). Step 0 short-circuit already returned above.
    field_row = field_results.get(name) if isinstance(field_results, dict) else None
    field_format_failed = isinstance(field_row, dict) and field_row.get("valid") is False
    if doc_conservation_failed or field_format_failed:
        verdict = VERDICT_FLAGGED  # step 1 (R3-P2-1 granularity)
    elif score is not None and score < KIE_VERIFICATION_SCORE_THRESHOLD:
        verdict = VERDICT_FLAGGED  # step 2
    elif tier in (QUOTE_TIER_VERBATIM, QUOTE_TIER_NEAR):
        verdict = VERDICT_GROUNDED  # step 3 (score synced into the object)
    elif source == VERIFICATION_SOURCE_PADDLEX:
        verdict = VERDICT_CONSISTENCY  # step 4 (page source != text_layer)
    else:
        verdict = VERDICT_FLAGGED  # step 5
    return {
        "source": source,
        "score": round(float(score), 4),
        "verdict": verdict,
    }


def assign_verdict(
    fields_v2: Any,
    page_sources: Any,
    page_texts: Any,
    rec_by_page: Any,
    *,
    validation: Any = None,
    conservation: Any = None,
) -> Any:
    """Pure judge (F3): produce/backfill each field's ``verification`` object.

    Four positional contract params; ``validation`` (``kie_validation`` rows)
    and ``conservation`` (``kie_validation_conservation`` rows) ride as
    keyword-only optionals — F3 step 1 needs them and the contract pins the
    four-param positional surface, so this extension is a registered
    deviation candidate (候 D 追认, review-06 trace). ``items`` and non-dict
    fields produce NO verification (R5-P2-3). Returns a new structure; the
    input is not mutated.
    """
    if not isinstance(fields_v2, dict) or not isinstance(fields_v2.get("fields"), dict):
        return fields_v2
    sources = page_sources if isinstance(page_sources, dict) else {}
    texts = page_texts if isinstance(page_texts, dict) else {}
    rec = rec_by_page if isinstance(rec_by_page, dict) else {}
    cons_rows = conservation if isinstance(conservation, list) else []
    doc_conservation_failed = any(
        isinstance(row, dict) and row.get("passed") is False for row in cons_rows
    )
    field_results = (
        (validation or {}).get("validation_field_results")
        if isinstance(validation, dict)
        else {}
    )

    out_fields: Dict[str, Any] = {}
    for name, field in fields_v2["fields"].items():
        if not isinstance(field, dict) or name == "items":
            out_fields[name] = field
            continue
        new_field = dict(field)
        new_field["verification"] = _verify_one_field(
            name,
            new_field,
            sources,
            texts,
            rec,
            doc_conservation_failed,
            field_results,
        )
        out_fields[name] = new_field
    out = dict(fields_v2)
    out["fields"] = out_fields
    return out


def verification_counts(fields_v2: Any) -> Dict[str, Any]:
    """Four-bucket verdict counts + source grouping (R4-P0-1 / R5-P2-3).

    Field set = ``fields`` keys minus ``items``; identity:
    three verdict buckets + ``unverified`` == field_total. A field with no
    ``verification`` object or ``source=none`` lands in ``unverified``
    ("no verification input" is not a verdict, R4-P0-1).
    """
    counts = {
        VERDICT_GROUNDED: 0,
        VERDICT_CONSISTENCY: 0,
        VERDICT_FLAGGED: 0,
        "unverified": 0,
    }
    source_counts: Dict[str, int] = {}
    field_total = 0
    fields = fields_v2.get("fields") if isinstance(fields_v2, dict) else None
    if isinstance(fields, dict):
        for name, field in fields.items():
            if name == "items" or not isinstance(field, dict):
                continue
            field_total += 1
            verification = field.get("verification")
            if not isinstance(verification, dict):
                counts["unverified"] += 1
                continue
            source = str(verification.get("source") or "")
            source_counts[source] = source_counts.get(source, 0) + 1
            if source == VERIFICATION_SOURCE_NONE:
                counts["unverified"] += 1
                continue
            verdict = str(verification.get("verdict") or "")
            if verdict in (VERDICT_GROUNDED, VERDICT_CONSISTENCY, VERDICT_FLAGGED):
                counts[verdict] += 1
            else:
                counts["unverified"] += 1
    return {
        "verdict_counts": counts,
        "source_counts": source_counts,
        "field_total": field_total,
    }


def verification_summary(fields_v2: Any, input_basis: str) -> Dict[str, Any]:
    """Top-level report section payload (F3 / R5-P2-5 threshold single source).

    Written by the orchestration step into ``result["verification"]``; the
    report reads the result dict by key (zero cross-domain import). Default
    off -> the step never runs -> the key is absent -> zero surface (G1).
    """
    payload = {"enabled": True, "input_basis": str(input_basis or "")}
    payload.update(verification_counts(fields_v2))
    payload["score_threshold"] = KIE_VERIFICATION_SCORE_THRESHOLD
    return payload
