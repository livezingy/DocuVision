"""P-KIE-P1 B5: dual-output wiring assertions (v1 unchanged + v2 additive).

Pack v2 B5: ctx dual production (kie_step), envelope dual nodes
(view.fields untouched + view.fields_v2 new), schema_version:2,
confidence_avg fill-rate caliber unchanged (new kie_confidence_mean key),
conservation list at envelope top level, bbox backfill at the envelope
stage (view elements consumed only there -- P1-2 sequencing).

The 15-file zero-touch consumer assertion lives in the §5 construction
self-check (git diff based), not in pytest.
"""

import asyncio
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from app.services.kie.field_merge import normalize_v2
from app.services.kie_qwen_service import QwenDocumentKIEService
from app.orchestration.steps.kie import kie_step
from app.orchestration.steps.envelope import phase1_envelope_step

_V1_FIELDS = {
    "invoice_number": "INV-100",
    "total": "$110.00",
    "payment_terms": "",
}
_RAW_V2_INPUT = {
    "invoice_number": {"value": "INV-100", "confidence": 0.9},
    "total": "$110.00",
    "payment_terms": "",
}


class _FakeOrchestrator:
    def __init__(self, kie_service=None):
        self.services = {"kie_service": kie_service} if kie_service else {}

    def ensure_not_cancelled(self, ctx):
        return None

    async def update_progress(self, ctx, pct, msg):
        return None

    async def call_maybe_async(self, fn, *args, **kwargs):
        result = fn(*args, **kwargs)
        if asyncio.iscoroutine(result):
            return await result
        return result


class _FakeKieService:
    async def extract_fields(self, file_path, document_type, **kwargs):
        return {
            "fields": dict(_V1_FIELDS),
            "fields_v2": normalize_v2(_RAW_V2_INPUT, document_type),
            "confidence_avg": 0.6667,
            "items_count": 0,
            "metadata": {
                "engine": "qwen2.5-vl",
                "infer_ms": 5,
                "kie_model_load_ms": 0,
                "items_source": "n/a",
            },
        }


def _kie_ctx() -> dict:
    return {
        "task_id": "t-wiring",
        "file_path": "sample.png",
        "task": {"file_name": "sample.png"},
        "options": {
            "enable_kie": True,
            "document_type": "invoice",
            "enable_hitl": False,
        },
        "result": {},
        "orchestrator": _FakeOrchestrator(_FakeKieService()),
    }


def test_kie_step_dual_output_v1_unchanged_v2_present() -> None:
    ctx = _kie_ctx()
    asyncio.run(kie_step(ctx))
    result = ctx["result"]
    # v1 node: exact same plain-value semantics as before this pack
    assert result["kie_fields"] == _V1_FIELDS
    # v2 node: new sibling, §2.0 structure
    fv2 = result["kie_fields_v2"]
    assert fv2["schema_version"] == 2
    assert fv2["doc_type"] == "invoice"
    assert fv2["fields"]["invoice_number"]["value"] == "INV-100"
    assert fv2["fields"]["invoice_number"]["confidence"] == 0.9
    assert fv2["fields"]["payment_terms"]["presence"] == "not_present"
    # P2-2: fill-rate caliber unchanged (confidence_avg still fill-based);
    # model-side mean lives in the NEW key only
    meta = result["kie_meta"]
    assert meta["confidence_avg"] == 0.6667
    assert meta["kie_confidence_mean"] == 0.9
    # conservation list surfaced (B4)
    assert isinstance(result["kie_validation_conservation"], list)


def test_envelope_dual_nodes_and_conservation_top_level() -> None:
    result = {
        "layout": {},
        "kie_fields": dict(_V1_FIELDS),
        "kie_fields_v2": normalize_v2(_RAW_V2_INPUT, "invoice"),
        "kie_validation_conservation": [
            {"equation": "e", "lhs": 1.0, "rhs": 2.0, "passed": False}
        ],
        "kie_meta": {"attempted": True, "succeeded": True, "stage": "completed"},
    }
    ctx = {
        "task_id": "t-env",
        "file_path": "sample.png",
        "task": {"file_name": "sample.png", "envelope": None},
        "options": {"enable_hitl": False},
        "result": result,
        "start_time": datetime.now(),
        "orchestrator": _FakeOrchestrator(),
    }
    asyncio.run(phase1_envelope_step(ctx))
    envelope = ctx["task"]["envelope"]
    view = envelope["view"]
    # v1 node byte-identical semantics
    assert view["fields"] == _V1_FIELDS
    # v2 sibling node present with version marker
    assert view["fields_v2"]["schema_version"] == 2
    # conservation at envelope top level (F2 data source)
    assert envelope["validation_conservation"][0]["passed"] is False


