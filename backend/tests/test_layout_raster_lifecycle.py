"""P-063 P2-5: raster page lifecycle + threshold single source (mock).

Engine contract: raster page images are retained on SUCCESS and transferred
via ``rasterized_pages`` (schema R5-P2-4: page 1-based, path, width, height);
any exception removes every engine-generated image and never leaks the
transfer key; a failed page's image is removed immediately and never enters
the list. layout_step pops the transfer key (default-off result["layout"]
verbatim-identical to baseline — G1/G3). Threshold ``0.60`` appears exactly
once in the codebase path that computes verdicts (single source, R5-P2-5).
"""

import asyncio
from pathlib import Path
from typing import Any, Dict, List

import fitz
import pytest

from app.services.layout_engine_ppstructure import PPStructureEngine
from app.services.layout_engine_subprocess import (
    PPStructureSubprocessEngine,
    _build_pdf_layout_result,
)


def _two_page_pdf(tmp_path: Path) -> str:
    doc = fitz.open()
    doc.new_page()
    doc.new_page()
    path = tmp_path / "doc.pdf"
    doc.save(str(path))
    doc.close()
    return str(path)


class _FakeWorkerEngine:
    """Stand-in exposing only the surface the page-by-page driver touches."""

    def __init__(self, results: List[Any], fail_on: List[int] = None):
        self._results = list(results)
        self._fail_on = set(fail_on or [])
        self.calls = 0

    def _call_worker(self, file_path: str, cmd: str = "analyze", page_num=None):  # noqa: D401
        self.calls += 1
        if page_num in self._fail_on:
            raise RuntimeError("worker page failure")
        return self._results.pop(0)


def _subprocess_engine_with(monkeypatch, fake_worker) -> PPStructureSubprocessEngine:
    engine = PPStructureSubprocessEngine.__new__(PPStructureSubprocessEngine)
    monkeypatch.setattr(engine, "_call_worker", fake_worker._call_worker)
    return engine


# ---------------------------------------------------------------------------
# _build_pdf_layout_result transfer-key shape
# ---------------------------------------------------------------------------


def test_build_result_without_rasterized_keeps_key_absent() -> None:
    out = _build_pdf_layout_result(2, [], [], [])
    assert "rasterized_pages" not in out


def test_build_result_with_rasterized_transfers_list() -> None:
    pages = [{"page": 1, "path": "a.png", "width": 100, "height": 50}]
    out = _build_pdf_layout_result(2, [], [], [], [], pages)
    assert out["rasterized_pages"] == pages


# ---------------------------------------------------------------------------
# Subprocess page-by-page driver lifecycle
# ---------------------------------------------------------------------------


def test_driver_success_retains_pages_and_transfers(monkeypatch, tmp_path) -> None:
    pdf_path = _two_page_pdf(tmp_path)
    fake = _FakeWorkerEngine(
        [
            {"elements": [{"id": "p1_e0", "type": "text"}], "page_layout": {}},
            {"elements": [{"id": "p2_e0", "type": "text"}], "page_layout": {}},
        ]
    )
    engine = _subprocess_engine_with(monkeypatch, fake)
    out = engine._call_worker_pdf_page_by_page(pdf_path)
    pages = out["rasterized_pages"]
    assert [p["page"] for p in pages] == [1, 2]
    assert all(Path(p["path"]).exists() for p in pages)
    assert all(p["width"] > 0 and p["height"] > 0 for p in pages)
    # Cleanup for the rest of the suite (success path: layout_step owns deletion).
    for p in pages:
        Path(p["path"]).unlink()


def test_driver_failed_page_image_removed_never_transferred(monkeypatch, tmp_path) -> None:
    pdf_path = _two_page_pdf(tmp_path)
    fake = _FakeWorkerEngine(
        [{"elements": [], "page_layout": {}}],
        fail_on=[2],
    )
    engine = _subprocess_engine_with(monkeypatch, fake)
    out = engine._call_worker_pdf_page_by_page(pdf_path)
    assert out["failed_pages"] == [2]
    pages = out["rasterized_pages"]
    assert [p["page"] for p in pages] == [1]
    # Page 2's image was deleted immediately; page 1's is retained.
    assert Path(pages[0]["path"]).exists()
    page2_image = f"{pdf_path}_layout_1.png"
    assert not Path(page2_image).exists()
    Path(pages[0]["path"]).unlink()


