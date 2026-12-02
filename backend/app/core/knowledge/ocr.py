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
    img_w = float(image.shape[1]) if image.ndim >= 2 else 0.0
    items: list[tuple[float, float, float, str]] = []
    for i, txt in enumerate(txts):
        if not txt:
            continue
        y0, x0, x1 = 0.0, 0.0, 0.0
        if boxes is not None and i < len(boxes):
            try:
                box = boxes[i]
                ys = [float(p[1]) for p in box]
                xs = [float(p[0]) for p in box]
                y0, x0, x1 = min(ys), min(xs), max(xs)
            except Exception:
                pass
        items.append((y0, x0, x1, str(txt)))

    ordered = _sort_ocr_reading_order(items, img_w)
    text = "\n".join(p[3] for p in ordered)
    return _glue_ocr_tokens(text)


def _sort_ocr_reading_order(
    items: list[tuple[float, float, float, str]],
    img_w: float,
) -> list[tuple[float, float, float, str]]:
    """支持单栏与双栏扫描页的阅读顺序排序，防止双栏文字左右错行拼接。"""
    if len(items) < 4 or img_w <= 100:
        return sorted(items, key=lambda t: (round(t[0] / 16) * 16, t[1]))
    mid = img_w * 0.5
    left = [it for it in items if it[2] <= mid + img_w * 0.04]
    right = [it for it in items if it[1] >= mid - img_w * 0.04 and it not in left]
    spanning = [it for it in items if it not in left and it not in right]
    # 若左右两栏各有至少 2 个独立文本块，且横跨中线的块很少（例如仅顶部大标题），按“页眉横跨 -> 左栏 -> 右栏”排序
    if len(left) >= 2 and len(right) >= 2 and len(spanning) <= max(2, len(items) // 5):
        top_y = min(min(it[0] for it in left), min(it[0] for it in right))
        header = sorted([it for it in spanning if it[0] <= top_y + 24], key=lambda t: (round(t[0] / 16) * 16, t[1]))
        footer = sorted([it for it in spanning if it[0] > top_y + 24], key=lambda t: (round(t[0] / 16) * 16, t[1]))
        left_sorted = sorted(left, key=lambda t: (round(t[0] / 16) * 16, t[1]))
        right_sorted = sorted(right, key=lambda t: (round(t[0] / 16) * 16, t[1]))
        return header + left_sorted + right_sorted + footer
    return sorted(items, key=lambda t: (round(t[0] / 16) * 16, t[1]))


def ocr_pdf_page(page: Any, *, scale: float = 2.0, max_side_px: int = 2400) -> str:
    """渲染 PDF 页为图像后在本机识别（按最长边限幅防超大图纸 OOM）。不调用外部 OCR 接口。"""
    import pymupdf

    rect = getattr(page, "rect", None)
    eff_scale = float(scale)
    if rect is not None:
        longest = max(float(rect.width or 0), float(rect.height or 0), 1.0)
        if longest * eff_scale > max_side_px:
            eff_scale = max(0.25, max_side_px / longest)
    matrix = pymupdf.Matrix(eff_scale, eff_scale)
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
    """把被 OCR 拆成单字的 QAI-XXXX 标记粘成连续码，不误伤普通英文句子。"""
    if not text:
        return ""

    def glue(match: re.Match[str]) -> str:
        raw_m = match.group(0)
        trail = raw_m[len(raw_m.rstrip()):]
        compact = re.sub(r"[^A-Za-z0-9-]", "", raw_m)
        compact = re.sub(r"-{2,}", "-", compact)
        return (compact.upper() + trail) if compact.upper().startswith("QAI-") else raw_m

    text = re.sub(r"Q\s*A\s*I\s*-\s*(?:[A-Za-z0-9]\s*){2,24}(?:-\s*(?:[A-Za-z0-9]\s*){1,16})*", glue, text, flags=re.I)
    return text


def _glue_ocr_tokens(text: str) -> str:
    """把 OCR 拆开的 QAI- 标记和多余空格粘回去。"""
    if not text:
        return ""
    text = text.replace("唯—", "唯一")
    return compact_qai_codes(text)
