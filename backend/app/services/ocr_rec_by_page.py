"""P-063 S0.1 rec-join collection: per-page word-box OCR payload builder.

Pure logic for ``OCRService.recognize_rec_by_page`` (thin wrapper lives in
``ocr_service.py``; this file is split out to keep that module within the
500-line budget, F1). Closed output shape (P2-3 clarifications, 候 D 追认):

    {"boxes": [[x1, y1, x2, y2], ...], "scores": [float, ...],
     "frame": <passthrough>, "width": int, "height": int}

``frame`` is supplied by the CALLER and passed through verbatim
(``preprocessed_page`` for the single-image path, ``layout_raster`` for PDF
raster pages; the ``source_image`` fallback label is a review P2-2 deviation
candidate). ``width``/``height`` are probed from the ACTUAL OCR'd image file
(PIL) — they are the join's same-source reference (bounds containment, not
frame comparison). ``rec_boxes`` is preferred; when absent, ``rec_polys``
polygons are reduced to bounding rectangles (A3 caliber).
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

FRAME_PREPROCESSED_PAGE = "preprocessed_page"
FRAME_LAYOUT_RASTER = "layout_raster"
FRAME_SOURCE_IMAGE = "source_image"

DEFAULT_FRAME = FRAME_PREPROCESSED_PAGE


def _tolist(value: Any) -> Any:
    """Normalize numpy arrays / ndarray-like to plain lists (A3 caliber)."""
    if hasattr(value, "tolist"):
        try:
            return value.tolist()
        except Exception:
            return None
    return value


def _rect_from_polygon(poly: Any) -> List[float] | None:
    """Reduce one polygon (list of [x, y] points) to ``[x1, y1, x2, y2]``."""
    if not isinstance(poly, (list, tuple)) or len(poly) < 3:
        return None
    xs: List[float] = []
    ys: List[float] = []
    for point in poly:
        if isinstance(point, (list, tuple)) and len(point) >= 2:
            try:
                xs.append(float(point[0]))
                ys.append(float(point[1]))
            except (TypeError, ValueError):
                return None
    if not xs:
        return None
    return [min(xs), min(ys), max(xs), max(ys)]


def probe_image_size(image_path: str) -> Tuple[int, int]:
    """(width, height) of the actual image file; (0, 0) when unprobeable."""
    try:
        from PIL import Image

        with Image.open(image_path) as img:
            width, height = img.size
        return int(width), int(height)
    except Exception:
        return 0, 0


def build_rec_payload(
    predict_result: Any,
    width: int,
    height: int,
    frame: str = DEFAULT_FRAME,
) -> Dict[str, Any]:
    """Build the closed rec payload from a raw PaddleOCR 3.x predict dict.

    Accepts the dict directly or a single-item list wrapper. Empty/unusable
    input yields empty ``boxes``/``scores`` with the probed sizes still
    written (P2-3: empty result -> empty lists + sizes kept).
    """
    raw = predict_result[0] if (
        isinstance(predict_result, list)
        and predict_result
        and isinstance(predict_result[0], dict)
    ) else predict_result
    raw = raw if isinstance(raw, dict) else {}

    rec_scores = _tolist(raw.get("rec_scores")) or []
    boxes: List[List[float]] = []

    rec_boxes = _tolist(raw.get("rec_boxes"))
    if isinstance(rec_boxes, list) and rec_boxes:
        for box in rec_boxes:
            if isinstance(box, (list, tuple)) and len(box) >= 4:
                try:
                    boxes.append([float(box[0]), float(box[1]), float(box[2]), float(box[3])])
                except (TypeError, ValueError):
                    continue

    if not boxes:
        polys = _tolist(raw.get("rec_polys")) or _tolist(raw.get("dt_polys")) or []
        if isinstance(polys, list):
            for poly in polys:
                rect = _rect_from_polygon(poly)
                if rect is not None:
                    boxes.append(rect)

    scores: List[float] = []
    if isinstance(rec_scores, list):
        # Align by index; truncate to the matched-box length.
        for score in rec_scores[: len(boxes)]:
            try:
                scores.append(float(score))
            except (TypeError, ValueError):
                scores.append(0.0)
        while len(scores) < len(boxes):
            scores.append(0.0)

    return {
        "boxes": boxes,
        "scores": scores,
        "frame": frame,
        "width": int(width),
        "height": int(height),
    }


async def recognize_rec_by_page(
    engine: Any,
    image_path: str,
    frame: str = DEFAULT_FRAME,
) -> Dict[str, Any]:
    """Run per-page rec OCR via ``engine.predict_rec`` and shape the payload.

    ``engine`` is the paddleocr engine (duck-typed ``predict_rec``); the
    probed size always reflects the file on disk even if predict yields
    nothing. Raises through engine failures — the caller decides per-page
    skip policy (layout_step catches per page, fail-closed join on miss).
    """
    width, height = probe_image_size(image_path)
    raw = engine.predict_rec(image_path)
    return build_rec_payload(raw, width, height, frame)