def test_driver_exception_cleans_all_generated_images(monkeypatch, tmp_path) -> None:
    pdf_path = _two_page_pdf(tmp_path)

    class _Boom:
        def __init__(self, path):
            self._path = path

        def init_forms(self):
            return None

        def close(self):
            return None

        def __len__(self):
            return 2

        def __getitem__(self, index):
            if index == 1:
                raise RuntimeError("render exploded mid-loop")
            return _RenderablePage()

    class _RenderablePage:
        def render(self, scale=2.0):
            class _Bitmap:
                def to_pil(self):
                    from PIL import Image

                    return Image.new("RGB", (10, 10))

            return _Bitmap()

    import pypdfium2

    monkeypatch.setattr(pypdfium2, "PdfDocument", _Boom)
    fake = _FakeWorkerEngine([{"elements": [], "page_layout": {}}])
    engine = _subprocess_engine_with(monkeypatch, fake)
    with pytest.raises(RuntimeError, match="render exploded"):
        engine._call_worker_pdf_page_by_page(pdf_path)
    # No engine-generated image survives the exception (fail-closed cleanup).
    assert not list(Path(tmp_path).glob("doc_layout_*.png"))


# ---------------------------------------------------------------------------
# In-process engine _analyze_pdf lifecycle
# ---------------------------------------------------------------------------


def _in_process_engine(monkeypatch, call_results: List[Any]) -> PPStructureEngine:
    engine = PPStructureEngine.__new__(PPStructureEngine)
    state = {"calls": 0}

    def _fake_call_engine(img_path, vis_src_path=None):
        idx = state["calls"]
        state["calls"] += 1
        result = call_results[idx]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(engine, "_call_engine", _fake_call_engine)
    monkeypatch.setattr(engine, "_parse_result", lambda result, page: [])
    monkeypatch.setattr(engine, "_get_page_summary", lambda elements: {})
    monkeypatch.setattr(engine, "_get_document_summary", lambda elements: {})
    return engine


def test_inprocess_pdf_success_retains_and_transfers(monkeypatch, tmp_path) -> None:
    pdf_path = _two_page_pdf(tmp_path)
    engine = _in_process_engine(monkeypatch, [{"ok": 1}, {"ok": 2}])
    out = asyncio.run(engine._analyze_pdf(pdf_path))
    pages = out["rasterized_pages"]
    assert [p["page"] for p in pages] == [1, 2]
    assert all(Path(p["path"]).exists() for p in pages)
    for p in pages:
        Path(p["path"]).unlink()


def test_inprocess_pdf_exception_cleans_generated(monkeypatch, tmp_path) -> None:
    pdf_path = _two_page_pdf(tmp_path)
    engine = _in_process_engine(monkeypatch, [{"ok": 1}, RuntimeError("engine boom")])
    with pytest.raises(RuntimeError, match="engine boom"):
        asyncio.run(engine._analyze_pdf(pdf_path))
    assert not list(Path(tmp_path).glob("doc_layout_*.png"))


# ---------------------------------------------------------------------------
# Threshold single source (R5-P2-5): one literal 0.60 in verification.py,
# none in the surfaces that must reference the constant.
# ---------------------------------------------------------------------------


def test_threshold_literal_single_source() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    verification_src = (repo_root / "backend/app/services/kie/verification.py").read_text(encoding="utf-8")
    assert verification_src.count("0.60") == 1, "threshold literal must be the single constant definition"
    for rel in (
        "backend/app/orchestration/steps/governance.py",
        "backend/app/services/proof_report_kie.py",
        "backend/app/services/proof_report.py",
    ):
        assert (repo_root / rel).read_text(encoding="utf-8").count("0.60") == 0, (
            f"{rel} must reference the constant, never a second literal"
        )
