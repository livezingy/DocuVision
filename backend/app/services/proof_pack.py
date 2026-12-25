"""Proof Pack packager (v1.8.1 E4).

Orchestrates the pure post-processing command: task result JSON + original
PDF (+ optional existing pack.zip) -> ``proof_pack.zip`` with
``annotated.pdf`` / ``report.html`` / ``report.json`` (+ ``tables/`` and
``figures/`` copied verbatim from the pack when provided).

Error contract (v1.8.1 §5): never silently produce an empty package —
contract violations raise :class:`ProofPackError` (CLI exit code 2), renderer
failures raise :class:`ProofRenderError` (exit code 3). The original PDF is
only ever opened read-only.

Importable without the GPU stack (renderer/report are fitz+stdlib), so the
CLI logic is testable in-process; ``scripts/trial/proof_pack.py`` is a thin
argparse shell over :func:`build_proof_pack`.
"""

from __future__ import annotations

import json
import os
import re
import zipfile
from datetime import datetime
from typing import Any, Dict, Optional

from app.services.proof_render import render_annotated_pdf
from app.services.proof_report import build_report_data, render_report_html, write_report_json

# Entries copied verbatim from an existing pack.zip (v1.8.1 §5: tables/ +
# figures/ only; the pack's own manifest/result stay out of the proof pack).
_PACK_COPY_PREFIXES = ("tables/", "figures/")


class ProofPackError(Exception):
    """Contract/validation failure → CLI exit code 2."""

    exit_code = 2


class ProofRenderError(ProofPackError):
    """Renderer failure → CLI exit code 3."""

    exit_code = 3


def _load_result(result_path: str) -> Dict[str, Any]:
    if not os.path.isfile(result_path):
        raise ProofPackError(f"result JSON not found: {result_path}")
    try:
        with open(result_path, "r", encoding="utf-8") as f:
            result = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise ProofPackError(f"result JSON unreadable: {exc}") from exc
    if not isinstance(result, dict):
        raise ProofPackError("result JSON must be an object")
    return result


def _validate_contract(result: Dict[str, Any]) -> None:
    quality = result.get("quality")
    if not isinstance(quality, dict) or not isinstance(quality.get("table_backfill"), dict):
        raise ProofPackError(
            "result JSON is missing quality.table_backfill — run analysis with "
            "table_text_backfill=auto (default) and export /api/v1/tasks/{task_id}/result"
        )
    if not isinstance(result.get("tables"), list):
        raise ProofPackError("result JSON is missing the 'tables' list")


def _copy_pack_entries(zip_path: str, pack_zip: str) -> None:
    with zipfile.ZipFile(pack_zip, "r") as src:
        for name in src.namelist():
            if name.endswith("/") or not name.startswith(_PACK_COPY_PREFIXES):
                continue
            zip_path.writestr(name, src.read(name))


_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}


