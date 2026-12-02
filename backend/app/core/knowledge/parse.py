"""本地解析知识文档：Markdown/文本与 PDF（复杂版面、表格、图）。

不把工厂文档或页面图像发到外部视觉/解析接口。
扫描或低文本页使用本机 RapidOCR（中文+英文）识别并写入正文与索引；
已有可靠数字文本层的页面不会被较差的 OCR 覆盖。
"""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 100
MIN_FIGURE_SIDE = 60
LOW_TEXT_CHARS = 40
PAGE_PREVIEW_SCALE = 1.35
PAGE_JPEG_QUALITY = 80
ALLOWED_TEXT_EXT = {".md", ".markdown", ".txt"}
ALLOWED_EXT = ALLOWED_TEXT_EXT | {".pdf"}
CAPTION_RE = re.compile(r"^(图|表|图表|Fig\.?|Figure|Table)\s*[\d一二三四五六七八九十]+", re.I)
HEADER_FOOTER_RE = re.compile(r"(第\s*\d+\s*页|共\s*\d+\s*页|page\s*\d+)", re.I)

_OCR_ENGINE_CACHE: str | None | bool = False  # False=unset, None=unavailable, str=name


def normalize_extracted_text(text: str) -> str:
    """NFKC 统一兼容汉字、不间断空格等，便于检索。"""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u00a0", " ").replace("\u3000", " ")
    # 版面或 OCR 偶发把连续英文/数字标记从中间拆开
    from app.core.knowledge.ocr import compact_qai_codes
    text = compact_qai_codes(text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def sniff_kind(filename: str, content: bytes) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext == ".pdf" or (content or b"").startswith(b"%PDF"):
        return "pdf"
    if ext == ".txt":
        return "text"
    return "markdown"


def ocr_engine_name() -> str | None:
    """本机可用的 OCR 引擎名（RapidOCR）。"""
    try:
        from app.core.knowledge.ocr import ocr_engine_name as _name
        return _name()
    except Exception:
        return None


@dataclass
class ParseResult:
    media_kind: str
    mime_type: str
    content_md: str
    title_hint: str = ""
    page_count: int = 0
    parse_status: str = "ok"
    has_tables: bool = False
    has_figures: bool = False
    pages: list[dict[str, Any]] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    figures: list[dict[str, Any]] = field(default_factory=list)
    ocr_used: bool = False
    ocr_available: bool = False
    ocr_skipped_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    def manifest(self) -> dict[str, Any]:
        data = asdict(self)
        return data


def parse_text_bytes(filename: str, content: bytes) -> ParseResult:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("文件必须是 UTF-8 文本") from exc
    if not text.strip():
        raise ValueError("文件内容不能为空")
    kind = sniff_kind(filename, content)
    mime = "text/plain" if kind == "text" else "text/markdown"
    title = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#"):
            title = re.sub(r"^#+\s*", "", line).strip()
            break
        if line:
            title = line[:80]
            break
    return ParseResult(
        media_kind=kind,
        mime_type=mime,
        content_md=text,
        title_hint=title,
        page_count=0,
        parse_status="ok",
    )


def parse_pdf_to_dir(content: bytes, dest: Path, *, original_name: str = "original.pdf") -> ParseResult:
    """解析 PDF，把原文、正文、页预览与图写入 dest。失败抛 ValueError。"""
    try:
        import pymupdf
    except ImportError as exc:
        raise ValueError("服务未安装 PDF 解析组件（PyMuPDF）") from exc

    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    original = dest / "original.pdf"
    original.write_bytes(content)

    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:
        original.unlink(missing_ok=True)
        raise ValueError("无法打开该 PDF，文件可能已损坏") from exc

    try:
        if doc.is_encrypted and getattr(doc, "needs_pass", False):
            # 仅设权限限制（空用户密码）的工厂受保护 SOP 允许自动解锁只读解析；真正设打开密码的加密文件明确拒绝
            if not doc.authenticate(""):
                original.unlink(missing_ok=True)
                raise ValueError("该 PDF 已加密，无法解析")
        page_count = int(doc.page_count or 0)
        if page_count < 1:
            original.unlink(missing_ok=True)
            raise ValueError("PDF 没有有效页面")
        if page_count > MAX_PDF_PAGES:
            original.unlink(missing_ok=True)
            raise ValueError(f"PDF 不能超过 {MAX_PDF_PAGES} 页（当前 {page_count} 页）")

        pages_dir = dest / "pages"
        figures_dir = dest / "figures"
        pages_dir.mkdir(exist_ok=True)
        figures_dir.mkdir(exist_ok=True)

        warnings: list[str] = []
        ocr_name = ocr_engine_name()
        ocr_used = False
        ocr_skipped: list[int] = []

        tables = _extract_tables(doc)
        figures = _extract_figures(doc, figures_dir, tables)
        pages_meta: list[dict[str, Any]] = []
        page_texts: list[str] = []

        md_pages, md_warnings = _markdown_from_pdf(original, dest, figures_dir)
        warnings.extend(md_warnings)

        for i, page in enumerate(doc):
            page_no = i + 1
            raw = normalize_extracted_text(page.get_text("text") or "")
            md_text = normalize_extracted_text(md_pages.get(page_no, "") or "")
            # 复杂双栏/旋转页偶发 pymupdf4llm 漏字：若基础文本层显著长于版面 Markdown，优先保留完整基础文本层
            if md_text and _text_len(raw) > max(LOW_TEXT_CHARS, int(_text_len(md_text) * 2.2)):
                digital = raw
                warnings.append(f"第 {page_no} 页版面引擎漏字，已自动回退完整文本层")
            else:
                digital = md_text or raw
            used_ocr = False
            ocr_text = ""
            if _text_insufficient(digital):
                if ocr_name:
                    ocr_text = normalize_extracted_text(_ocr_page(page))
                    if _text_len(ocr_text) > _text_len(digital):
                        used_ocr = True
                        ocr_used = True
                    else:
                        ocr_skipped.append(page_no)
                        warnings.append(f"第 {page_no} 页文本很少，OCR 未得到可用结果")
                else:
                    ocr_skipped.append(page_no)
                    err = ""
                    try:
                        from app.core.knowledge.ocr import ocr_engine_error
                        err = ocr_engine_error() or ""
                    except Exception:
                        pass
                    warnings.append(
                        "第 {0} 页文本很少，可能是扫描件，但本机中文 OCR 不可用{1}".format(
                            page_no, f"（{err}）" if err else ""
                        )
                    )
            # 有可靠数字文本时保留原文；扫描/低文本页才用 OCR 作为正文
            if used_ocr:
                body = ocr_text
            else:
                body = digital
            preview_name = f"page-{page_no:03d}.jpg"
            preview_path = pages_dir / preview_name
            try:
                _save_page_preview(page, preview_path)
            except Exception as exc:
                warnings.append(f"第 {page_no} 页预览生成失败：{exc}")
                preview_name = ""
            body = _strip_repeating_headers(body, page_no)
            page_texts.append(body)
            pages_meta.append(
                {
                    "index": page_no,
                    "preview": f"pages/{preview_name}" if preview_name else "",
                    "char_count": len(body),
                    "ocr": used_ocr,
                    "low_text": page_no in ocr_skipped and not used_ocr,
                }
            )

        # 若版面 Markdown 漏掉了表格，把 find_tables 的结果补进去
        content_parts: list[str] = []
        used_table_ids: set[str] = set()
        joined_md = "\n\n".join(page_texts)
        for table in tables:
            marker = (table.get("markdown") or "").strip()
            if marker and _table_already_in(joined_md, table):
                used_table_ids.add(table["id"])

        for i, body in enumerate(page_texts):
            page_no = i + 1
            content_parts.append(f"<!-- page: {page_no} -->")
            content_parts.append(f"## 第 {page_no} 页\n")
            content_parts.append(body.strip())
            for table in tables:
                if table["page"] != page_no or table["id"] in used_table_ids:
                    continue
                if _table_already_in(body, table):
                    used_table_ids.add(table["id"])
                    continue
                cap = table.get("caption") or f"表格（第 {page_no} 页）"
                content_parts.append(f"\n### {cap}\n")
                content_parts.append(table["markdown"])
                used_table_ids.add(table["id"])
            for fig in figures:
                if fig["page"] != page_no:
                    continue
                cap = fig.get("caption") or f"图（第 {page_no} 页）"
                rel = fig.get("path") or ""
                content_parts.append(f"\n### {cap}\n")
                content_parts.append(f"![{cap}]({rel})\n")

        content_md = normalize_extracted_text("\n\n".join(p for p in content_parts if p is not None))
        if not content_md:
            raise ValueError("未能从 PDF 中提取到文本、表格或图片")

        title = _title_hint(content_md, original_name)
        status = "ok"
        total_body_chars = sum(int(p.get("char_count") or 0) for p in pages_meta)
        if total_body_chars == 0 and not tables and not figures:
            status = "partial"
            warnings.append("未提取到有效正文、表格或插图，可能是空白页或无法识别的扫描件")
        elif ocr_skipped and not any(p.get("char_count", 0) > LOW_TEXT_CHARS for p in pages_meta):
            status = "partial"
        elif warnings and not content_md:
            status = "partial"

        result = ParseResult(
            media_kind="pdf",
            mime_type="application/pdf",
            content_md=content_md,
            title_hint=title,
            page_count=page_count,
            parse_status=status,
            has_tables=bool(tables) or "|" in content_md,
            has_figures=bool(figures),
            pages=pages_meta,
            tables=tables,
            figures=figures,
            ocr_used=ocr_used,
            ocr_available=bool(ocr_name),
            ocr_skipped_pages=ocr_skipped,
            warnings=warnings,
        )
        (dest / "content.md").write_text(content_md, encoding="utf-8")
        (dest / "manifest.json").write_text(
            json.dumps(result.manifest(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return result
    finally:
        try:
            doc.close()
        except Exception:
            pass


def load_manifest(dest: Path) -> dict[str, Any] | None:
    path = Path(dest) / "manifest.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def rewrite_asset_urls(markdown: str, doc_id: str) -> str:
    """把相对图路径改写成知识库资源 API。"""

    def repl(match: re.Match[str]) -> str:
        alt, url = match.group(1), match.group(2).strip()
        if url.startswith("/api/") or url.startswith("http://") or url.startswith("https://"):
            return match.group(0)
        url = url.lstrip("./")
        if url.startswith("figures/") or url.startswith("pages/"):
            return f"![{alt}](/api/knowledge/documents/{doc_id}/assets/{url})"
        return match.group(0)

    return re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", repl, markdown or "")


def _title_hint(markdown: str, fallback: str) -> str:
    for line in (markdown or "").splitlines():
        line = line.strip()
        if line.startswith("<!--"):
            continue
        if re.match(r"^##?\s+第\s*\d+\s*页", line):
            continue
        if line.startswith("#"):
            return re.sub(r"^#+\s*", "", line).strip() or fallback
        if line:
            return line[:80]
    return Path(fallback).stem


def _markdown_from_pdf(original: Path, dest: Path, figures_dir: Path) -> tuple[dict[int, str], list[str]]:
    warnings: list[str] = []
    pages: dict[int, str] = {}
    try:
        import pymupdf4llm
    except ImportError:
        warnings.append("未安装 pymupdf4llm，已改用基础文本抽取")
        return pages, warnings

    tmp_images = dest / "_layout_images"
    tmp_images.mkdir(exist_ok=True)
    chunks = None
    try:
        pymupdf4llm.use_layout(True)
        chunks = pymupdf4llm.to_markdown(
            str(original),
            write_images=False,
            embed_images=False,
            page_chunks=True,
            page_separators=False,
            header=True,
            footer=True,
            use_ocr=False,
            force_ocr=False,
            image_path=str(tmp_images),
        )
    except Exception as exc:
        warnings.append(f"版面引擎解析失败，改用传统抽取：{exc}")
        try:
            pymupdf4llm.use_layout(False)
            chunks = pymupdf4llm.to_markdown(
                str(original),
                write_images=False,
                page_chunks=True,
                table_strategy="lines",
                table_output="markdown",
                image_path=str(tmp_images),
            )
        except Exception as exc2:
            warnings.append(f"传统 Markdown 抽取也失败：{exc2}")
            chunks = None
    finally:
        shutil.rmtree(tmp_images, ignore_errors=True)

    if not chunks:
        return pages, warnings
    if isinstance(chunks, str):
        pages[1] = normalize_extracted_text(chunks)
        return pages, warnings
    for i, chunk in enumerate(chunks):
        if isinstance(chunk, dict):
            text = chunk.get("text") or ""
        else:
            text = str(chunk)
        pages[i + 1] = normalize_extracted_text(text)
    return pages, warnings


def _extract_tables(doc: Any) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    idx = 0
    for i, page in enumerate(doc):
        found = None
        for strategy in ("lines_strict", "lines"):
            try:
                finder = page.find_tables(strategy=strategy)
            except Exception:
                finder = None
            if finder and getattr(finder, "tables", None):
                found = finder
                break
        if not found:
            continue
        for tab in found.tables:
            try:
                rows = tab.extract() if hasattr(tab, "extract") else None
                md = _matrix_to_markdown(rows) if rows else (tab.to_markdown() or "").strip()
            except Exception:
                md = _matrix_to_markdown(tab.extract() if hasattr(tab, "extract") else [])
            md = normalize_extracted_text(md)
            if not md or md.count("|") < 2:
                continue
            idx += 1
            tid = f"t{idx}"
            caption = _caption_near(page, getattr(tab, "bbox", None), prefer="table") or f"表 {idx}（第 {i + 1} 页）"
            tables.append(
                {
                    "id": tid,
                    "page": i + 1,
                    "markdown": md,
                    "caption": normalize_extracted_text(caption),
                    "bbox": [float(x) for x in (tab.bbox or (0, 0, 0, 0))],
                    "summary": _table_summary(md, caption),
                }
            )
    return tables


def _extract_figures(doc: Any, figures_dir: Path, tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    import pymupdf

    figures: list[dict[str, Any]] = []
    idx = 0
    table_bboxes: dict[int, list[tuple[float, float, float, float]]] = {}
    for t in tables:
        table_bboxes.setdefault(t["page"], []).append(tuple(t.get("bbox") or (0, 0, 0, 0)))

    for i, page in enumerate(doc):
        page_no = i + 1
        seen_xref: set[int] = set()
        try:
            image_list = page.get_images(full=True) or []
        except Exception:
            image_list = []
        for img in image_list:
            xref = int(img[0])
            if xref in seen_xref:
                continue
            seen_xref.add(xref)
            try:
                rects = list(page.get_image_rects(xref) or [])
            except Exception:
                rects = []
            rect = rects[0] if rects else None
            if rect and _overlaps_any(tuple(rect), table_bboxes.get(page_no) or []):
                continue
            try:
                pix = pymupdf.Pixmap(doc, xref)
                if pix.colorspace is None:
                    # 跳过透明蒙版 / 模板掩码图，避免 Pixmap(csRGB) 崩溃
                    continue
                if pix.n >= 5 or (pix.alpha and pix.n > 3) or pix.colorspace.n not in {1, 3}:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                if pix.width < MIN_FIGURE_SIDE or pix.height < MIN_FIGURE_SIDE:
                    continue
                idx += 1
                name = f"fig-{idx:03d}.png"
                pix.save(str(figures_dir / name))
            except Exception:
                continue
            caption = _caption_near(page, rect, prefer="figure") or f"图 {idx}（第 {page_no} 页）"
            figures.append(
                {
                    "id": f"f{idx}",
                    "page": page_no,
                    "path": f"figures/{name}",
                    "caption": normalize_extracted_text(caption),
                    "width": int(getattr(pix, "width", 0) or 0),
                    "height": int(getattr(pix, "height", 0) or 0),
                }
            )
    return figures


def _save_page_preview(page: Any, dest: Path, *, max_side_px: int = 1600) -> None:
    import pymupdf

    rect = getattr(page, "rect", None)
    scale = float(PAGE_PREVIEW_SCALE)
    if rect is not None:
        longest = max(float(rect.width or 0), float(rect.height or 0), 1.0)
        if longest * scale > max_side_px:
            scale = max(0.2, max_side_px / longest)
    matrix = pymupdf.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=matrix, alpha=False)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = pix.tobytes("jpeg", jpg_quality=PAGE_JPEG_QUALITY)
        dest.write_bytes(data)
    except TypeError:
        data = pix.tobytes("jpeg")
        dest.write_bytes(data)
    except Exception:
        fallback = dest.with_suffix(".png")
        pix.save(str(fallback))
        if fallback != dest and fallback.is_file():
            # 调用方按 .jpg 引用；若 jpeg 失败则改存 jpg 扩展但内容可能是 png，再试一次 PIL 通道
            dest.write_bytes(fallback.read_bytes())
            fallback.unlink(missing_ok=True)


def _text_len(text: str) -> int:
    return len(re.sub(r"\s+", "", text or ""))


def _text_insufficient(text: str) -> bool:
    """数字文本过少，或几乎没有中文/字母数字时视为不可靠。"""
    compact = re.sub(r"\s+", "", text or "")
    if len(compact) < LOW_TEXT_CHARS:
        return True
    good = sum(1 for ch in compact if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")
    return (good / max(len(compact), 1)) < 0.3


def _ocr_page(page: Any) -> str:
    try:
        from app.core.knowledge.ocr import ocr_pdf_page

        text = ocr_pdf_page(page, scale=2.0)
        if text.strip():
            return text
    except Exception:
        pass
    # 仅作兜底：若本机另装了 Tesseract 插件
    try:
        tp = page.get_textpage_ocr(flags=0, language="chi_sim+eng", dpi=150)
        return page.get_text("text", textpage=tp) or ""
    except Exception:
        return ""


def _caption_near(page: Any, bbox: Any, *, prefer: str) -> str:
    if bbox is None:
        return ""
    try:
        x0, y0, x1, y1 = [float(x) for x in bbox]
    except Exception:
        return ""
    blocks = []
    try:
        for b in page.get_text("blocks") or []:
            if len(b) < 5 or not isinstance(b[4], str):
                continue
            blocks.append((float(b[0]), float(b[1]), float(b[2]), float(b[3]), b[4].strip()))
    except Exception:
        return ""
    # 优先取表格/图正上方或正下方 48pt 内的说明行
    candidates: list[tuple[float, str]] = []
    for bx0, by0, bx1, by1, text in blocks:
        if not text:
            continue
        compact = normalize_extracted_text(text).replace("\n", " ")
        mid_y = (by0 + by1) / 2
        mid_x = (bx0 + bx1) / 2
        if mid_x < x0 - 20 or mid_x > x1 + 20:
            continue
        above = y0 - mid_y
        below = mid_y - y1
        if 0 <= above <= 56:
            candidates.append((above, compact))
        elif 0 <= below <= 64:
            candidates.append((below + 0.1, compact))
    candidates.sort(key=lambda x: x[0])
    for _, text in candidates:
        if prefer == "table" and re.search(r"^(表|表格|Table)", text, re.I):
            return text[:120]
        if prefer == "figure" and re.search(r"^(图|图表|Fig|Figure)", text, re.I):
            return text[:120]
        if CAPTION_RE.search(text):
            return text[:120]
    if candidates and len(candidates[0][1]) <= 80:
        return candidates[0][1][:120]
    return ""


def _table_already_in(body: str, table: dict[str, Any]) -> bool:
    md = (table.get("markdown") or "").strip()
    if md and md in (body or ""):
        return True
    # 用表头+首行关键单元格判断是否已在正文中
    rows = [r.strip() for r in md.splitlines() if r.strip().startswith("|") and "---" not in r]
    if len(rows) >= 2:
        cells = [c.strip() for c in rows[1].strip("|").split("|") if c.strip()]
        if cells and all(c in (body or "") for c in cells[:3]):
            return True
    cap = table.get("caption") or ""
    return bool(cap and cap in (body or "") and "|" in (body or ""))


def _table_summary(md: str, caption: str, limit: int = 180) -> str:
    rows = [r.strip() for r in (md or "").splitlines() if r.strip()]
    brief = caption + " " + " ".join(rows[:4])
    brief = re.sub(r"\s+", " ", brief).strip()
    return brief if len(brief) <= limit else brief[: limit - 1] + "…"


def _matrix_to_markdown(rows: list[Any]) -> str:
    cleaned: list[list[str]] = []
    for row in rows or []:
        cells = [
            normalize_extracted_text(str(c or "")).replace("\n", " ").replace("|", "\\|")
            for c in (row or [])
        ]
        if any(cells):
            cleaned.append(cells)
    if not cleaned:
        return ""
    width = max(len(r) for r in cleaned)
    if width < 1:
        return ""
    cleaned = [r + [""] * (width - len(r)) for r in cleaned]
    header, rest = cleaned[0], cleaned[1:]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    for r in rest:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def _overlaps_any(rect: tuple[float, float, float, float], boxes: list[tuple[float, float, float, float]]) -> bool:
    for box in boxes:
        if _overlap_ratio(rect, box) >= 0.45:
            return True
    return False


def _overlap_ratio(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area = max((ax1 - ax0) * (ay1 - ay0), 1.0)
    return inter / area


def _strip_repeating_headers(text: str, page_no: int) -> str:
    """去掉过于重复的纯页码行；保留一次页眉信息。"""
    lines = (text or "").splitlines()
    kept: list[str] = []
    for line in lines:
        s = line.strip()
        if HEADER_FOOTER_RE.fullmatch(s.replace(" ", "")) or re.fullmatch(r"第\s*\d+\s*页\s*/\s*共\s*\d+\s*页.*", s):
            continue
        kept.append(line)
    return "\n".join(kept).strip()
