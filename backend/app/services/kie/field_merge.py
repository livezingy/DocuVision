"""Merge per-page KIE field dicts into one document-level map."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional


_SKIP_MERGE_KEYS = frozenset({"raw_output"})
# "findings" joins the list whitelist in P-032 M3: pico findings accumulate
# per page (extend) instead of later pages silently overwriting earlier ones.
_LIST_MERGE_KEYS = frozenset({"items", "line_items", "findings"})


def _is_empty_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, (list, dict)) and len(value) == 0:
        return True
    return False


# P11c (pack-p2b-v1 §0.5 Q2): placeholder word faces Qwen may emit into
# `value` despite the prompt ban. Full-match (case-insensitive, after
# strip) only -- never substring; anything outside the vocabulary passes
# through untouched. Punctuation variants ("n/a.") are deliberately NOT
# in the set (agentD ruling 2026-12-23): they fall through to the P9b
# non-numeric annotation in field_validation. F2 (micro-patch 2026-12-24):
# the not_present spelling family (underscore / space / hyphen) is collected
# together under the same full-match rule -- never substring, never regex.
_WORD_FACE_VALUES = frozenset(
    {"not_present", "not present", "not-present", "none", "n/a", "n-a", "unknown"}
)


def _strip_word_face(value: Any) -> Any:
    """Single-point word-face normalization (P11c): in-vocabulary strings
    collapse to "" so presence resolves to not_present downstream; real
    values are returned unchanged."""
    if isinstance(value, str) and value.strip().lower() in _WORD_FACE_VALUES:
        return ""
    return value


def merge_kie_fields(
    fields_by_page: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Merge page dicts in ascending page order.

    Scalars: later non-empty overwrites earlier empty; conflicts favor later page.
    List keys (items, line_items, findings): extend in page order.
    raw_output: never merged into top-level.
    """
    merged: Dict[str, Any] = {}
    page_keys = sorted(fields_by_page.keys(), key=lambda k: int(k) if str(k).isdigit() else 0)

    for page_key in page_keys:
        page_fields = fields_by_page.get(page_key)
        if not isinstance(page_fields, dict):
            continue
        for key, value in page_fields.items():
            if key in _SKIP_MERGE_KEYS:
                continue
            if key in _LIST_MERGE_KEYS and isinstance(value, list):
                existing = merged.get(key)
                if isinstance(existing, list):
                    merged[key] = existing + value
                elif existing is None or _is_empty_value(existing):
                    merged[key] = list(value)
                else:
                    merged[key] = [existing] + list(value)
                continue
            if _is_empty_value(value):
                continue
            merged[key] = value

    return merged


def backfill_schema_keys(
    fields: Dict[str, Any],
    schema_keys: Iterable[str],
) -> Dict[str, Any]:
    """
    Backfill missing scalar schema keys with "" (never-omit contract).

    The KIE prompts instruct the model to never omit a key, but Qwen may still
    drop a key it cannot determine (P-034 round 3: carrier/limits omitted).
    Restoring presence with an empty value makes the X2/P1-3 acceptance criteria
    see a present key (carrier == "") instead of a KeyError / "key omitted"
    ambiguity. Empty strings are not "filled" values, so the fill-confidence and
    production-hit metrics are unaffected.

    List keys (items / line_items / findings) are left untouched: their empty
    semantics is ``[]`` and is handled by downstream consumers (e.g. the evidence
    gate treats a missing findings list as "no evidence findings").
    """
    if not isinstance(fields, dict):
        return fields
    for key in schema_keys:
        key = str(key)
        if key in fields:
            continue
        if key in _LIST_MERGE_KEYS:
            continue
        fields[key] = ""
    return fields


def sum_items_count(fields: Dict[str, Any]) -> int:
    items = fields.get("items")
    if isinstance(items, list):
        return len(items)
    line_items = fields.get("line_items")
    if isinstance(line_items, list):
        return len(line_items)
    return 0


