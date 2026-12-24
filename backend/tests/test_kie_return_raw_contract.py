"""KIE and return_raw contract tests for pipeline orchestrator.

These tests validate option-to-output closure without requiring Paddle models.
"""

from pathlib import Path
import importlib.util
import asyncio
from datetime import datetime

from app.services.kie.query_fields import KIE_SUPPORTED_DOC_TYPES


_ORCH_PATH = Path(__file__).resolve().parents[1] / "app" / "orchestration" / "document_pipeline_orchestrator.py"
_SPEC = importlib.util.spec_from_file_location("orchestrator_for_tests", _ORCH_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError(f"Unable to load orchestrator module from {_ORCH_PATH}")
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
kie_step = _MODULE.kie_step
phase1_envelope_step = _MODULE.phase1_envelope_step


class _FakeOrchestrator:
    def ensure_not_cancelled(self, ctx):
        return None

    async def update_progress(self, ctx, progress, message):
        ctx.setdefault("_progress_log", []).append((progress, message))


def test_kie_step_populates_placeholder_meta() -> None:
    ctx = {
        "options": {"enable_kie": True, "document_type": "invoice"},
        "result": {},
        "orchestrator": _FakeOrchestrator(),
    }

    asyncio.run(kie_step(ctx))

    assert ctx["result"]["kie_fields"] == {}
    assert ctx["result"]["kie_meta"]["attempted"] is True
    assert ctx["result"]["kie_meta"]["stage"] == "service_unavailable"
    assert ctx["result"]["kie_meta"]["error_code"] == "service_unavailable"


def test_kie_step_calls_service_and_sets_fields(monkeypatch) -> None:
    class _MockKieService:
        async def extract_fields(self, file_path: str, document_type: str, **kwargs):
            assert file_path == "dummy.png"
            assert document_type == "invoice"
            return {
                "fields": {"invoice_no": {"value": "INV-001"}},
                "confidence_avg": 0.5,
                "items_count": 0,
                "metadata": {"engine": "mock"},
            }

    async def call_maybe_async(func, *args, **kwargs):
        if asyncio.iscoroutinefunction(func):
            return await func(*args, **kwargs)
        return func(*args, **kwargs)

    orch = _FakeOrchestrator()
    orch.services = {"kie_service": _MockKieService()}
    orch.call_maybe_async = call_maybe_async

    # P9 fail-closed (pack-p2b-v1 §0.5 Q3): an invoice whose amount operands
    # are ALL missing emits a failing conservation entry (A3 empty-run guard),
    # so this one-field fixture is now flagged into the HITL queue. Capture
    # the enqueue (scoped stub, P-023) instead of letting it hit the real
    # queue, and pin the flagged behavior here.
    from app.services.hitl_queue import hitl_queue

    captured: list = []

    async def _capture_enqueue(*args, **kwargs):
        captured.append(args)

    monkeypatch.setattr(hitl_queue, "enqueue", _capture_enqueue)

    ctx = {
        "options": {"enable_kie": True, "document_type": "invoice"},
        "result": {},
        "orchestrator": orch,
        "file_path": "dummy.png",
        "task": {"file_name": "dummy.png"},
    }

    asyncio.run(kie_step(ctx))

    assert ctx["result"]["kie_meta"]["succeeded"] is True
    assert ctx["result"]["kie_meta"]["stage"] == "completed"
    assert ctx["result"]["kie_fields"]["invoice_no"]["value"] == "INV-001"
    # fail-closed conservation: all-amount-operands-missing -> HITL flag
    conservation = ctx["result"]["kie_validation_conservation"]
    assert any(not item.get("passed") for item in conservation)
    all_missing = [i for i in conservation if i.get("note") == "all operands missing"]
    assert all_missing, "expected an 'all operands missing' fail entry"
    assert len(captured) == 1
    assert captured[0][2] == "kie_conservation_failed"


def test_kie_step_auto_doc_type_returns_legible_error_code() -> None:
    """auto + enable_kie must skip with a distinct, legible error_code so the
    UI can tell the user to pick a document_type instead of a generic
    'unsupported_document_type'. Path-clarity contract (v1.4)."""
    ctx = {
        "options": {"enable_kie": True, "document_type": "auto"},
        "result": {},
        "orchestrator": _FakeOrchestrator(),
    }

    asyncio.run(kie_step(ctx))

    meta = ctx["result"]["kie_meta"]
    assert meta["attempted"] is True
    assert meta["succeeded"] is False
    assert meta["error_code"] == "auto_document_type_requires_explicit_choice"
    assert meta["stage"] == "skipped_auto_doc_type"
    assert "select a specific" in meta["error_message"]
    # P-031 X2 linkage assertion: the type list inside the auto message must
    # stay derived from the frozenset so future additions cannot drift.
    listed = meta["error_message"].rsplit("(", 1)[1].split(")")[0]
    assert listed == "/".join(sorted(KIE_SUPPORTED_DOC_TYPES))


def test_kie_step_unsupported_doc_type_keeps_generic_error_code() -> None:
    """A genuinely unsupported document_type (not 'auto') keeps the generic
    unsupported_document_type error_code — distinct from the auto case."""
    ctx = {
        "options": {"enable_kie": True, "document_type": "custom"},
        "result": {},
        "orchestrator": _FakeOrchestrator(),
    }

    asyncio.run(kie_step(ctx))

    meta = ctx["result"]["kie_meta"]
    assert meta["attempted"] is True
    assert meta["succeeded"] is False
    assert meta["error_code"] == "unsupported_document_type"
    assert meta["stage"] == "skipped_doc_type"


def test_kie_step_explicit_pico_routes_as_explicit() -> None:
    """P-031 X4 explicit override: the classifier suggestion is non-binding
    (document_profile A7) — an explicit document_type=pico must reach the KIE
    service verbatim. ``kie_step`` never consults the classifier, so no suggest
    call is needed here; that keeps this Phase A test free of pdfplumber (P-023),
    and the classifier-suggestion side is covered by
    test_document_type_classifier.py."""
    captured = {}

    class _MockKieService:
        async def extract_fields(self, file_path: str, document_type: str, **kwargs):
            captured["document_type"] = document_type
            return {
                "fields": {"statement": {"value": "x"}},
                "confidence_avg": 0.5,
                "items_count": 1,
                "metadata": {"engine": "mock"},
            }

    async def call_maybe_async(func, *args, **kwargs):
        if asyncio.iscoroutinefunction(func):
            return await func(*args, **kwargs)
        return func(*args, **kwargs)

    orch = _FakeOrchestrator()
    orch.services = {"kie_service": _MockKieService()}
    orch.call_maybe_async = call_maybe_async

    ctx = {
        "options": {"enable_kie": True, "document_type": "pico"},
        "result": {},
        "orchestrator": orch,
        "file_path": "dummy.pdf",
    }

    asyncio.run(kie_step(ctx))

    assert captured["document_type"] == "pico"
    assert ctx["result"]["kie_meta"]["succeeded"] is True
    assert ctx["result"]["kie_meta"]["stage"] == "completed"


def test_phase1_envelope_respects_return_raw_false() -> None:
    ctx = {
        "task_id": "job_test",
        "task": {"preprocessed_image_path": None},
        "file_path": "dummy.png",
        "options": {"return_raw": False},
        "result": {
            "layout": {
                "elements": [],
                "input_size": {"width": 100, "height": 100},
                "output_size": {"width": 100, "height": 100},
                "use_doc_orientation_classify": False,
                "angle_deg": 0.0,
            },
            "kie_fields": {"invoice_no": {"value": "INV-001"}},
            "kie_meta": {
                "attempted": True,
                "stage": "completed",
                "error_code": "",
            },
        },
        "orchestrator": _FakeOrchestrator(),
        "start_time": datetime.now(),
    }

    asyncio.run(phase1_envelope_step(ctx))

    envelope = ctx["task"]["envelope"]
    assert envelope["raw"] == {}
    assert envelope["view"]["fields"]["invoice_no"]["value"] == "INV-001"
    assert envelope["quality"]["kie_attempted"] is True
    assert envelope["quality"]["kie_error_code"] == ""
    assert envelope["quality"]["kie_fields_count"] == 1
