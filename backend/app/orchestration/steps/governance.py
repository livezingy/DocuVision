"""Pipeline governance steps — split from document_pipeline_orchestrator.py (runs/split batch 3).

Step bodies moved verbatim (tier A); only this import header is new (tier B).
The orchestrator class import is TYPE_CHECKING-only (annotations stay strings).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict
from loguru import logger
from app.services.document_info_utils import resolve_document_page_count
if TYPE_CHECKING:
    from app.orchestration.document_pipeline_orchestrator import DocumentPipelineOrchestrator
PipelineContext = Dict[str, Any]


async def evidence_step(ctx: PipelineContext) -> None:
    """P-029 L5: optional evidence gate (default off via EVIDENCE_ENABLED).

    Runs after the envelope so quote grounding can use the fused layer's
    per-page text; verifies PICO findings fail-closed and routes near_match
    / slot findings to HITL (the gate returns the candidates as data; the
    enqueue lives here at the composition point — batch 11 inversion,
    isomorphic with the kie_step enqueue).
    """
    from app.core.config import settings

    if not getattr(settings, "EVIDENCE_ENABLED", False):
        return
    orchestrator: DocumentPipelineOrchestrator = ctx["orchestrator"]
    orchestrator.ensure_not_cancelled(ctx)
    await orchestrator.update_progress(ctx, 90, "Evidence verification (gate A/B/C)...")
    from app.services.evidence.gate import run_evidence_gate

    block = await run_evidence_gate(ctx)
    # Batch 11 inversion: enqueue at the composition point — the frozen
    # evidence->hitl edge dissolves (services/evidence no longer imports
    # hitl); review ids are backfilled so the stored evidence block keeps
    # its exact API shape (hitl_payloads is popped, never persisted).
    hitl_payloads = block.pop("hitl_payloads", [])
    if hitl_payloads:
        from app.services.hitl_queue import hitl_queue

        paper_id = str(ctx.get("task", {}).get("file_name") or "unknown")
        for reason, payload in hitl_payloads:
            item = await hitl_queue.enqueue(ctx["task_id"], paper_id, reason, payload)
            block["hitl_review_ids"].append(item.review_id)
    ctx["result"]["evidence"] = block


async def verification_step(ctx: PipelineContext) -> None:
    """P-063: field-level verification (KIE_VERIFICATION_ENABLED, default off).

    A13 sequencing: runs after the envelope/evidence stage (so
    ``view["fields_v2"]`` carries backfilled bboxes + ``bbox_page``) and
    before the exit PII mask. Injects the four contract params into the pure
    judge (services/kie/verification.assign_verdict) and writes the verdicts
    back into ``view["fields_v2"]`` plus the document-level ``input_basis``.
    The top-level report payload lands in ``result["verification"]`` (the
    report reads the result dict by key — zero cross-domain import, single
    threshold source). Flag off -> early return, zero new keys anywhere (G1).
    """
    from app.core.config import settings

    if not getattr(settings, "KIE_VERIFICATION_ENABLED", False):
        return
    orchestrator: DocumentPipelineOrchestrator = ctx["orchestrator"]
    orchestrator.ensure_not_cancelled(ctx)
    await orchestrator.update_progress(ctx, 92, "Field verification (quote/join)...")

    from app.services.kie.text_first import text_first_enabled
    from app.services.kie.verification import (
        assign_verdict,
        resolve_input_basis,
        verification_summary,
    )

    result = ctx["result"]
    task = ctx.get("task") if isinstance(ctx.get("task"), dict) else {}
    envelope = task.get("envelope") if isinstance(task.get("envelope"), dict) else {}
    view = envelope.get("view") if isinstance(envelope.get("view"), dict) else {}
    fields_v2 = view.get("fields_v2") if isinstance(view.get("fields_v2"), dict) else None
    if fields_v2 is None:
        logger.debug("verification_step skipped: view.fields_v2 absent")
        return

    kie_meta = result.get("kie_meta") if isinstance(result.get("kie_meta"), dict) else {}
    document_type = str(kie_meta.get("resolved_document_type") or "")
    # Quote grounding is text-first-whitelist-scoped (V12-P1-2): passing an
    # empty page_texts map for non-whitelisted doc types makes the quote
    # source unavailable there, keeping sources in {paddlex_rec, none}
    # (R5-P2-6). Same-source predicate as the extraction channel (P-032 D2):
    # reuse the kie wrapper (single EVIDENCE_TEXT_FIRST settings read).
    file_path = str(ctx.get("file_path") or "")
    quote_texts_gate = text_first_enabled(
        document_type, file_path.lower().endswith(".pdf")
    )

    page_sources = result.get("kie_text_first_sources")
    page_texts = result.get("kie_text_first_pages") if quote_texts_gate else {}
    rec_by_page = result.get("ocr_rec_by_page")
    selected_pages = kie_meta.get("kie_pages_processed")

    fields_v2 = assign_verdict(
        fields_v2,
        page_sources,
        page_texts,
        rec_by_page,
        validation=result.get("kie_validation"),
        conservation=result.get("kie_validation_conservation"),
    )
    input_basis = resolve_input_basis(page_sources, selected_pages)
    fields_v2["input_basis"] = input_basis
    view["fields_v2"] = fields_v2

    # Top-level report payload (F3): enabled/threshold single-sourced from
    # the verification module; report.json + image manifest only.
    result["verification"] = verification_summary(fields_v2, input_basis)
    logger.info(
        "Field verification completed | task_id={} | input_basis={} | doc_type={}",
        str(ctx.get("task_id", "") or ""),
        input_basis,
        document_type or "n/a",
    )


async def pii_mask_step(ctx: PipelineContext) -> None:
    """P-030a: optional exit PII mask (enable_pii_mask, default off).

    Runs after the evidence gate (its verdict is already written) and before
    finalize so nothing unmasked reaches persist_task_safe. Field-level scope:
    rewrites tax-id variants in the result tree in place; the evidence and
    document_info subtrees are never touched. kie_fields is shared by
    reference with the envelope view, so masking propagates to view.fields.
    """
    options = ctx["options"]
    if not options.get("enable_pii_mask", False):
        return
    orchestrator: DocumentPipelineOrchestrator = ctx["orchestrator"]
    orchestrator.ensure_not_cancelled(ctx)
    from app.services.pii_mask import mask_result_exit

    count = mask_result_exit(ctx["result"])
    # X3: log the count only — never the matched values.
    logger.info(
        "PII mask applied | task_id={} | masked_values={}",
        str(ctx.get("task_id", "") or ""),
        count,
    )
    await orchestrator.update_progress(ctx, 95, f"PII mask applied | values={count}")


async def finalize_step(ctx: PipelineContext) -> None:
    orchestrator: DocumentPipelineOrchestrator = ctx["orchestrator"]
    orchestrator.ensure_not_cancelled(ctx)

    task = ctx["task"]
    task["progress"] = 100
    # Keep "completed" for frontend compatibility; Phase 1 job routes accept both "succeeded" and "completed"
    task["status"] = "completed"
    task["message"] = "Processing completed"
    task["completed_at"] = datetime.now()

    result = ctx["result"]
    doc_info = result.setdefault("document_info", {})
    if isinstance(doc_info, dict):
        doc_info["pages"] = resolve_document_page_count(ctx["file_path"], result)
    # Merge Phase1 envelope view/quality into result for GET /tasks/.../result
    # （含 view.fields 与 formulas/seals；前端 updateExtractView / Formulas 等统一读 result.view）
    envelope = task.get("envelope")
    if isinstance(envelope, dict):
        view = envelope.get("view")
        if isinstance(view, dict) and view:
            result["view"] = view
        quality = envelope.get("quality")
        if isinstance(quality, dict) and quality:
            result["quality"] = quality
        # v1.8.1 §6/D9: expose preprocessing metadata (coordinate_space /
        # angle_deg / use_doc_unwarping) so downstream consumers of the task
        # result (proof pack renderer) can tell which space bboxes live in.
        preprocessing = envelope.get("preprocessing")
        if isinstance(preprocessing, dict) and preprocessing:
            result["preprocessing"] = preprocessing
    task["result"] = result

    from app.services.persistence.analyze_job_store import persist_task_safe

    await persist_task_safe(task)

    await orchestrator.send_event(ctx["task_id"], "completed", "Processing completed", 100)

    try:
        from app.services.webhook_service import webhook_registry

        await webhook_registry.dispatch_event_async(
            "task.completed",
            {
                "task_id": ctx["task_id"],
                "file_name": task.get("file_name"),
                "status": task.get("status"),
                "validation_passed": (result.get("kie_validation") or {}).get("validation_passed"),
            },
        )
    except Exception as hook_exc:
        logger.debug(f"Webhook dispatch skipped: {hook_exc}")