def test_bbox_backfill_runs_at_envelope_stage() -> None:
    layout = {
        "elements": [
            {
                "id": "b0",
                "type": "text",
                "page": 1,
                "bbox": {"x0": 0, "y0": 0, "x1": 10, "y1": 10},
                "polygon_preprocessed": [0.0, 0.0, 10.0, 0.0, 10.0, 10.0, 0.0, 10.0],
                "text": "Invoice Number: INV-100",
                "confidence": 0.9,
            }
        ],
        "preprocessed_image_width": 100,
        "preprocessed_image_height": 100,
    }
    result = {
        "layout": layout,
        "kie_fields": dict(_V1_FIELDS),
        "kie_fields_v2": normalize_v2(_RAW_V2_INPUT, "invoice"),
        "kie_meta": {"attempted": True, "succeeded": True, "stage": "completed"},
    }
    ctx = {
        "task_id": "t-bbox",
        "file_path": "sample.png",
        "task": {"file_name": "sample.png", "envelope": None},
        "options": {},
        "result": result,
        "start_time": datetime.now(),
        "orchestrator": _FakeOrchestrator(),
    }
    asyncio.run(phase1_envelope_step(ctx))
    view = ctx["task"]["envelope"]["view"]
    bbox = view["fields_v2"]["fields"]["invoice_number"]["bbox"]
    assert bbox and bbox["regions"], "polygon channel must fill from view elements"
    assert bbox["regions"][0]["pageNumber"] == 1
    stats = view["fields_v2_stats"]
    assert stats["polygon_channel"] == 1
    # P-063 R4-P1-3/G6: default off -> NO bbox_page key anywhere.
    for field in view["fields_v2"]["fields"].values():
        assert "bbox_page" not in field


def test_bbox_page_annotated_only_when_flag_on(monkeypatch) -> None:
    # P-063 R4-P1-3: flag on -> Channel B annotation = regions[0].pageNumber.
    from app.core.config import settings

    monkeypatch.setattr(settings, "KIE_VERIFICATION_ENABLED", True)
    layout = {
        "elements": [
            {
                "id": "b0",
                "type": "text",
                "page": 1,
                "bbox": {"x0": 0, "y0": 0, "x1": 10, "y1": 10},
                "polygon_preprocessed": [0.0, 0.0, 10.0, 0.0, 10.0, 10.0, 0.0, 10.0],
                "text": "Invoice Number: INV-100",
                "confidence": 0.9,
            }
        ],
        "preprocessed_image_width": 100,
        "preprocessed_image_height": 100,
    }
    result = {
        "layout": layout,
        "kie_fields": dict(_V1_FIELDS),
        "kie_fields_v2": normalize_v2(_RAW_V2_INPUT, "invoice"),
        "kie_meta": {"attempted": True, "succeeded": True, "stage": "completed"},
    }
    ctx = {
        "task_id": "t-bbox-flag",
        "file_path": "sample.png",
        "task": {"file_name": "sample.png", "envelope": None},
        "options": {},
        "result": result,
        "start_time": datetime.now(),
        "orchestrator": _FakeOrchestrator(),
    }
    asyncio.run(phase1_envelope_step(ctx))
    field = ctx["task"]["envelope"]["view"]["fields_v2"]["fields"]["invoice_number"]
    assert field["bbox_page"] == 1


def test_bbox_page_skips_illegal_region_page_number() -> None:
    from app.orchestration.steps.envelope import _annotate_bbox_page

    fields_v2 = {
        "fields": {
            "zero_page": {
                "bbox": {"spans": [], "regions": [{"pageNumber": 0, "polygon": [0, 0, 1, 1]}]}
            },
            "bad_page": {
                "bbox": {"spans": [], "regions": [{"pageNumber": "x", "polygon": [0, 0, 1, 1]}]}
            },
            "missing_page": {
                "bbox": {"spans": [], "regions": [{"polygon": [0, 0, 1, 1]}]}
            },
            "ok_page": {
                "bbox": {"spans": [], "regions": [{"pageNumber": 2, "polygon": [0, 0, 1, 1]}]}
            },
        }
    }
    _annotate_bbox_page(fields_v2, 1)
    fields = fields_v2["fields"]
    assert "bbox_page" not in fields["zero_page"]
    assert "bbox_page" not in fields["bad_page"]
    assert "bbox_page" not in fields["missing_page"]
    assert fields["ok_page"]["bbox_page"] == 2


def test_qwen_service_dual_output_keys(tmp_path) -> None:
    image = tmp_path / "img.png"
    image.write_bytes(b"fake")
    svc = QwenDocumentKIEService()
    svc._manager = SimpleNamespace(
        extract=lambda *a, **k: {"type": "invoice", "fields": dict(_V1_FIELDS)}
    )
    svc._init_wall_ms = 0
    out = asyncio.run(svc.extract_fields(str(image), "invoice"))
    # v1 contract byte-identical
    assert out["fields"] == _V1_FIELDS
    assert out["confidence_avg"] >= 0.0
    # parallel v2 present
    assert out["fields_v2"]["schema_version"] == 2
    assert out["fields_v2"]["fields"]["invoice_number"]["presence"] == "present"
    assert out["fields_v2"]["fields"]["payment_terms"]["presence"] == "not_present"


def test_text_first_channel_passes_page_text_to_v2(tmp_path) -> None:
    svc = QwenDocumentKIEService()
    captured = {"texts": []}

    def fake_extract_text_first(page_text, option_type, **kwargs):
        captured["texts"].append(page_text)
        # post-B1/B2 model output is the v2 object form
        return {"type": option_type, "fields": {"receipt_number": {"value": ""}}}

    svc._manager = SimpleNamespace(extract_text_first=fake_extract_text_first)
    svc._init_wall_ms = 0
    payload = {"windows": ["RECEIPT NO: ____", "TOTAL 2,516.28"], "n_chars": 30}
    out = asyncio.run(
        svc._extract_text_first("f.pdf", "receipt", payload)
    )
    assert captured["texts"] == ["RECEIPT NO: ____", "TOTAL 2,516.28"]
    fields_v2 = out["fields_v2"]["fields"]
    # empty value + label signal present in page text -> uncertain (B3);
    # the v2 normalization page_text = windows joined
    assert fields_v2["receipt_number"]["presence"] == "uncertain"
