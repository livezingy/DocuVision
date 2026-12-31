"""P-063 P2-2: layout_step single-image page-image source + fallback frame.

Single-image (non-PDF) path with the verification flag on: page image is
``preprocessed_image_path or ctx["file_path"]``; frame = ``preprocessed_page``
when a preprocessed image exists, else the fallback label ``source_image``
(review P2-2 deviation candidate, provenance only). PDF path: per-page
collection with frame ``layout_raster``. Flag off: OCR is never called and
no ``ocr_rec_by_page`` key appears. OCR failures never fail the task (join
lowers the page to none).
"""

import asyncio
from typing import Any, Dict, List

from app.core.config import settings
from app.orchestration.steps.perception import layout_step


class _FakeOrchestrator:
    def __init__(self, layout_result: Dict[str, Any], ocr):
        self.services = {
            "layout_service": SimpleLayout(layout_result),
            "ocr_service": ocr,
        }
        self.ocr_calls: List[Dict[str, Any]] = []

    def ensure_not_cancelled(self, ctx):
        return None

    async def update_progress(self, ctx, pct, msg):
        return None

    async def call_maybe_async(self, fn, *args, **kwargs):
        result = fn(*args, **kwargs)
        if asyncio.iscoroutine(result):
            return await result
        return result


class SimpleLayout:
    def __init__(self, result: Dict[str, Any]):
        self._result = result

    def analyze(self, file_path, engine=None, fallback=True):
        return self._result


class FakeOcr:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls: List[Dict[str, Any]] = []

    def recognize_rec_by_page(self, image_path: str, frame: str = "preprocessed_page"):
        self.calls.append({"path": image_path, "frame": frame})
        if self.fail:
            raise RuntimeError("ocr down")
        return {
            "boxes": [[0.0, 0.0, 10.0, 10.0]],
            "scores": [0.9],
            "frame": frame,
            "width": 100,
            "height": 100,
        }


def _ctx(orch, file_path, rasterized=None):
    layout_result = {"elements": [], "engine_used": "PP-StructureV3"}
    if rasterized is not None:
        layout_result["rasterized_pages"] = rasterized
    orch.services["layout_service"] = SimpleLayout(layout_result)
    return {
        "task_id": "t-rec",
        "task": {"file_name": file_path},
        "file_path": file_path,
        "options": {"enable_layout": True},
        "result": {"document_info": {"page_image_meta": {}, "debug_artifacts": []}},
        "orchestrator": orch,
        "debug_overlay_enabled": False,
    }


