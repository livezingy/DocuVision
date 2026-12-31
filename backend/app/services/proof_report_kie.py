"""KIE evidence sections for the proof report (P-KIE-P4 W2).

Split out of ``proof_report`` to keep that module within the 500-line budget
(R-a, scripts/lint_file_size.py); same report domain, no cross-domain imports.
Both the data shaping (``kie_report_sections``) and the HTML block
(``append_kie_sections``) read only the task result fields: ``view.fields_v2``,
``validation_conservation`` (three known shapes) and ``kie_meta``. Absent data
yields empty lists/dicts — never invented.
"""

from __future__ import annotations

import html as _html
import json
from typing import Any, Dict, List

KIE_LITERALS: Dict[str, Dict[str, str]] = {
    "en": {
        "kie_fields_title": "KIE fields",
        "kie_meta_title": "KIE summary",
        "kie_items_count": "Line items",
        "validation_conservation_title": "Validation conservation",
        "col_field": "Field",
        "col_value": "Value",
        "col_confidence": "Confidence",
        "col_presence": "Presence",
        "col_equation": "Rule",
        "col_lhs": "LHS",
        "col_rhs": "RHS",
        "col_result": "Result",
        "result_pass": "pass",
        "result_fail": "fail",
        "kie_degraded_note": "Image input: annotated.pdf carries the original image; bounding-box annotation is not available yet.",
        "col_stage": "Stage",
    },
    "zh": {
        "kie_fields_title": "KIE 字段",
        "kie_meta_title": "KIE 摘要",
        "kie_items_count": "明细行",
        "validation_conservation_title": "守恒校验",
        "col_field": "字段",
        "col_value": "值",
        "col_confidence": "置信度",
        "col_presence": "存在性",
        "col_equation": "规则",
        "col_lhs": "左值",
        "col_rhs": "右值",
        "col_result": "结果",
        "result_pass": "通过",
        "result_fail": "失败",
        "kie_degraded_note": "图片输入：annotated.pdf 为原图直拷；逐框标注能力暂未开放。",
        "col_stage": "阶段",
    },
}


def _esc(value: Any) -> str:
    return _html.escape(str(value), quote=True)


def kie_report_sections(result: Dict[str, Any]) -> Dict[str, Any]:
    """KIE evidence sections (kie_fields / validation_conservation / kie_meta)."""
    view = result.get("view") if isinstance(result.get("view"), dict) else {}
    fields_v2 = view.get("fields_v2") if isinstance(view.get("fields_v2"), dict) else {}
    kie_meta = result.get("kie_meta") if isinstance(result.get("kie_meta"), dict) else {}
    raw_fields = fields_v2.get("fields") if isinstance(fields_v2.get("fields"), dict) else {}
    doc_type = str(fields_v2.get("doc_type") or kie_meta.get("resolved_document_type") or "").strip().lower()

    fields: List[Dict[str, Any]] = []
    items_count = 0
    for name, entry in raw_fields.items():
        if name == "items":
            value = entry.get("value") if isinstance(entry, dict) else None
            if isinstance(value, list):
                items_count = len(value)
            continue
        if not isinstance(entry, dict):
            continue
        raw_value = entry.get("value")
        if raw_value is None:
            text = ""
        elif isinstance(raw_value, str):
            text = raw_value
        else:
            text = json.dumps(raw_value, ensure_ascii=False)
        row = {
            "name": str(name),
            "value": text,
            "confidence": entry.get("confidence"),
            "presence": str(entry.get("presence") or ""),
        }
        # P-063 F3: per-field verification object (source=none rows carry
        # only "source") + document-level input_basis redundant presentation
        # (R3-P2-6). Keys join the row ONLY when present — default off keeps
        # every row byte-identical to baseline (G1, no null keys).
        if entry.get("verification") is not None:
            row["verification"] = entry.get("verification")
        if fields_v2.get("input_basis"):
            row["input_basis"] = fields_v2.get("input_basis")
        fields.append(row)

    conservation: List[Dict[str, Any]] = []
    candidates = [
        result.get("validation_conservation"),
        result.get("kie_validation_conservation"),
    ]
    metadata = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
    candidates.append(metadata.get("validation_conservation"))
    for candidate in candidates:
        if isinstance(candidate, list) and candidate:
            conservation = [dict(row) for row in candidate if isinstance(row, dict)]
            break

    meta_out = dict(kie_meta) if kie_meta else {}
    if doc_type and not meta_out.get("resolved_document_type"):
        meta_out["resolved_document_type"] = doc_type
    if items_count and not meta_out.get("items_count"):
        meta_out["items_count"] = items_count
    if doc_type and "doc_type" not in meta_out:
        meta_out["doc_type"] = doc_type

    return {
        "kie_fields": fields,
        "validation_conservation": conservation,
        "kie_meta": meta_out,
        # P-063 F3 top-level verification section: written by the
        # verification step into result["verification"] (enabled/threshold
        # single-sourced backend-side, R5-P2-5); absent -> flag off -> the
        # section stays out of report.json entirely (G1 zero surface).
        "verification": (
            dict(result.get("verification"))
            if isinstance(result.get("verification"), dict)
            else None
        ),
    }


