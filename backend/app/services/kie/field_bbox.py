"""P-KIE-P1 B6: bbox alignment backfill (pack-phase123-v2 B6, T2).

Call site is the ENVELOPE stage (orchestration/steps/envelope.py): after
``build_view_layer`` has produced view elements and before
``view["fields_v2"]`` is written. ``kie_step`` runs earlier and cannot see
view-layer elements -- that sequencing fix is the P1-2 adjudication.

Two deterministic channels only (T2: model-emitted coordinates are NOT
implemented this pack):
- Channel A (page_text non-empty, born-digital / text_first): field value ->
  page_text span match (exact hit first, degraded case/whitespace-normalized)
  -> spans [{offset, length}].
- Channel B (view_elements non-empty): field value matched against element
  payload text (normalized substring/exact, P-002 value-match -> geometry
  caliber) -> regions [{pageNumber, polygon}].

Unmatched fields keep bbox=null -- fabricating coordinates is forbidden
(A1 degraded caliber). Items rows are not backfilled (MVP: top-level fields
only). Pure dict output; azure_schema.py untouched (T5).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


def _norm_with_map(text: str) -> Tuple[str, List[int]]:
    """Case/whitespace-normalized text plus an index map (normalized index
    -> original index) so normalized hits resolve to original offsets."""
    chars: List[str] = []
    idx_map: List[int] = []
    for i, ch in enumerate(text):
        if ch.isspace():
            if chars and chars[-1] != " ":
                chars.append(" ")
                idx_map.append(i)
        else:
            chars.append(ch.lower())
            idx_map.append(i)
    while chars and chars[-1] == " ":
        chars.pop()
        idx_map.pop()
    return "".join(chars), idx_map


def _match_span(value: str, page_text: str) -> Optional[Dict[str, int]]:
    """Exact hit first; degraded normalized match second. None = no match."""
    if not value or not page_text:
        return None
    exact = page_text.find(value)
    if exact >= 0:
        return {"offset": exact, "length": len(value)}
    norm, idx_map = _norm_with_map(page_text)
    vnorm = " ".join(value.split()).lower()
    if not vnorm or not idx_map:
        return None
    pos = norm.find(vnorm)
    if pos < 0:
        return None
    end_norm = pos + len(vnorm) - 1
    if end_norm >= len(idx_map):
        return None
    start = idx_map[pos]
    end = idx_map[end_norm] + 1
    return {"offset": start, "length": end - start}


def _match_region(
    value: str,
    view_elements: List[Any],
    page_number: int,
) -> Optional[Dict[str, Any]]:
    """Element payload-text match (normalized substring either direction,
    P-002 value-match caliber) -> BoundingRegion-shaped dict."""
    vnorm = " ".join(str(value).split()).lower()
    if not vnorm:
        return None
    for elem in view_elements:
        if not isinstance(elem, dict):
            continue
        payload = elem.get("payload") if isinstance(elem.get("payload"), dict) else {}
        text = str(payload.get("text") or "")
        tnorm = " ".join(text.split()).lower()
        if not tnorm:
            continue
        if tnorm in vnorm or vnorm in tnorm:
            polygon = elem.get("polygon")
            if isinstance(polygon, list) and polygon:
                return {"pageNumber": page_number, "polygon": list(polygon)}
    return None


def backfill_bbox(
    fields_v2: Any,
    view_elements: Any,
    page_text: Any = None,
    page_number: int = 1,
) -> Any:
    """Fill bbox {spans, regions} per top-level field in the fields_v2 §2.0
    structure; unmatched (and empty-valued) fields keep bbox=null. Items
    rows are not backfilled (MVP top-level only). Returns a new structure;
    the input is not mutated."""
    if not isinstance(fields_v2, dict):
        return fields_v2
    fields = fields_v2.get("fields")
    if not isinstance(fields, dict):
        return fields_v2
    elements = view_elements if isinstance(view_elements, list) else []
    text = page_text if isinstance(page_text, str) and page_text.strip() else None

    out_fields: Dict[str, Any] = {}
    for name, field in fields.items():
        if not isinstance(field, dict):
            out_fields[name] = field
            continue
        new_field = dict(field)
        if new_field.get("bbox") is not None:
            # Multi-page accumulation guard (envelope-stage loop calls this
            # once per page): a field already backfilled on an earlier page
            # keeps its bbox -- later pages only fill still-null fields.
            out_fields[name] = new_field
            continue
        value = field.get("value")
        if isinstance(value, list):
            # items rows not backfilled (MVP top-level only)
            out_fields[name] = new_field
            continue
        text_value = value.strip() if isinstance(value, str) else None
        bbox = None
        if text_value:
            if text:
                span = _match_span(text_value, text)
                if span:
                    bbox = {"spans": [span], "regions": []}
            if bbox is None and elements:
                region = _match_region(text_value, elements, page_number)
                if region:
                    bbox = {"spans": [], "regions": [region]}
        new_field["bbox"] = bbox
        out_fields[name] = new_field
    out = dict(fields_v2)
    out["fields"] = out_fields
    return out


def bbox_backfill_stats(fields_v2: Any) -> Dict[str, int]:
    """A1 coverage data source (pack B6): counts over top-level matchable
    (non-empty string valued) fields; empty values and items rows are not
    counted as unmatched."""
    stats = {
        "backfilled": 0,
        "span_channel": 0,
        "polygon_channel": 0,
        "unmatched": 0,
    }
    fields = fields_v2.get("fields") if isinstance(fields_v2, dict) else None
    if not isinstance(fields, dict):
        return stats
    for field in fields.values():
        if not isinstance(field, dict):
            continue
        value = field.get("value")
        if isinstance(value, list):
            continue
        if not isinstance(value, str) or not value.strip():
            continue
        bbox = field.get("bbox")
        if isinstance(bbox, dict) and (bbox.get("spans") or bbox.get("regions")):
            if bbox.get("spans"):
                stats["span_channel"] += 1
            if bbox.get("regions"):
                stats["polygon_channel"] += 1
            stats["backfilled"] += 1
        else:
            stats["unmatched"] += 1
    return stats