def test_single_image_with_prep_path(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(settings, "KIE_VERIFICATION_ENABLED", True)
    prep = tmp_path / "preprocessed.png"
    prep.write_bytes(b"x")
    ocr = FakeOcr()
    orch = _FakeOrchestrator({}, ocr)
    ctx = _ctx(orch, "scan.png")
    # Seed the layout result with a preprocessed image path.
    orch.services["layout_service"] = SimpleLayout(
        {"elements": [], "engine_used": "PP-StructureV3", "preprocessed_image_path": str(prep)}
    )
    asyncio.run(layout_step(ctx))
    assert ocr.calls == [{"path": str(prep), "frame": "preprocessed_page"}]
    assert ctx["result"]["ocr_rec_by_page"][1]["frame"] == "preprocessed_page"
    # The single-image source is NEVER deleted (only rasterized_pages paths).
    assert prep.exists()


def test_single_image_fallback_file_path(monkeypatch) -> None:
    monkeypatch.setattr(settings, "KIE_VERIFICATION_ENABLED", True)
    ocr = FakeOcr()
    orch = _FakeOrchestrator({}, ocr)
    ctx = _ctx(orch, "scan.png")
    asyncio.run(layout_step(ctx))
    assert ocr.calls == [{"path": "scan.png", "frame": "source_image"}]
    assert ctx["result"]["ocr_rec_by_page"][1]["frame"] == "source_image"


def test_flag_off_no_collection() -> None:
    ocr = FakeOcr()
    orch = _FakeOrchestrator({}, ocr)
    ctx = _ctx(orch, "scan.png")
    asyncio.run(layout_step(ctx))
    assert ocr.calls == []
    assert "ocr_rec_by_page" not in ctx["result"]


def test_single_image_ocr_failure_task_continues(monkeypatch) -> None:
    monkeypatch.setattr(settings, "KIE_VERIFICATION_ENABLED", True)
    ocr = FakeOcr(fail=True)
    orch = _FakeOrchestrator({}, ocr)
    ctx = _ctx(orch, "scan.png")
    asyncio.run(layout_step(ctx))  # must not raise
    assert "ocr_rec_by_page" not in ctx["result"]
    assert ctx["result"]["layout"]["engine_used"] == "PP-StructureV3"


def test_pdf_pages_collected_and_deleted(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(settings, "KIE_VERIFICATION_ENABLED", True)
    ocr = FakeOcr()
    orch = _FakeOrchestrator({}, ocr)
    page_files = []
    rasterized = []
    for page in (1, 2):
        path = tmp_path / f"doc_layout_{page - 1}.png"
        path.write_bytes(b"x")
        page_files.append(path)
        rasterized.append({"page": page, "path": str(path), "width": 100, "height": 100})
    ctx = _ctx(orch, "doc.pdf", rasterized=rasterized)
    asyncio.run(layout_step(ctx))
    assert [call["frame"] for call in ocr.calls] == ["layout_raster", "layout_raster"]
    assert set(ctx["result"]["ocr_rec_by_page"].keys()) == {1, 2}
    # Transfer key popped: result["layout"] has no rasterized_pages.
    assert "rasterized_pages" not in ctx["result"]["layout"]
    # Page images deleted after collection.
    assert all(not path.exists() for path in page_files)


def test_pdf_flag_off_zero_residual(monkeypatch, tmp_path) -> None:
    ocr = FakeOcr()
    orch = _FakeOrchestrator({}, ocr)
    page_file = tmp_path / "doc_layout_0.png"
    page_file.write_bytes(b"x")
    rasterized = [{"page": 1, "path": str(page_file), "width": 100, "height": 100}]
    ctx = _ctx(orch, "doc.pdf", rasterized=rasterized)
    baseline = {"elements": [], "engine_used": "PP-StructureV3"}
    asyncio.run(layout_step(ctx))
    assert ocr.calls == []
    assert "ocr_rec_by_page" not in ctx["result"]
    # G1/G3: default-off result["layout"] is verbatim-identical to the
    # baseline dict (transfer key popped, nothing added).
    assert ctx["result"]["layout"] == baseline
    assert not page_file.exists()


def test_pdf_missing_page_file_skipped(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(settings, "KIE_VERIFICATION_ENABLED", True)
    ocr = FakeOcr()
    orch = _FakeOrchestrator({}, ocr)
    rasterized = [
        {"page": 1, "path": str(tmp_path / "gone.png"), "width": 100, "height": 100},
        {"page": 2, "path": str(tmp_path / "kept.png"), "width": 100, "height": 100},
    ]
    kept = tmp_path / "kept.png"
    kept.write_bytes(b"x")
    ctx = _ctx(orch, "doc.pdf", rasterized=rasterized)
    asyncio.run(layout_step(ctx))  # missing file -> per-page skip, no raise
    assert set(ctx["result"]["ocr_rec_by_page"].keys()) == {1, 2}
    assert kept.exists() is False


def test_layout_step_requires_flag_for_collection() -> None:
    # Sanity: OCR service missing from services must not break the step.
    orch = _FakeOrchestrator({}, FakeOcr())
    del orch.services["ocr_service"]
    ctx = _ctx(orch, "scan.png")
    asyncio.run(layout_step(ctx))  # no raise
    assert "ocr_rec_by_page" not in ctx["result"]