def append_kie_sections(
    parts: List[str], report_data: Dict[str, Any], t: Dict[str, str]
) -> None:
    """Append the KIE fields / conservation / summary HTML blocks to ``parts``."""
    kie_fields = report_data.get("kie_fields") or []
    if kie_fields:
        field_rows = "".join(
            "<tr><td>{name}</td><td>{value}</td><td>{conf}</td><td>{presence}</td></tr>".format(
                name=_esc(f.get("name", "")),
                value=_esc(f.get("value", "")),
                conf=_esc("" if f.get("confidence") is None else f.get("confidence")),
                presence=_esc(f.get("presence", "")),
            )
            for f in kie_fields
        )
        parts.append(
            "<h2>{title}</h2><table><tr><th>{h0}</th><th>{h1}</th><th>{h2}</th><th>{h3}</th></tr>{rows}</table>".format(
                title=_esc(t["kie_fields_title"]),
                h0=_esc(t["col_field"]),
                h1=_esc(t["col_value"]),
                h2=_esc(t["col_confidence"]),
                h3=_esc(t["col_presence"]),
                rows=field_rows,
            )
        )

    conservation = report_data.get("validation_conservation") or []
    if conservation:
        cons_rows = "".join(
            "<tr><td>{eq}</td><td>{lhs}</td><td>{rhs}</td><td>{res}</td></tr>".format(
                eq=_esc(row.get("equation", "")),
                lhs=_esc(row.get("lhs", "")),
                rhs=_esc(row.get("rhs", "")),
                res=_esc(
                    (t["result_pass"] if row.get("passed") is True else t["result_fail"])
                    + (" — {}".format(row["note"]) if row.get("note") else "")
                ),
            )
            for row in conservation
        )
        parts.append(
            "<h2>{title}</h2><table><tr><th>{h0}</th><th>{h1}</th><th>{h2}</th><th>{h3}</th></tr>{rows}</table>".format(
                title=_esc(t["validation_conservation_title"]),
                h0=_esc(t["col_equation"]),
                h1=_esc(t["col_lhs"]),
                h2=_esc(t["col_rhs"]),
                h3=_esc(t["col_result"]),
                rows=cons_rows,
            )
        )

    kie_meta = report_data.get("kie_meta") or {}
    if kie_meta:
        meta_bits: List[str] = []
        doc_type = kie_meta.get("doc_type") or kie_meta.get("resolved_document_type")
        if doc_type:
            meta_bits.append("{}: {}".format(_esc(t["col_field"]), _esc(doc_type)))
        if kie_meta.get("items_count") is not None:
            meta_bits.append("{}: {}".format(_esc(t["kie_items_count"]), _esc(kie_meta["items_count"])))
        if kie_meta.get("stage"):
            meta_bits.append("{}: {}".format(_esc(t["col_stage"]), _esc(kie_meta["stage"])))
        if meta_bits:
            parts.append(
                "<h2>{}</h2><p class='muted'>{}</p>".format(
                    _esc(t["kie_meta_title"]), " · ".join(meta_bits)
                )
            )