# ---------------------------------------------------------------------------
# P-KIE-P1 B3 (pack-phase123-v2 §2.0/B3): v2 object-form normalization +
# presence resolution. Additive only: the three functions above keep their
# signatures and behavior untouched (consumer-protection contract, A6).
# T5 adjudication: v2 is a standalone lightweight structure; azure_schema.py
# stays untouched, BaseField is not wired.

PRESENCE_PRESENT = "present"
PRESENCE_NOT_PRESENT = "not_present"
PRESENCE_UNCERTAIN = "uncertain"
PRESENCE_ENUM = frozenset(
    {PRESENCE_PRESENT, PRESENCE_NOT_PRESENT, PRESENCE_UNCERTAIN}
)

# B3 threshold: module constant + parameter overridable (trial tuning).
PRESENCE_CONFIDENCE_THRESHOLD = 0.6

# Row-level "low_confidence": true (B1 rule 7 / B2 rule 8) maps missing
# per-cell confidence into the uncertain band for non-empty cells.
_ROW_LOW_CONFIDENCE_DEFAULT = 0.3

# Non-field keys that may appear in raw model output / carried v1 dicts.
_V2_META_KEYS = frozenset({"raw_output", "output_format", "_infer_ms"})

# English label hints for the empty-value uncertain/not_present split
# (first release covers English invoices/receipts; Chinese aliases post-trial
# per pack §6). Overridable via the label_aliases parameter.
_DEFAULT_LABEL_ALIASES = {
    "invoice_number": ("invoice number", "invoice no", "invoice #", "invoice nbr"),
    "receipt_number": ("receipt number", "receipt no", "receipt #"),
    "purchase_order": ("purchase order", "po number", "p.o.", "po #"),
    "previous_unpaid_balance": ("previous balance", "past due", "previous unpaid"),
    "remittance_address": ("remit to", "remittance", "remit address"),
    "billing_address": ("bill to", "billing address"),
    "shipping_address": ("ship to", "shipping address", "delivery address"),
    "service_address": ("service address", "service location"),
    "salesperson": ("salesperson", "sales person", "served by", "server"),
    "transaction_type": ("transaction type",),
}


def _unwrap_value(x: Any) -> Any:
    """v1/v2 dual-form unwrap: {"value": ...} dict -> inner value."""
    if isinstance(x, dict) and "value" in x:
        return x["value"]
    return x


def _coerce_confidence(raw: Any) -> Optional[float]:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    return value if 0.0 <= value <= 1.0 else None


def _resolve_label_signal(
    field_name: str,
    page_text: str,
    label_aliases: Optional[Dict[str, Any]],
) -> bool:
    """True when a label word for field_name appears in page_text (strong
    signal that the field exists but its value could not be extracted)."""
    if not field_name:
        return False
    table = dict(_DEFAULT_LABEL_ALIASES)
    if label_aliases:
        table.update(label_aliases)
    normalized = " ".join(str(page_text).lower().split())
    if not normalized:
        return False
    candidates = list(table.get(field_name, ()))
    humanized = field_name.replace("_", " ")
    if humanized != field_name:
        candidates.append(humanized)
    for candidate in candidates:
        if candidate and candidate.lower() in normalized:
            return True
    return False


def resolve_presence(
    value: Any,
    confidence: Any,
    page_text: Any = None,
    threshold: float = PRESENCE_CONFIDENCE_THRESHOLD,
    *,
    field_name: str = "",
    label_aliases: Optional[Dict[str, Any]] = None,
) -> str:
    """Rule-first three-state presence resolution (pack v2 B3, T3).

    - non-empty value + confidence < threshold -> uncertain
    - non-empty value otherwise (confidence None = unknown, attaining) -> present
    - empty value + page_text None (image channel) -> not_present (degraded
      honest boundary: label-signal channel unavailable, trial records dist.)
    - empty value + page_text label signal -> uncertain; else -> not_present

    Accepts v1 plain values or v2 {"value": ...} dicts (dual-form unwrap).
    `field_name` / `label_aliases` are keyword-only additions beyond the
    pack-pinned positional signature (the label-word rule needs the field
    identity; default-off keeps the pinned call form valid) -- deviation
    logged in the execution trace.
    """
    inner = _unwrap_value(value)
    if not _is_empty_value(inner):
        if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
            if float(confidence) < threshold:
                return PRESENCE_UNCERTAIN
        return PRESENCE_PRESENT
    if page_text is None:
        return PRESENCE_NOT_PRESENT
    if _resolve_label_signal(field_name, str(page_text), label_aliases):
        return PRESENCE_UNCERTAIN
    return PRESENCE_NOT_PRESENT


