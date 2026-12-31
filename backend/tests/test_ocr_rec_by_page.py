"""P-063 P2-3: recognize_rec_by_page payload contract (mock, no paddle).

Closed output shape: ``{boxes: [[x1,y1,x2,y2],...], scores: [float,...],
frame: <passthrough>, width: int, height: int}``. rec_boxes preferred,
rec_polys reduced to bounding rectangles (A3 caliber); frame supplied by the
caller and passed through verbatim; empty predict -> empty lists with the
probed sizes still written; width/height probed from the actual image file.
"""

import asyncio
from typing import Any, Dict, List

from PIL import Image

from app.services.ocr_rec_by_page import (
    FRAME_LAYOUT_RASTER,
    FRAME_PREPROCESSED_PAGE,
    FRAME_SOURCE_IMAGE,
    build_rec_payload,
    probe_image_size,
    recognize_rec_by_page,
)


class _ToListOnly:
    """numpy-ndarray stand-in: exposes tolist(), not a list."""

    def __init__(self, data):
        self._data = data

    def tolist(self):
        return self._data


def test_rec_boxes_preferred() -> None:
    raw: Dict[str, Any] = {
        "rec_boxes": _ToListOnly([[10, 20, 50, 40], [60, 20, 90, 40]]),
        "rec_scores": [0.9, 0.5],
        "rec_polys": [[[0, 0], [1, 0], [1, 1], [0, 1]]],
    }
    payload = build_rec_payload(raw, 100, 200, FRAME_PREPROCESSED_PAGE)
    assert payload["boxes"] == [[10.0, 20.0, 50.0, 40.0], [60.0, 20.0, 90.0, 40.0]]
    assert payload["scores"] == [0.9, 0.5]
    assert payload["frame"] == FRAME_PREPROCESSED_PAGE
    assert payload["width"] == 100
    assert payload["height"] == 200


def test_rec_polys_fallback_reduced_to_rects() -> None:
    raw = {
        "rec_polys": _ToListOnly([[[10, 20], [50, 20], [50, 45], [10, 45]]]),
        "rec_scores": [0.8],
    }
    payload = build_rec_payload(raw, 100, 100)
    assert payload["boxes"] == [[10.0, 20.0, 50.0, 45.0]]
    assert payload["scores"] == [0.8]


def test_both_present_uses_rec_boxes() -> None:
    raw = {
        "rec_boxes": [[1, 2, 3, 4]],
        "rec_polys": [[[9, 9], [99, 9], [99, 99], [9, 99]]],
        "rec_scores": [0.7],
    }
    payload = build_rec_payload(raw, 100, 100)
    assert payload["boxes"] == [[1.0, 2.0, 3.0, 4.0]]


def test_empty_result_keeps_sizes() -> None:
    payload = build_rec_payload({}, 320, 240)
    assert payload == {
        "boxes": [],
        "scores": [],
        "frame": FRAME_PREPROCESSED_PAGE,
        "width": 320,
        "height": 240,
    }


def test_single_item_list_wrapper_unwrapped() -> None:
    raw = {"rec_boxes": [[5, 5, 10, 10]], "rec_scores": [0.6]}
    payload = build_rec_payload([raw], 50, 50)
    assert payload["boxes"] == [[5.0, 5.0, 10.0, 10.0]]


def test_scores_shorter_than_boxes_padded() -> None:
    raw = {"rec_boxes": [[1, 1, 2, 2], [3, 3, 4, 4]], "rec_scores": [0.9]}
    payload = build_rec_payload(raw, 10, 10)
    assert payload["scores"] == [0.9, 0.0]


def test_frame_passthrough_all_labels() -> None:
    raw: Dict[str, Any] = {}
    for frame in (FRAME_PREPROCESSED_PAGE, FRAME_LAYOUT_RASTER, FRAME_SOURCE_IMAGE):
        assert build_rec_payload(raw, 1, 1, frame)["frame"] == frame


def test_probe_image_size(tmp_path) -> None:
    image = tmp_path / "page.png"
    Image.new("RGB", (37, 11)).save(str(image))
    assert probe_image_size(str(image)) == (37, 11)


def test_probe_missing_image_zero() -> None:
    assert probe_image_size("Z:/definitely/not/here.png") == (0, 0)


def test_recognize_rec_by_page_end_to_end(tmp_path) -> None:
    image = tmp_path / "p.png"
    Image.new("RGB", (30, 40)).save(str(image))

    class FakeEngine:
        def predict_rec(self, img_path: str) -> Dict[str, Any]:
            return {"rec_boxes": [[0, 0, 10, 10]], "rec_scores": [0.99]}

    payload = asyncio.run(
        recognize_rec_by_page(FakeEngine(), str(image), FRAME_LAYOUT_RASTER)
    )
    assert payload["width"] == 30
    assert payload["height"] == 40
    assert payload["frame"] == FRAME_LAYOUT_RASTER
    assert payload["boxes"] == [[0.0, 0.0, 10.0, 10.0]]