def _is_image_path(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in _IMAGE_EXTS


def _validate_image_contract(result: Dict[str, Any]) -> None:
    """Image-input contract (P-KIE-P4 W2): never ship an empty proof pack.

    Enhanced image tasks are not guaranteed to carry ``quality.table_backfill``
    / ``tables``; the contract requires at least one real evidence source:
    detected tables, fields_v2 KIE fields, or conservation rows.
    """
    tables = result.get("tables")
    if isinstance(tables, list) and tables:
        return
    view = result.get("view") if isinstance(result.get("view"), dict) else {}
    fields_v2 = view.get("fields_v2") if isinstance(view.get("fields_v2"), dict) else {}
    fields = fields_v2.get("fields") if isinstance(fields_v2.get("fields"), dict) else {}
    if fields:
        return
    for key in ("validation_conservation", "kie_validation_conservation"):
        rows = result.get(key)
        if isinstance(rows, list) and any(isinstance(row, dict) for row in rows):
            return
    raise ProofPackError(
        "image result carries no proof evidence (tables / view.fields_v2.fields / "
        "validation_conservation) — refusing to build an empty proof pack"
    )


def _render_image_annotated_pdf(
    image_path: str, out_path: str, stamp: bool = True
) -> Dict[str, Any]:
    """Degraded annotated.pdf for image input: the original image as one page.

    P-KIE-P4 W2 candidate ruling (1): v1 copies the original image verbatim
    (no provenance boxes — box annotation for images is a follow-up). The
    summary mirrors ``AnnotationSummary.to_dict()`` plus a ``degraded_image``
    marker consumed by the report banner.
    """
    width = height = 0
    try:
        from PIL import Image as PILImage
        from reportlab.pdfgen.canvas import Canvas

        with PILImage.open(image_path) as img:
            width, height = img.size
        if width <= 0 or height <= 0:
            raise ValueError("image has no pixels")
        canvas = Canvas(out_path, pagesize=(float(width), float(height)))
        canvas.drawImage(image_path, 0, 0, width=float(width), height=float(height))
        if stamp:
            canvas.setFont("Helvetica", 6.5)
            canvas.setFillColorRGB(0.45, 0.45, 0.45)
            canvas.drawString(36, 9, "Proof: original image (no annotation layer for image input)")
        canvas.save()
    except Exception as exc:  # noqa: BLE001 — renderer failure is exit code 3
        raise ProofRenderError(f"image proof PDF rendering failed: {exc}") from exc
    return {
        "pages_total": 1,
        "pages_annotated": 0,
        "pages_skipped": {},
        "document_skipped_reason": None,
        "cells_confirmed": 0,
        "cells_backfilled": 0,
        "cells_mismatch": 0,
        "cells_fallback_table_level": 0,
        "tables_without_bbox": 0,
        "figures_outlined": 0,
        "cells_anchored": 0,
        "degraded_image": True,
        "image_size": {"width": int(width), "height": int(height)},
    }


def build_proof_pack(
    result_path: str,
    pdf_path: str,
    out_dir: str,
    pack_zip: Optional[str] = None,
    lang: str = "en",
    title: str = "",
    client: str = "",
    stamp: bool = True,
    app_version: str = "",
) -> Dict[str, Any]:
    """Build proof_pack.zip; returns paths + the annotation/report summaries.

    ``pdf_path`` may be the original PDF (annotated.pdf = provenance overlay)
    or an image (png/jpg/tif): the image branch copies the original image
    verbatim into the pack and degrades annotated.pdf to a single-page PDF of
    that image + a manifest.json (P-KIE-P4 W2 ruling (1); bbox annotation for
    images is a follow-up).
    """
    result = _load_result(result_path)
    is_image = _is_image_path(pdf_path)
    if is_image:
        _validate_image_contract(result)
    else:
        _validate_contract(result)

    if not os.path.isfile(pdf_path):
        kind = "image" if is_image else "PDF"
        raise ProofPackError(f"original {kind} not found: {pdf_path}")

    os.makedirs(out_dir, exist_ok=True)
    annotated_path = os.path.join(out_dir, "annotated.pdf")
    html_path = os.path.join(out_dir, "report.html")
    json_path = os.path.join(out_dir, "report.json")

    if is_image:
        summary_dict = _render_image_annotated_pdf(pdf_path, annotated_path, stamp=stamp)
    else:
        try:
            summary = render_annotated_pdf(pdf_path, result, annotated_path, footer_stamp=stamp)
        except ProofPackError:
            raise
        except Exception as exc:  # noqa: BLE001 — any renderer failure is exit code 3
            raise ProofRenderError(f"annotated PDF rendering failed: {exc}") from exc
        summary_dict = summary.to_dict()

    task_id = os.path.splitext(os.path.basename(result_path))[0]
    if task_id.endswith("_result"):
        task_id = task_id[: -len("_result")]
    meta = {
        "filename": os.path.basename(pdf_path),
        "task_id": task_id,
        "app_version": app_version,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "title": title,
        "client": client,
    }
    report_data = build_report_data(result, summary_dict, meta)
    render_report_html(report_data, lang=lang, out_path=html_path)
    write_report_json(report_data, json_path)

    zip_file = os.path.join(out_dir, "proof_pack.zip")
    with zipfile.ZipFile(zip_file, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(annotated_path, "annotated.pdf")
        zf.write(html_path, "report.html")
        zf.write(json_path, "report.json")
        if is_image:
            extension = os.path.splitext(pdf_path)[1].lower()
            original_entry = "original" + extension
            zf.write(pdf_path, original_entry)
        if pack_zip:
            if not os.path.isfile(pack_zip):
                raise ProofPackError(f"pack zip not found: {pack_zip}")
            _copy_pack_entries(zf, pack_zip)
        if is_image:
            manifest = {
                "generator": "docuvision-proof-pack",
                "app_version": app_version,
                "generated_at": meta["generated_at"],
                "task_id": task_id,
                "doc_type": (report_data.get("kie_meta") or {}).get("doc_type", ""),
                "input_kind": "image",
                "input_filename": os.path.basename(pdf_path),
                "degraded": ["annotated.pdf"],
                "entries": [
                    "annotated.pdf",
                    "report.html",
                    "report.json",
                    original_entry,
                    "manifest.json",
                ],
            }
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    return {
        "zip_path": zip_file,
        "annotated_pdf": annotated_path,
        "report_html": html_path,
        "report_json": json_path,
        "summary": summary_dict,
        "report_data": report_data,
        "input_kind": "image" if is_image else "pdf",
        "manifest_json": os.path.join(out_dir, "manifest.json") if is_image else None,
    }


def _proof_doc_type(result: Dict[str, Any], task: Dict[str, Any]) -> str:
    """Filename-safe document type for the proof pack download name."""
    doc_type = ""
    view = result.get("view") if isinstance(result, dict) else None
    if isinstance(view, dict):
        fields_v2 = view.get("fields_v2")
        if isinstance(fields_v2, dict):
            doc_type = str(fields_v2.get("doc_type") or "")
    if not doc_type:
        kie_meta = result.get("kie_meta") if isinstance(result, dict) else None
        if isinstance(kie_meta, dict):
            doc_type = str(kie_meta.get("resolved_document_type") or "")
    if not doc_type:
        options = task.get("options") if isinstance(task, dict) else None
        if isinstance(options, dict):
            doc_type = str(options.get("document_type") or "")
    doc_type = re.sub(r"[^a-z0-9_-]+", "-", doc_type.strip().lower()).strip("-")
    return doc_type or "document"


def build_task_proof_pack(
    *,
    task_id: str,
    result: Dict[str, Any],
    task: Dict[str, Any],
    result_path: str,
    out_dir: str,
    app_version: str,
) -> tuple[str, str]:
    """Build one task's proof pack and return (download_filename, zip_path).

    Thin service wrapper over :func:`build_proof_pack` used by the HTTP router;
    contract/render errors propagate unchanged (never silently empty).
    """
    outcome = build_proof_pack(
        result_path=result_path,
        pdf_path=str(task.get("file_path") or ""),
        out_dir=out_dir,
        app_version=app_version,
        title=str(task.get("file_name") or ""),
    )
    filename = f"{_proof_doc_type(result, task)}_{task_id}_proofpack.zip"
    return filename, outcome["zip_path"]