def _normalize_row_v2(
    row: Dict[str, Any],
    threshold: float = PRESENCE_CONFIDENCE_THRESHOLD,
) -> Dict[str, Any]:
    """Normalize one items row: per-cell v2 objects; strip row-level
    presence/low_confidence keys, mapping row-level low_confidence to
    uncertain-band confidence on non-empty cells."""
    row_low = row.get("low_confidence") is True
    normalized: Dict[str, Any] = {}
    for col, cell in row.items():
        if col in ("low_confidence", "presence"):
            continue
        cell_conf = None
        presence = None
        word_face = False
        if isinstance(cell, dict) and "value" in cell:
            inner = cell.get("value")
            word_face = (
                isinstance(inner, str)
                and inner.strip().lower() in _WORD_FACE_VALUES
            )
            if word_face:
                inner = ""
            cell_conf = _coerce_confidence(cell.get("confidence"))
            presence = cell.get("presence")
            if presence not in PRESENCE_ENUM:
                presence = None
        else:
            inner = _strip_word_face(cell)
            word_face = inner == "" and isinstance(cell, str)
        if cell_conf is None and row_low and not _is_empty_value(inner):
            cell_conf = _ROW_LOW_CONFIDENCE_DEFAULT
        if presence is None:
            if _is_empty_value(inner):
                presence = PRESENCE_NOT_PRESENT
            elif cell_conf is not None and cell_conf < threshold:
                presence = PRESENCE_UNCERTAIN
            else:
                presence = PRESENCE_PRESENT
        if word_face:
            # Model-claimed "present" on a placeholder word face is not
            # trusted: collapse to not_present (P11 acceptance ①).
            presence = PRESENCE_NOT_PRESENT
        normalized[str(col)] = {
            "value": inner,
            "confidence": cell_conf,
            "presence": presence,
        }
    return normalized


def _normalize_list_v2(
    key: str,
    values: List[Any],
    threshold: float = PRESENCE_CONFIDENCE_THRESHOLD,
) -> Dict[str, Any]:
    rows = [
        _normalize_row_v2(row, threshold) if isinstance(row, dict) else row
        for row in values
    ]
    return {
        "value": rows,
        "confidence": None,
        "presence": PRESENCE_NOT_PRESENT if not rows else PRESENCE_PRESENT,
        "bbox": None,
    }


