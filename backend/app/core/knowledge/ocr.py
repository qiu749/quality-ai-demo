"""本机中文 OCR。使用 RapidOCR（PP-OCRv6，ONNX），不把页面图像发到外部接口。"""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

_ENGINE = None
_ENGINE_ERROR: str | None = None
_LOCK = threading.Lock()
_INIT_DONE = False


def ocr_engine_name() -> str | None:
    """返回已就绪的本机 OCR 引擎名。"""
    _ensure_engine()
    if _ENGINE is not None:
        return "rapidocr"
    return None


def ocr_available() -> bool:
    return ocr_engine_name() is not None


def ocr_engine_error() -> str | None:
    _ensure_engine()
    return _ENGINE_ERROR


def _ensure_engine() -> None:
    global _ENGINE, _ENGINE_ERROR, _INIT_DONE
    if _INIT_DONE:
        return
    with _LOCK:
        if _INIT_DONE:
            return
        try:
            from rapidocr import RapidOCR

            _ENGINE = RapidOCR()
            _ENGINE_ERROR = None
        except Exception as exc:
            _ENGINE = None
            _ENGINE_ERROR = str(exc)
            logger.warning("RapidOCR 初始化失败：%s", exc)
        _INIT_DONE = True


def ocr_pixmap_array(image: np.ndarray) -> str:
    """对 RGB/BGR 图像做中文 OCR，返回按阅读顺序拼接的文本。"""
    _ensure_engine()
    if _ENGINE is None:
        return ""
    if image is None or getattr(image, "size", 0) == 0:
        return ""
    try:
        result = _ENGINE(image)
    except Exception as exc:
        logger.warning("RapidOCR 识别失败：%s", exc)
        return ""
    txts = getattr(result, "txts", None) or ()
    boxes = getattr(result, "boxes", None)
    pairs: list[tuple[float, float, str]] = []
    for i, txt in enumerate(txts):
        if not txt:
            continue
        y0, x0 = 0.0, 0.0
        if boxes is not None and i < len(boxes):
            try:
                box = boxes[i]
                ys = [float(p[1]) for p in box]
                xs = [float(p[0]) for p in box]
                y0, x0 = min(ys), min(xs)
            except Exception:
                pass
        pairs.append((y0, x0, str(txt)))
    pairs.sort(key=lambda t: (round(t[0] / 16) * 16, t[1]))
    text = "\n".join(p[2] for p in pairs)
    return _glue_ocr_tokens(text)


def ocr_pdf_page(page: Any, *, scale: float = 2.0) -> str:
    """渲染 PDF 页为图像后在本机识别。不调用外部 OCR 接口。"""
    import pymupdf

    matrix = pymupdf.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=matrix, alpha=False)
    if pix.n == 1:
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        arr = np.stack([arr, arr, arr], axis=-1)
    else:
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if arr.shape[-1] > 3:
            arr = arr[:, :, :3]
    return ocr_pixmap_array(arr)


def compact_qai_codes(text: str) -> str:
    """把被 OCR 拆成单字的 QAI 标记粘成连续码。"""
    if not text:
        return ""

    def glue(match: re.Match[str]) -> str:
        compact = re.sub(r"[^A-Za-z0-9-]", "", match.group(0))
        compact = re.sub(r"-{2,}", "-", compact)
        # 同时保留去连字符形式，便于和查询对齐：原样连字符版优先
        return compact.upper() if compact.upper().startswith("QAI") else match.group(0)

    text = re.sub(r"Q(?:\s*A\s*I)(?:[\s\-A-Za-z0-9]+)", glue, text, flags=re.I)
    return text


def _glue_ocr_tokens(text: str) -> str:
    """把 OCR 拆开的 QAI- 标记和多余空格粘回去。"""
    if not text:
        return ""
    text = text.replace("唯—", "唯一")
    return compact_qai_codes(text)
