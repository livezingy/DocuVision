"""
OCR Service - PaddleOCR primary engine.
"""

from typing import Dict, Any, List, Optional
from abc import ABC, abstractmethod
from loguru import logger
import os
# P-039: top-level `import paddle` removed (never used at module scope; engine imports paddleocr in _init_engine).



class BaseOCREngine(ABC):
    """Abstract base class for OCR engines"""

    @abstractmethod
    def is_ready(self) -> bool:
        pass

    @abstractmethod
    async def recognize(self, file_path: str, language: str = "en") -> Dict[str, Any]:
        pass

    @abstractmethod
    def get_name(self) -> str:
        pass


class PaddleOCREngine(BaseOCREngine):
    """
    Primary OCR Engine - PaddleOCR

    Advantages:
    - High accuracy for Chinese/English (>95%)
    - Lightweight PP-OCRv4 model
    - Built-in layout analysis
    - Active community support
    """

    def __init__(self, use_gpu: bool = False, lang: str = "ch"):
        self._ocr = None
        self._ready = False
        self._use_gpu = use_gpu
        self._lang = lang
        # Lazy init to avoid loading OCR models during API startup.
        # Engine will initialize on first recognize() call.

    def _init_engine(self):
        try:
            from paddleocr import PaddleOCR
            import paddleocr

            # Log version for debugging
            try:
                version = paddleocr.__version__
                logger.info(f"PaddleOCR version: {version}")
            except:
                pass

            # PaddleOCR 3.x init params. Device "cpu"/"gpu" (not "gpu:0"); use_doc_preprocessor
            # invalid; use_angle_cls deprecated. use_doc_unwarping=False (P-021): the flag is a
            # frame contract - rationale + lock in tests/test_ocr_service_engine_params.py, design §3.3.
            init_params = {
                "lang": self._lang,
                "device": "gpu" if self._use_gpu else "cpu",
                "use_doc_orientation_classify": False,
                "use_doc_unwarping": False,
            }

            self._ocr = PaddleOCR(**init_params)
            self._ready = True
            logger.info("PaddleOCR 3.x engine initialized successfully")
        except ImportError as e:
            logger.warning(f"PaddleOCR not installed: {e}")
            self._ready = False
        except RuntimeError as e:
            # Handle PDX already initialized error - PaddleX should only be initialized once in main.py
            if "PDX has already been initialized" in str(e):
                logger.debug(f"PaddleOCR PDX initialization already done by main.py")
                # Still mark as ready since models are already loaded
                self._ready = True
            else:
                logger.error(f"PaddleOCR initialization failed: {e}")
                self._ready = False
        except Exception as e:
            logger.error(f"PaddleOCR initialization failed: {e}")
            self._ready = False

    def is_ready(self) -> bool:
        return self._ready

    def get_name(self) -> str:
        return "PaddleOCR"

    def _poly_to_list(self, poly: Any) -> List[List[float]]:
        """
        Convert a polygon-like object (numpy array/list/tuple) to a JSON-friendly list.

        Args:
            poly: Polygon points, typically shape (N, 2).

        Returns:
            List of [x, y] points as floats.
        """
        try:
            if hasattr(poly, "tolist"):
                poly = poly.tolist()
        except Exception:
            pass

        points: List[List[float]] = []
        if isinstance(poly, (list, tuple)):
            for p in poly:
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    try:
                        points.append([float(p[0]), float(p[1])])
                    except Exception:
                        continue
        return points

    def _bbox_from_poly(self, poly_points: List[List[float]]) -> Dict[str, float]:
        """Compute bbox from polygon points."""
        if not poly_points:
            return {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0}
        xs = [p[0] for p in poly_points]
        ys = [p[1] for p in poly_points]
        x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
        return {"x": x1, "y": y1, "width": max(0.0, x2 - x1), "height": max(0.0, y2 - y1)}

    def _convert_predict_dict(self, result_dict: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Convert PaddleOCR 3.x `predict()` dict output into unified per-line dict items.

        Expected keys (may vary by version):
        - rec_texts: List[str]
        - rec_scores: List[float]
        - rec_polys / dt_polys: List[polygon]
        - rec_boxes: ndarray (N, 4) (optional, may be used when polys are missing)
        """
        rec_texts = result_dict.get("rec_texts") or result_dict.get("rec_text") or []
        rec_scores = result_dict.get("rec_scores") or []
        polys = result_dict.get("rec_polys") or result_dict.get("dt_polys") or []

        # Try to use rec_boxes as a fallback polygon source.
        if (not polys) and result_dict.get("rec_boxes") is not None:
            boxes = result_dict.get("rec_boxes")
            try:
                if hasattr(boxes, "tolist"):
                    boxes = boxes.tolist()
            except Exception:
                pass
            polys = []
            if isinstance(boxes, list):
                for b in boxes:
                    # Common formats: [x1, y1, x2, y2] or [x1, y1, x2, y2, ...]
                    if isinstance(b, (list, tuple)) and len(b) >= 4:
                        x1, y1, x2, y2 = b[0], b[1], b[2], b[3]
                        polys.append([[x1, y1], [x2, y1], [x2, y2], [x1, y2]])

        items: List[Dict[str, Any]] = []
        if not isinstance(rec_texts, list):
            return items

        for i, text in enumerate(rec_texts):
            if text is None:
                continue
            text_str = str(text)
            if not text_str.strip():
                continue

            conf = 0.0
            if isinstance(rec_scores, list) and i < len(rec_scores):
                try:
                    conf = float(rec_scores[i])
                except Exception:
                    conf = 0.0

            poly_points: List[List[float]] = []
            if isinstance(polys, list) and i < len(polys):
                poly_points = self._poly_to_list(polys[i])

            items.append(
                {
                    "text": text_str,
                    "confidence": conf,
                    "polygon": poly_points,
                    "bbox": self._bbox_from_poly(poly_points),
                }
            )

        return items

    def _save_visualization_outputs(self, result: Any, img_path: str) -> None:
        """Best-effort save_to_img for PaddleOCR prediction outputs."""
        # Use file-relative path to support both local and cloud environments
        # __file__ points to: {project_root}/backend/app/services/ocr_service.py
        # We need to go up 3 levels to reach project_root
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        output_dir = os.path.join(project_root, "outputs", "paddleocr_visualizations")

        try:
            os.makedirs(output_dir, exist_ok=True)
        except Exception as e:
            logger.warning(f"Failed to create PaddleOCR output directory {output_dir}: {e}")
            return

        candidates: List[Any] = []
        if isinstance(result, list):
            candidates = result
        else:
            candidates = [result]

        saved_any = False
        for idx, item in enumerate(candidates):
            if not hasattr(item, "save_to_img"):
                continue
            try:
                # save_to_img accepts a directory path and writes visualization files there.
                item.save_to_img(save_path=output_dir)
                saved_any = True
            except Exception as e:
                logger.debug(f"PaddleOCR save_to_img failed for candidate {idx}: {e}")

        if saved_any:
            logger.info(f"PaddleOCR visualization saved to: {output_dir} | source={img_path}")

    def _call_ocr(self, img_path: str):
        """Call OCR using PaddleOCR 3.x predict() method"""
        try:
            # PaddleOCR 3.x predict() method
            result = self._ocr.predict(img_path)
            self._save_visualization_outputs(result, img_path)

            # PaddleOCR 3.x may return a dict with `rec_texts/rec_scores/rec_polys`.
            if isinstance(result, dict):
                return self._convert_predict_dict(result)

            # Convert Result objects to list format if needed
            if result and isinstance(result, list) and len(result) > 0:
                result_obj = result[0]
                # Some PaddleOCR builds return a dict inside a single-item list.
                if isinstance(result_obj, dict):
                    return self._convert_predict_dict(result_obj)
                # Check if it's a Result object with attributes
                if hasattr(result_obj, 'dt_polys') and hasattr(result_obj, 'rec_text'):
                    ocr_data = []
                    dt_polys = getattr(result_obj, 'dt_polys', [])
                    rec_text = getattr(result_obj, 'rec_text', [])
                    for poly, text_info in zip(dt_polys, rec_text):
                        if isinstance(text_info, (list, tuple)) and len(text_info) >= 2:
                            text, confidence = text_info[0], text_info[1]
                        else:
                            text, confidence = str(text_info), 0.0
                        ocr_data.append([poly, (text, confidence)])
                    return ocr_data
                # If it's already in list format, return as is
                elif isinstance(result_obj, list):
                    return result_obj
            return result if result else []
        except Exception as e:
            logger.error(f"OCR prediction failed: {e}")
            raise

    def predict_rec(self, img_path: str) -> Dict[str, Any]:
        """Raw PaddleOCR 3.x predict for the P-063 rec-join path (S0.1).

        Returns the raw predict dict (rec_texts/rec_scores/rec_boxes/rec_polys,
        first item unwrapped when the build returns a single-item list); {}
        when the shape is unusable. Raises through when the engine is not
        ready — the per-page caller owns skip policy.
        """
        if not self._ready:
            self._init_engine()
            if not self._ready:
                raise RuntimeError("PaddleOCR engine not ready")
        result = self._ocr.predict(img_path)
        self._save_visualization_outputs(result, img_path)
        if isinstance(result, dict):
            return result
        if isinstance(result, list) and result and isinstance(result[0], dict):
            return result[0]
        return {}

    async def recognize(self, file_path: str, language: str = "en") -> Dict[str, Any]:
        if not self._ready:
            self._init_engine()
            if not self._ready:
                raise RuntimeError("PaddleOCR engine not ready")

        ext = os.path.splitext(file_path)[1].lower()

        if ext == '.pdf':
            return await self._process_pdf(file_path)
        else:
            return await self._process_image(file_path)

    async def _process_pdf(self, pdf_path: str) -> Dict[str, Any]:
        import pypdfium2

        pdf = pypdfium2.PdfDocument(pdf_path)
        # init_forms 必须在 pdf[i] 取页前调用（formenv 在取柄时绑定）；普通 PDF 无害 no-op。
        pdf.init_forms()
        page_count = len(pdf)  # 保存页数，避免关闭后访问
        all_blocks = []

        try:
            for page_num in range(page_count):
                page = pdf[page_num]

                # Render page to image (2x scale for better accuracy);
                # to_pil() 恒为 RGB 3 通道
                bitmap = page.render(scale=2.0)

                img_path = f"{pdf_path}_page_{page_num}.png"
                bitmap.to_pil().save(img_path)

                # OCR recognition
                result = self._call_ocr(img_path)

                if result:
                    blocks = self._parse_result(result, page_num + 1)
                    all_blocks.extend(blocks)

                # Clean up temp file
                if os.path.exists(img_path):
                    os.remove(img_path)
        finally:
            pdf.close()

        return {
            "engine": "PaddleOCR",
            "page_count": page_count,
            "text_blocks": all_blocks,
            "full_text": "\n".join([b["text"] for b in all_blocks])
        }

    async def _process_image(self, img_path: str) -> Dict[str, Any]:
        result = self._call_ocr(img_path)
        blocks = self._parse_result(result, 1) if result else []

        return {
            "engine": "PaddleOCR",
            "page_count": 1,
            "text_blocks": blocks,
            "full_text": "\n".join([b["text"] for b in blocks])
        }

    def _parse_result(self, ocr_result: List, page_num: int) -> List[Dict[str, Any]]:
        """Parse PaddleOCR 3.x result format"""
        blocks = []

        for item in ocr_result:
            if isinstance(item, dict) and 'text' in item:
                # PaddleOCR 3.x format with dict structure
                block = {
                    "text": item.get('text', ''),
                    "confidence": round(item.get('confidence', 0.0), 4),
                    "page": page_num,
                    "bbox": item.get('bbox', {}),
                    "polygon": item.get('polygon', [])
                }
                blocks.append(block)
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                # Standard list format: [[box], (text, confidence)]
                box, text_info = item[0], item[1]
                if isinstance(text_info, (list, tuple)) and len(text_info) >= 2:
                    text, confidence = text_info[0], text_info[1]
                else:
                    text, confidence = str(text_info), 0.0

                x_coords = [p[0] for p in box] if isinstance(box, list) else []
                y_coords = [p[1] for p in box] if isinstance(box, list) else []
                block = {
                    "text": text,
                    "confidence": round(confidence, 4),
                    "page": page_num,
                    "bbox": {
                        "x": min(x_coords) if x_coords else 0,
                        "y": min(y_coords) if y_coords else 0,
                        "width": (max(x_coords) - min(x_coords)) if x_coords else 0,
                        "height": (max(y_coords) - min(y_coords)) if y_coords else 0
                    },
                    "polygon": box
                }
                blocks.append(block)

        # Sort by position (top to bottom, left to right)
        blocks.sort(key=lambda b: (b["bbox"]["y"], b["bbox"]["x"]))

        return blocks


class OCRService:
    """
    OCR Service backed by PaddleOCR.
    """

    def __init__(self, use_gpu: bool = False, lang: str = "ch"):
        self.engines: Dict[str, BaseOCREngine] = {}
        self.default_engine = "paddleocr"
        self._use_gpu = use_gpu
        self._lang = lang
        self._init_engines()

    def _init_engines(self):
        """Initialize all available OCR engines"""
        # Primary: PaddleOCR
        paddle_engine = PaddleOCREngine(use_gpu=self._use_gpu, lang=self._lang)
        self.engines["paddleocr"] = paddle_engine

        logger.info(f"Available OCR engines: {list(self.engines.keys())}")

    def is_ready(self) -> bool:
        """Check if any OCR engine is available"""
        return len(self.engines) > 0

    def get_available_engines(self) -> List[str]:
        """Get list of available engines"""
        return list(self.engines.keys())

    def get_engine(self, engine_name: Optional[str] = None) -> BaseOCREngine:
        """Get specified engine or default/fallback"""
        if engine_name and engine_name in self.engines:
            return self.engines[engine_name]

        # Try default engine
        if self.default_engine in self.engines:
            return self.engines[self.default_engine]

        # Use any available engine
        if self.engines:
            return list(self.engines.values())[0]

        raise RuntimeError("No OCR engine available")

    async def recognize_rec_by_page(
        self, image_path: str, frame: str = "preprocessed_page"
    ) -> Dict[str, Any]:
        """P-063 S0.1: per-page word boxes + scores for the paddlex_rec join.

        Thin wrapper over ``app.services.ocr_rec_by_page`` (pure logic split,
        keeps this module within the 500-line budget). ``frame`` is supplied
        by the caller and passed through verbatim (P2-3). Raises through on
        engine failure — the layout_step caller catches per page.
        """
        from app.services.ocr_rec_by_page import recognize_rec_by_page as _impl

        return await _impl(self.get_engine("paddleocr"), image_path, frame)

    async def recognize(
        self,
        file_path: str,
        language: str = "en",
        engine: Optional[str] = None,
        fallback: bool = True
    ) -> Dict[str, Any]:
        """
        Recognize text from document

        Args:
            file_path: Path to PDF or image file
            language: Language code (en, ch, etc.)
            engine: Specific engine to use (paddleocr, tesseract, easyocr)
            fallback: Whether to try fallback engines on failure

        Returns:
            OCR result dictionary
        """
        engines_to_try = []

        if engine and engine in self.engines:
            engines_to_try.append(engine)
        else:
            for eng in ["paddleocr"]:
                if eng in self.engines:
                    engines_to_try.append(eng)

        last_error = None

        for eng_name in engines_to_try:
            try:
                eng = self.engines[eng_name]
                logger.info(f"Trying OCR with {eng.get_name()}...")
                result = await eng.recognize(file_path, language)
                result["engine_used"] = eng_name
                return result
            except Exception as e:
                logger.warning(f"{eng_name} failed: {e}")
                last_error = e
                if not fallback:
                    raise

        raise RuntimeError(f"All OCR engines failed. Last error: {last_error}")