def normalize_v2(
    raw_fields: Any,
    doc_type: str,
    page_text: Any = None,
    threshold: float = PRESENCE_CONFIDENCE_THRESHOLD,
    label_aliases: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Normalize raw KIE output into the fields_v2 structure (pack §2.0,
    without bbox -- B6 backfills it in the envelope stage).

    - v2 object-form input ({"value", "confidence", "presence"}): missing
      presence/confidence backfilled by rule (resolve_presence, incl. the
      empty-value label-signal branch when page_text is provided).
    - v1 plain-value input: wrapped per the pinned mapping (non-empty ->
      present / empty -> not_present, confidence=None).
    - Word-face values (P11c): placeholder strings ("not_present", "none",
      "n/a", "n-a", "unknown" -- case-insensitive full match) collapse to
      "" with presence=not_present, regardless of a model-claimed presence.
    - non-field keys (raw_output / output_format / _infer_ms) are dropped.
    """
    if not isinstance(raw_fields, dict):
        raw_fields = {}
    fields: Dict[str, Any] = {}
    for raw_key, val in raw_fields.items():
        key = str(raw_key)
        if key in _V2_META_KEYS:
            continue
        if isinstance(val, list):
            fields[key] = _normalize_list_v2(key, val, threshold)
            continue
        if isinstance(val, dict) and "value" in val:
            inner = val.get("value")
            word_face = (
                isinstance(inner, str)
                and inner.strip().lower() in _WORD_FACE_VALUES
            )
            if word_face:
                inner = ""
            conf = _coerce_confidence(val.get("confidence"))
            presence = val.get("presence")
            if presence not in PRESENCE_ENUM:
                presence = None
            if isinstance(inner, list):
                fields[key] = _normalize_list_v2(key, inner, threshold)
                fields[key]["confidence"] = conf
                if presence is not None:
                    fields[key]["presence"] = presence
                continue
            if presence is None:
                presence = resolve_presence(
                    inner,
                    conf,
                    page_text,
                    threshold,
                    field_name=key,
                    label_aliases=label_aliases,
                )
            if word_face:
                # Model-claimed "present" on a placeholder word face is not
                # trusted: collapse to not_present (P11 acceptance ①).
                presence = PRESENCE_NOT_PRESENT
            fields[key] = {
                "value": inner,
                "confidence": conf,
                "presence": presence,
                "bbox": None,
            }
            continue
        # v1 plain value: pinned empty/real mapping, confidence=None
        val = _strip_word_face(val)
        fields[key] = {
            "value": val,
            "confidence": None,
            "presence": (
                PRESENCE_NOT_PRESENT if _is_empty_value(val) else PRESENCE_PRESENT
            ),
            "bbox": None,
        }
    return {
        "schema_version": 2,
        "doc_type": str(doc_type or ""),
        "fields": fields,
    }


def presence_counts(fields_v2: Any) -> Dict[str, int]:
    """Aggregate top-level presence counts from a fields_v2 structure
    (accepts the §2.0 wrapper or a bare {name: field_v2} dict)."""
    counts = {p: 0 for p in PRESENCE_ENUM}
    source = fields_v2
    if isinstance(fields_v2, dict) and isinstance(fields_v2.get("fields"), dict):
        source = fields_v2["fields"]
    if isinstance(source, dict):
        for val in source.values():
            if isinstance(val, dict) and val.get("presence") in counts:
                counts[val["presence"]] += 1
    return counts


def mean_present_confidence(fields_v2: Any) -> Optional[float]:
    """Arithmetic mean of confidence over present fields (B5
    metadata.kie_confidence_mean source; None when no present field carries
    a numeric confidence)."""
    source = fields_v2
    if isinstance(fields_v2, dict) and isinstance(fields_v2.get("fields"), dict):
        source = fields_v2["fields"]
    if not isinstance(source, dict):
        return None
    values = [
        float(val["confidence"])
        for val in source.values()
        if isinstance(val, dict)
        and val.get("presence") == PRESENCE_PRESENT
        and isinstance(val.get("confidence"), (int, float))
        and not isinstance(val.get("confidence"), bool)
    ]
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def merge_fields_v2(
    fields_v2_by_page: Dict[str, Any],
    doc_type: str,
) -> Optional[Dict[str, Any]]:
    """Merge per-page fields_v2 structures into one document-level §2.0 dict
    (B5 multipage path). Semantics mirror merge_kie_fields: scalars — later
    non-empty overwrites earlier empty; list values extend in page order.
    Returns None when no page carries a v2 structure."""
    merged_fields: Dict[str, Any] = {}
    page_keys = sorted(
        fields_v2_by_page.keys(),
        key=lambda k: int(k) if str(k).isdigit() else 0,
    )
    for page_key in page_keys:
        page_v2 = fields_v2_by_page.get(page_key)
        fields = page_v2.get("fields") if isinstance(page_v2, dict) else None
        if not isinstance(fields, dict):
            continue
        for name, field in fields.items():
            existing = merged_fields.get(name)
            if existing is None or _is_empty_value(existing.get("value")):
                merged_fields[name] = field
                continue
            if _is_empty_value(field.get("value")):
                continue
            if (
                isinstance(field.get("value"), list)
                and isinstance(existing.get("value"), list)
            ):
                merged_fields[name] = dict(
                    existing, value=existing["value"] + field["value"]
                )
                continue
            merged_fields[name] = field
    if not merged_fields:
        return None
    return {
        "schema_version": 2,
        "doc_type": str(doc_type or ""),
        "fields": merged_fields,
    }
