"""Generic KIE field validation engine (date / currency / regex)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.services.kie.field_merge import sum_items_count
from app.services.kie_default_rules import default_rules_for_document_type  # noqa: F401 (re-export: the mapping moved to the shared leaf in runs/split batch 2)


_DATE_PATTERNS = [
    r"^\d{4}-\d{2}-\d{2}$",
    r"^\d{2}/\d{2}/\d{4}$",
    r"^\d{2}-\d{2}-\d{4}$",
]

_CURRENCY_PATTERN = re.compile(r"^[\$€£]?\s*-?\d{1,3}(?:,\d{3})*(?:\.\d{2})?$")


def validate_date(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    for pattern in _DATE_PATTERNS:
        if re.match(pattern, text):
            return True
    return False


def validate_currency(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    return bool(_CURRENCY_PATTERN.match(text))


def validate_regex(value: Any, pattern: str) -> bool:
    text = str(value or "").strip()
    if not text or not pattern:
        return False
    try:
        return bool(re.match(pattern, text))
    except re.error:
        return False


def validate_kie_fields(
    fields: Dict[str, Any],
    rules: Optional[Dict[str, Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """
    Validate extracted KIE fields against optional rules.

    rules example: {"invoice_date": {"type": "date"}, "total": {"type": "currency"}}
    """
    rules = rules or {}
    field_results: Dict[str, Any] = {}
    passed = 0
    failed = 0

    for name, value in (fields or {}).items():
        rule = rules.get(name, {})
        rule_type = (rule.get("type") or "").strip().lower()
        ok = True
        if rule_type == "date":
            ok = validate_date(value)
        elif rule_type == "currency":
            ok = validate_currency(value)
        elif rule_type == "regex" and rule.get("pattern"):
            ok = validate_regex(value, rule["pattern"])
        field_results[name] = {"valid": ok, "value": value, "rule": rule_type or "none"}
        if ok:
            passed += 1
        else:
            failed += 1

    return {
        "validation_passed": failed == 0,
        "validation_fields_passed": passed,
        "validation_fields_failed": failed,
        "validation_field_results": field_results,
    }


# ---------------------------------------------------------------------------
# P-KIE-P1 B4 (pack-phase123-v2 B4): cross-field conservation validator.
# Additive only: the rule_type engine above keeps its behavior untouched
# (v1 nodes keep feeding it, semantics unchanged).

_CONSERVATION_DOC_TYPES = frozenset({"invoice", "receipt"})
_TAX_RATE_MAX_DEFAULT = 0.30
# P9 epsilon (pack-p2b-v1 §0-2, agentD ruling 2026-12-23): absolute amount
# tolerance for add-equations. 0.005 absorbs float tail error (~1e-12 on
# cent-precision sums) without masking any real 0.01-grade difference.
# Replaces the old tolerance*2 (0.02) add-equation tolerance, which could
# mask genuine 1-2 cent mismatches.
_AMOUNT_EPSILON = 0.005


def _unpack_amount(x: Any) -> Any:
    """v1/v2 dual-form unwrap: {"value": ...} dict -> inner value; plain
    value passes through. Single entry point for conservation operands."""
    if isinstance(x, dict) and "value" in x:
        return x["value"]
    return x


def _parse_amount(x: Any) -> Optional[float]:
    """Parse an amount with the same tolerance family as the currency rule
    (currency symbol, thousands separators incl. CJK comma). Returns None on
    failure -- callers must NOT silently skip (note="non-numeric", P9b)."""
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    text = str(_unpack_amount(x) or "").strip()
    if not text:
        return None
    cleaned = (
        text.replace("$", "")
        .replace("€", "")
        .replace("£", "")
        .replace("¥", "")
        .replace("￥", "")
        .replace(",", "")
        .replace("，", "")
        .strip()
    )
    try:
        return float(cleaned)
    except ValueError:
        return None


def _operand_value(raw: Any) -> tuple:
    """(status, value): status ∈ {"ok", "missing", "bad"}; "missing" = the
    operand is absent/empty (P11 normalization collapses word faces to "",
    landing here); "bad" = non-empty but unparseable (P9b: noted
    "non-numeric" in the entry, never silent)."""
    if raw is None:
        return "missing", None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return "ok", float(raw)
    text = str(_unpack_amount(raw) or "").strip()
    if not text:
        return "missing", None
    value = _parse_amount(raw)
    if value is None:
        return "bad", None
    return "ok", value


def _conservation_items_rows(fields: Any) -> List[Any]:
    source = fields
    if isinstance(fields, dict) and isinstance(fields.get("fields"), dict):
        source = fields["fields"]
    items = source.get("items") if isinstance(source, dict) else None
    items = _unpack_amount(items)
    return items if isinstance(items, list) else []


def _declared_items_count(fields: Any) -> int:
    """Declared line-item count for the pinned row-completeness equation.

    Unwraps v2 object-form items/line_items before delegating to
    `sum_items_count`, so a fields_v2 wrapper yields the declared length
    instead of 0. `sum_items_count` itself stays untouched (A6 contract).
    """
    source = fields
    if isinstance(fields, dict) and isinstance(fields.get("fields"), dict):
        source = fields["fields"]
    if not isinstance(source, dict):
        return 0
    unwrapped = {
        key: _unpack_amount(source[key])
        for key in ("items", "line_items")
        if key in source
    }
    return sum_items_count(unwrapped)


def _conservation_operand(fields: Any, name: str) -> Any:
    source = fields
    if isinstance(fields, dict) and isinstance(fields.get("fields"), dict):
        source = fields["fields"]
    return source.get(name) if isinstance(source, dict) else None


def _equation_entry(equation: str, lhs: Any, rhs: Any, passed: bool, note: Optional[str] = None) -> Dict[str, Any]:
    entry: Dict[str, Any] = {
        "equation": equation,
        "lhs": lhs,
        "rhs": rhs,
        "passed": passed,
    }
    if note:
        entry["note"] = note
    return entry


def _sum_equation(
    equation: str,
    subtotal_raw: Any,
    rows: List[Any],
    column: str,
    tolerance: float,
) -> Optional[Dict[str, Any]]:
    """subtotal == Σ items.<column>; omitted when operands missing/empty;
    parse failure -> passed=false + note="non-numeric" (P9b, never silent)."""
    subtotal = _parse_amount(subtotal_raw) if subtotal_raw is not None else None
    if subtotal is None:
        return None
    total = 0.0
    parse_failed = False
    for row in rows:
        if not isinstance(row, dict) or column not in row:
            continue
        amount = _parse_amount(row[column])
        if amount is None:
            if str(_unpack_amount(row.get(column)) or "").strip():
                parse_failed = True
            continue
        total += amount
    if parse_failed:
        return _equation_entry(equation, subtotal, None, False, "non-numeric")
    tol = tolerance * max(len(rows), 1)
    return _equation_entry(equation, subtotal, round(total, 2), abs(subtotal - total) <= tol)


def _rhs_names(equation: str, n_parts: int) -> List[str]:
    """Operand names for the sum side, derived from the equation string
    ("total == subtotal + tax + tip" -> ["subtotal", "tax", "tip"]); empty
    when the shape does not match (generic note fallback)."""
    try:
        names = [t.strip() for t in equation.split("==", 1)[1].split("+")]
    except IndexError:
        return []
    return names if len(names) == n_parts else []


def _add_equation(
    equation: str,
    lhs_raw: Any,
    rhs_raw: Any,
    tolerance: float,
    results: List[Dict[str, Any]],
    subset_note: Optional[str] = None,
) -> None:
    """lhs == rhs where rhs_raw may be a single operand or a tuple of
    operands (summed).

    P9 (pack-p2b-v1 §0.5 Q3, agentD ruling 2026-12-23):
    - missing operands are excluded from the sum (subset comparison) and
      noted "<name> missing" in the entry (never silent);
    - unparseable operands -> passed=false + note="non-numeric";
    - an unevaluable equation fails closed so an empty run can never pass
      silently (A3 guard): lhs missing -> passed=false with note
      "lhs missing" (or "all operands missing" when the sum side has no
      operands either);
    - lhs present with no rhs operands at all keeps the B4 omission
      contract ("该字段存在且非空时"): a sum equation without addends
      verifies nothing, and total-only extraction is legitimate;
    - amount comparison uses the pinned absolute epsilon _AMOUNT_EPSILON
      (0.005); `tolerance` is retained for call-site compatibility only.
    `subset_note` carries dispatch-level exclusions (receipt tip branch).
    """
    parts = rhs_raw if isinstance(rhs_raw, tuple) else (rhs_raw,)
    names = _rhs_names(equation, len(parts))
    lhs_status, lhs = _operand_value(lhs_raw)
    rhs = 0.0
    bad = False
    missing: List[str] = []
    rhs_present = 0
    for idx, part in enumerate(parts):
        status, value = _operand_value(part)
        if status == "missing":
            missing.append(names[idx] if names else f"operand {idx}")
            continue
        if status == "bad":
            bad = True
            continue
        rhs += value
        rhs_present += 1
    if lhs_status == "missing":
        if rhs_present == 0 and not bad:
            results.append(
                _equation_entry(
                    equation, None, round(rhs, 2), False, "all operands missing"
                )
            )
        else:
            results.append(
                _equation_entry(equation, None, round(rhs, 2), False, "lhs missing")
            )
        return
    if bad or lhs_status == "bad":
        results.append(
            _equation_entry(equation, lhs, round(rhs, 2), False, "non-numeric")
        )
        return
    if rhs_present == 0:
        # B4 omission contract: no addends to verify against.
        return
    notes: List[str] = []
    if subset_note:
        notes.append(subset_note)
    notes.extend(f"{name} missing" for name in missing)
    note = "; ".join(notes) or None
    results.append(
        _equation_entry(equation, lhs, round(rhs, 2), abs(lhs - rhs) <= _AMOUNT_EPSILON, note)
    )


def validate_conservation(
    doc_type: str,
    fields: Any,
    tolerance_per_item: float = 0.01,
    tax_rate_max: float = _TAX_RATE_MAX_DEFAULT,
) -> List[Dict[str, Any]]:
    """Cross-field conservation checks (pack v2 B4; equation set dispatched
    by doc_type). Failures never mutate values and never pass silently --
    entries carry passed=false and flow into the HITL review list (B5,
    flag reason = conservation).

    Accepts v1 plain-value dicts or the fields_v2 §2.0 structure
    ({"fields": {...}} wrapper); operands are unwrapped via _unpack_amount.
    Returns [{"equation", "lhs", "rhs", "passed", "note"?}].
    """
    results: List[Dict[str, Any]] = []
    dt = (doc_type or "").strip().lower()
    if dt not in _CONSERVATION_DOC_TYPES or not isinstance(fields, dict):
        return results

    rows = _conservation_items_rows(fields)

    if dt == "invoice":
        entry = _sum_equation(
            "subtotal == Σ items.amount",
            _conservation_operand(fields, "subtotal"),
            rows,
            "amount",
            tolerance_per_item,
        )
        if entry:
            results.append(entry)
        _add_equation(
            "total == subtotal + tax_total",
            _conservation_operand(fields, "total"),
            (
                _conservation_operand(fields, "subtotal"),
                _conservation_operand(fields, "tax_total"),
            ),
            tolerance_per_item,
            results,
        )
        previous_balance = _conservation_operand(fields, "previous_unpaid_balance")
        if previous_balance is not None and str(_unpack_amount(previous_balance) or "").strip():
            _add_equation(
                "amount_due == total + previous_unpaid_balance",
                _conservation_operand(fields, "amount_due"),
                (
                    _conservation_operand(fields, "total"),
                    previous_balance,
                ),
                tolerance_per_item,
                results,
            )
        tax_name = "tax_total"
    else:
        entry = _sum_equation(
            "subtotal == Σ items.total_price",
            _conservation_operand(fields, "subtotal"),
            rows,
            "total_price",
            tolerance_per_item,
        )
        if entry:
            results.append(entry)
        tip = _conservation_operand(fields, "tip")
        tip_present = tip is not None and str(_unpack_amount(tip) or "").strip()
        if tip_present:
            _add_equation(
                "total == subtotal + tax + tip",
                _conservation_operand(fields, "total"),
                (
                    _conservation_operand(fields, "subtotal"),
                    _conservation_operand(fields, "tax"),
                    tip,
                ),
                tolerance_per_item,
                results,
            )
        else:
            _add_equation(
                "total == subtotal + tax",
                _conservation_operand(fields, "total"),
                (
                    _conservation_operand(fields, "subtotal"),
                    _conservation_operand(fields, "tax"),
                ),
                tolerance_per_item,
                results,
                subset_note="tip missing",
            )
        tax_name = "tax"

    # tax rate plausibility (shared): 0 <= tax/subtotal <= tax_rate_max
    tax_value = _parse_amount(_conservation_operand(fields, tax_name))
    subtotal_value = _parse_amount(_conservation_operand(fields, "subtotal"))
    if tax_value is not None and subtotal_value is not None and subtotal_value != 0:
        rate = tax_value / subtotal_value
        results.append(
            _equation_entry(
                f"{tax_name} / subtotal ∈ [0, {tax_rate_max}]",
                round(rate, 4),
                f"[0, {tax_rate_max}]",
                0.0 <= rate <= tax_rate_max,
            )
        )

    # row completeness: len(items) == sum_items_count (pinned equation)
    row_count = len(rows)
    declared = _declared_items_count(fields)
    results.append(
        _equation_entry(
            "len(items) == sum_items_count",
            row_count,
            declared,
            row_count == declared,
        )
    )
    return results
