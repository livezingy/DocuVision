"""Pipeline perception steps — split from document_pipeline_orchestrator.py (runs/split batch 3).

Step bodies moved verbatim (tier A); only this import header is new (tier B).
The orchestrator class import is TYPE_CHECKING-only (annotations stay strings).
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Dict, List
from loguru import logger
from app.core.config import settings
if TYPE_CHECKING:
    from app.orchestration.document_pipeline_orchestrator import DocumentPipelineOrchestrator
PipelineContext = Dict[str, Any]


def _collect_layout_blocks(
    layout_result: Dict[str, Any],
    *,
    accepted_types: set,
) -> List[Dict[str, Any]]:
    """Collect normalized [x1,y1,x2,y2] boxes from layout elements for given types."""
    out: List[Dict[str, Any]] = []
    if not isinstance(layout_result, dict):
        return out

    elements = layout_result.get("elements", [])
    if not isinstance(elements, list):
        return out

    for el in elements:
        if not isinstance(el, dict):
            continue
        t = str(el.get("type", "")).strip().lower()
        if t not in accepted_types:
            continue

        bbox = el.get("bbox", {})
        if not isinstance(bbox, dict):
            continue
        try:
            x1 = float(bbox.get("x", 0.0))
            y1 = float(bbox.get("y", 0.0))
            w = float(bbox.get("width", 0.0))
            h = float(bbox.get("height", 0.0))
            if w <= 0 or h <= 0:
                continue
            out.append(
                {
                    "x1": x1,
                    "y1": y1,
                    "x2": x1 + w,
                    "y2": y1 + h,
                    "source_id": el.get("id", ""),
                    "source_type": t,
                    # P-040 ①: page provenance for page-aware ROI rendering; the
                    # engine reading_order rides along for the envelope in-place swap.
                    "page": int(el.get("page", 1) or 1),
                    "reading_order": el.get("reading_order"),
                }
            )
        except Exception:
            continue
    return out


async def layout_step(ctx: PipelineContext) -> None:
    options = ctx["options"]
    if not options.get("enable_layout", True):
        return

    orchestrator: DocumentPipelineOrchestrator = ctx["orchestrator"]
    task_id = ctx["task_id"]

    orchestrator.ensure_not_cancelled(ctx)

    engine_name = options.get("layout_engine") or "ppstructure"
    await orchestrator.update_progress(ctx, 25, f"Trying layout analysis with {engine_name.title()}...")

    layout_result = await orchestrator.call_maybe_async(
        orchestrator.services["layout_service"].analyze,
        ctx["file_path"],
        engine=options.get("layout_engine"),
        fallback=True,
    )

    # P-063 S0.1/R5-P1-1: pop the engine's raster-page transfer key FIRST so
    # result["layout"] is byte-identical to baseline in every mode (G1/G3:
    # the key is a layout_step-local transient, consumed then dropped).
    rasterized = layout_result.pop("rasterized_pages", None) or []
    verification_enabled = bool(getattr(settings, "KIE_VERIFICATION_ENABLED", False))

    try:
        orchestrator.ensure_not_cancelled(ctx)

        elements = layout_result.get("elements", [])

        if ctx.get("debug_overlay_enabled") and orchestrator.save_debug_overlay:
            artifact = orchestrator.save_debug_overlay(
                file_path=ctx["file_path"],
                task_id=task_id,
                stage="layout_raw",
                elements=elements,
                page_num=1,
            )
            if artifact:
                ctx["result"]["document_info"].setdefault("debug_artifacts", []).append(artifact)

        ctx["result"]["layout"] = layout_result
        ctx["result"]["layout_engine_used"] = layout_result.get("engine_used")

        # When PaddleOCR applied unwarping, bboxes live in output_img space.
        # Update page_image_meta dimensions and store the preprocessed image path
        # so the /page-image endpoint serves the correct image.
        prep_path = layout_result.get("preprocessed_image_path")
        if prep_path:
            ctx["result"]["document_info"]["page_image_meta"]["width_px"] = int(
                layout_result.get("preprocessed_image_width") or 0
            )
            ctx["result"]["document_info"]["page_image_meta"]["height_px"] = int(
                layout_result.get("preprocessed_image_height") or 0
            )
            ctx["task"]["preprocessed_image_path"] = prep_path
            logger.info(f"Task {task_id}: preprocessed image stored for bbox alignment: {prep_path}")

        if verification_enabled:
            await _collect_rec_by_page(
                ctx,
                orchestrator,
                rasterized=rasterized,
                prep_path=prep_path,
            )

        await orchestrator.update_progress(ctx, 45, "Layout analysis completed")
    finally:
        # P-063 S0.1 page-image lifecycle: the engine keeps raster pages only
        # on success; layout_step deletes them here on EVERY path (flag on or
        # off, success, cancellation, OCR failure). Only engine-generated
        # paths in the transfer list are removed — never preprocessed_image_path
        # (/page-image endpoint) nor ctx["file_path"] (the input itself).
        for item in rasterized:
            path = item.get("path") if isinstance(item, dict) else None
            if not path:
                continue
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass


async def _collect_rec_by_page(
    ctx: PipelineContext,
    orchestrator: "DocumentPipelineOrchestrator",
    *,
    rasterized: list,
    prep_path: Any,
) -> None:
    """P-063 S0.1 OCR collection into ``result["ocr_rec_by_page"]``.

    PDF path: one rec call per engine-rasterized page (frame
    ``layout_raster``). Single-image path (P2-2, 候 D 追认): page image is
    ``preprocessed_image_path or ctx["file_path"]``; frame = ``preprocessed_page``
    when a preprocessed image exists, else the fallback label
    ``source_image`` (provenance only — the join never reads frame).
    Per-page failures are logged and skipped (the join lowers those pages to
    ``none``); the step never fails the task.
    """
    ocr_service = orchestrator.services.get("ocr_service") if isinstance(
        getattr(orchestrator, "services", {}), dict
    ) else None
    if ocr_service is None:
        logger.warning("Task %s: ocr_rec_by_page collection skipped (ocr_service missing)", ctx.get("task_id", ""))
        return
    is_pdf = str(ctx.get("file_path") or "").lower().endswith(".pdf")
    if is_pdf:
        for item in rasterized:
            if not isinstance(item, dict):
                continue
            try:
                page = int(item.get("page", 0) or 0)
                rec = await orchestrator.call_maybe_async(
                    ocr_service.recognize_rec_by_page,
                    item.get("path"),
                    frame="layout_raster",
                )
                ctx["result"].setdefault("ocr_rec_by_page", {})[page] = rec
            except Exception as exc:  # noqa: BLE001 — per-page skip, join lowers to none
                logger.warning(
                    "Task %s: ocr_rec_by_page collection failed for page %s (skipped): %s",
                    ctx.get("task_id", ""),
                    item.get("page"),
                    exc,
                )
        return

    # Single-image path (P2-2): page key is always 1.
    source_image = prep_path or ctx.get("file_path")
    frame = "preprocessed_page" if prep_path else "source_image"
    try:
        rec = await orchestrator.call_maybe_async(
            ocr_service.recognize_rec_by_page,
            source_image,
            frame=frame,
        )
        ctx["result"].setdefault("ocr_rec_by_page", {})[1] = rec
    except Exception as exc:  # noqa: BLE001 — join lowers to none, task continues
        logger.warning(
            "Task %s: ocr_rec_by_page collection failed for page 1 (skipped): %s",
            ctx.get("task_id", ""),
            exc,
        )


async def figure_step(ctx: PipelineContext) -> None:
    """Crop figure regions and run split-figure integrity checks (GLM trial P0-2).

    Runs right after layout_step so element bboxes (and the preprocessed
    coordinate space) are fresh. Best-effort: failures are recorded in
    ctx["result"]["figures"]["errors"] and never fail the task.
    """
    orchestrator: DocumentPipelineOrchestrator = ctx["orchestrator"]
    task_id = ctx["task_id"]

    options = ctx.get("options", {}) if isinstance(ctx.get("options"), dict) else {}
    if not options.get("enable_figure_export", True):
        return

    layout_result = ctx["result"].get("layout")
    if not isinstance(layout_result, dict) or not layout_result.get("elements"):
        return

    orchestrator.ensure_not_cancelled(ctx)
    await orchestrator.update_progress(ctx, 47, "Cropping figure regions...")

    try:
        from app.services.figure_service import FigureService

        figure_service = FigureService()
        output_dir = os.path.join(settings.OUTPUT_DIR, task_id, "figures")
        figures_result = figure_service.crop_figures(
            file_path=ctx["file_path"],
            layout_result=layout_result,
            output_dir=output_dir,
            task_id=task_id,
        )
        # Drop absolute paths from the API-facing dict (keep crops on disk).
        public = {
            "figure_count": figures_result.get("figure_count", 0),
            "cropped_count": figures_result.get("cropped_count", 0),
            "merged_count": figures_result.get("merged_count", 0),
            "warnings": figures_result.get("warnings", []),
            "errors": figures_result.get("errors", []),
            "items": [
                {
                    "id": item.get("id"),
                    "page": item.get("page"),
                    "type": item.get("type"),
                    "confidence": item.get("confidence"),
                    "bbox": item.get("bbox"),
                    "width_px": item.get("width_px"),
                    "height_px": item.get("height_px"),
                    "caption": item.get("caption") or "",
                    "caption_id": item.get("caption_id") or "",
                    "crop_url": item.get("crop_url"),
                    # Merged-crop fields (absent for normal figure crops).
                    "is_merged": item.get("is_merged", False),
                    "merged_from": item.get("merged_from") or [],
                    "split_kind": item.get("split_kind") or "",
                }
                for item in figures_result.get("figures", [])
            ],
        }
        ctx["result"]["figures"] = public
        if public["figure_count"] or public["warnings"]:
            logger.info(
                f"Task {task_id}: figures detected={public['figure_count']} "
                f"cropped={public['cropped_count']} split_warnings={len(public['warnings'])}"
            )
    except Exception as exc:  # noqa: BLE001 — figure export must not break analysis
        logger.warning(f"Task {task_id}: figure_step failed (non-fatal): {exc}")
        ctx["result"]["figures"] = {"errors": [{"id": None, "reason": str(exc)}]}
