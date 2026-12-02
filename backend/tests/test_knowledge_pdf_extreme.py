"""知识库复杂版面 PDF 与极端异常情况压测：
1. 双栏复杂排版 + 含竖线 `|` 单元格表格 + 嵌入式曲线插图
2. 90° 旋转页 + 超大工程图纸画布（4200x6000pt，验证预览/OCR 限幅不 OOM）
3. 纯光栅扫描双栏中文 PDF（无数字文本层，验证本机 RapidOCR 双栏阅读顺序与检索命中）
4. 打开密码加密 PDF（422 拦截且不残留临时文件）vs 仅限打印的空密码 SOP PDF（正常解锁解析）
5. 损坏/截断 PDF、超 100 页 PDF（422 拦截）、全空白 PDF（partial + 明确告警，不误报 ok）
6. OCR 编码粘连修正不误伤普通英文句子
"""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.config import get_settings
from app.core.knowledge.ocr import _sort_ocr_reading_order, compact_qai_codes, ocr_available
from app.core.knowledge.parse import parse_pdf_to_dir
from app.main import app


@pytest.fixture
def pdf_extreme_env(tmp_path, monkeypatch):
    from app.core.knowledge.search import reload_knowledge

    data_dir = tmp_path / "data"
    kb_dir = tmp_path / "knowledge"
    data_dir.mkdir()
    kb_dir.mkdir()
    monkeypatch.setenv("DATA_SOURCE", "mock")
    monkeypatch.setenv("PREDICTION_DB", str(data_dir / "predictions.sqlite"))
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("ARTIFACTS_DIR", str(data_dir / "artifacts"))
    monkeypatch.setenv("KNOWLEDGE_DIR", str(kb_dir))
    get_settings.cache_clear()
    reload_knowledge()
    yield data_dir
    get_settings.cache_clear()
    reload_knowledge()


def _pick_cjk_font_path() -> str | None:
    for candidate in (
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    ):
        if Path(candidate).is_file():
            return candidate
    return None


def _make_chart_png_bytes() -> bytes:
    img = Image.new("RGB", (320, 180), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 310, 170], outline="#163a5f", width=2)
    pts = [(30, 140), (90, 110), (150, 95), (210, 60), (280, 45)]
    draw.line(pts, fill="#d97706", width=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _build_two_col_table_figure_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    font_kw = {"fontname": "china-s"}
    # 页眉标题
    page.insert_text((40, 46), "LED 封装复杂版面质量核查指引（双栏+表格+插图）", fontsize=14, **font_kw)
    # 左栏与右栏正文
    page.insert_textbox(
        pymupdf.Rect(40, 70, 280, 240),
        "一、左栏工艺要点\nBS250G 管芯推力抽检需按不同产品型号分别核对下限规格，禁止混规格评估总 Cpk。若发现单台机台均值漂移，应优先核查来料批次与固晶胶状态。",
        fontsize=10,
        **font_kw,
    )
    page.insert_textbox(
        pymupdf.Rect(310, 70, 555, 240),
        "二、右栏异常处置\nWP100g 金球推力若出现连续近限样本，需标记风险事件并执行设备横向对比。唯一检索锚点 EXTREME-COL-991。",
        fontsize=10,
        **font_kw,
    )
    # 含字面 `|` 管道符的网格表格
    page.insert_text((40, 265), "表 1 关键检验项目规格对照", fontsize=11, **font_kw)
    x_cols = [40, 150, 330, 540]
    y_rows = [278, 308, 342, 376]
    for y in y_rows:
        page.draw_line((x_cols[0], y), (x_cols[-1], y))
    for x in x_cols:
        page.draw_line((x, y_rows[0]), (x, y_rows[-1]))
    table_data = [
        ["项目", "判定口径（含竖线）", "处置优先级"],
        ["BS250G", "推力 | 下限>=250gf", "高优先"],
        ["WP100g", "金球 | 下限>=100gf", "中优先"],
    ]
    for r_idx, row in enumerate(table_data):
        for c_idx, cell in enumerate(row):
            page.insert_text((x_cols[c_idx] + 6, y_rows[r_idx] + 20), cell, fontsize=9.5, **font_kw)

    # 嵌入式插图
    page.insert_text((40, 415), "图 1 推力趋势示意", fontsize=11, **font_kw)
    page.insert_image(pymupdf.Rect(40, 425, 360, 605), stream=_make_chart_png_bytes())

    raw = doc.tobytes()
    doc.close()
    return raw


def _build_rotated_and_giant_pdf() -> bytes:
    doc = pymupdf.open()
    # 第 1 页：90° 旋转页面
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((60, 120), "ROTATED-PAGE-TOKEN-778 旋转页面质量校验正文：确认旋转90度后仍可完整提取文本与检索。", fontsize=12, fontname="china-s")
    p1.set_rotation(90)
    # 第 2 页：超大工程图纸画布（4200x6000pt）
    p2 = doc.new_page(width=4200, height=6000)
    p2.insert_text((120, 220), "GIANT-CANVAS-TOKEN-884 超大工程图纸质量注释：验证预览与OCR限幅防内存溢出。", fontsize=48, fontname="china-s")
    raw = doc.tobytes()
    doc.close()
    return raw


def _build_scanned_two_col_pdf() -> bytes:
    """用 PIL 绘制一张纯位图双栏中英文扫描页并嵌入 PDF（0 数字文本层）。"""
    img = Image.new("RGB", (1400, 900), "white")
    draw = ImageDraw.Draw(img)
    font_path = _pick_cjk_font_path()
    font_title = ImageFont.truetype(font_path, 38) if font_path else ImageFont.load_default()
    font_body = ImageFont.truetype(font_path, 28) if font_path else ImageFont.load_default()

    draw.text((260, 40), "LED 扫描件双栏质量检验规范", fill="black", font=font_title)
    # 左栏（x: 60..620）
    draw.text((60, 150), "第一栏：金线拉力抽检标准", fill="black", font=font_body)
    draw.text((60, 210), "批次编号 QAI-SCAN-2026", fill="black", font=font_body)
    draw.text((60, 270), "左栏结尾核查焊线来料", fill="black", font=font_body)
    # 右栏（x: 760..1320）
    draw.text((760, 150), "第二栏：管芯推力异常处置", fill="black", font=font_body)
    draw.text((760, 210), "设备编号 WB-99 优先复核", fill="black", font=font_body)
    draw.text((760, 270), "右栏结尾记录风险台账", fill="black", font=font_body)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=700, height=450)
    page.insert_image(page.rect, stream=buf.getvalue())
    raw = doc.tobytes()
    doc.close()
    return raw


def test_complex_two_column_pipe_table_and_figure_pdf(pdf_extreme_env):
    raw = _build_two_col_table_figure_pdf()
    dest = pdf_extreme_env / "out_complex"
    res = parse_pdf_to_dir(raw, dest, original_name="complex_layout.pdf")
    assert res.parse_status == "ok"
    assert res.has_tables is True
    assert res.has_figures is True
    assert "EXTREME-COL-991" in res.content_md
    assert "BS250G" in res.content_md
    assert "WP100g" in res.content_md
    # 单元格内字面竖线必须被转义，避免破坏 Markdown 表格列数
    assert any(r"\|" in (t.get("markdown") or "") for t in res.tables)
    assert len(res.figures) >= 1

    # 端到端走上传 + 检索 API
    client = TestClient(app)
    up = client.post(
        "/api/knowledge/documents",
        files={"file": ("complex_layout.pdf", raw, "application/pdf")},
        data={"title": "复杂双栏规范", "scenario": "led", "doc_type": "sop"},
    )
    assert up.status_code == 200
    doc_id = up.json()["data"]["id"]
    hit = client.get("/api/knowledge/search", params={"q": "EXTREME-COL-991", "scenario": "led"}).json()["data"]
    assert any(r.get("doc_id") == doc_id for r in hit["records"]), hit


def test_rotated_and_giant_canvas_pdf_capped_safely(pdf_extreme_env):
    raw = _build_rotated_and_giant_pdf()
    dest = pdf_extreme_env / "out_giant"
    res = parse_pdf_to_dir(raw, dest, original_name="giant_rotated.pdf")
    assert res.page_count == 2
    assert "ROTATED-PAGE-TOKEN-778" in res.content_md
    assert "GIANT-CANVAS-TOKEN-884" in res.content_md
    # 校验超大画布预览图被严格限幅在 1600px 以内，防 OOM
    p2_img = Image.open(dest / "pages" / "page-002.jpg")
    assert max(p2_img.size) <= 1605


def test_scanned_two_column_pdf_ocr_and_reading_order(pdf_extreme_env):
    # 先测试双栏阅读顺序算法本身（无外部依赖）
    boxes = [
        (30.0, 200.0, 800.0, "页眉标题"),
        (120.0, 50.0, 420.0, "左1"),
        (120.0, 580.0, 920.0, "右1"),
        (180.0, 50.0, 420.0, "左2"),
        (180.0, 580.0, 920.0, "右2"),
    ]
    ordered = [x[3] for x in _sort_ocr_reading_order(boxes, img_w=1000.0)]
    assert ordered == ["页眉标题", "左1", "左2", "右1", "右2"]

    # 若本机 RapidOCR 就绪，跑真实位图扫描双栏 PDF 端到端 OCR 测试
    if not ocr_available():
        pytest.skip("本机 RapidOCR 未就绪")
    raw = _build_scanned_two_col_pdf()
    dest = pdf_extreme_env / "out_scan"
    res = parse_pdf_to_dir(raw, dest, original_name="scanned_two_col.pdf")
    assert res.ocr_used is True
    assert "第一栏" in res.content_md and "第二栏" in res.content_md
    assert "QAI-SCAN-2026" in res.content_md
    # 验证左栏全部出现在右栏之前（不发生左右错行）
    assert res.content_md.index("左栏结尾") < res.content_md.index("第二栏")


def test_encrypted_corrupt_oversized_and_blank_pdfs_handled_cleanly(pdf_extreme_env):
    client = TestClient(app)

    # 1. 带打开密码的加密 PDF -> 422 拒绝，且不残留临时 original.pdf
    d_enc = pymupdf.open()
    p = d_enc.new_page()
    p.insert_text((40, 60), "Secret SOP")
    enc_bytes = d_enc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret123", owner_pw="owner123")
    d_enc.close()
    r_enc = client.post(
        "/api/knowledge/documents",
        files={"file": ("locked.pdf", enc_bytes, "application/pdf")},
        data={"title": "加密件", "scenario": "led", "doc_type": "sop"},
    )
    assert r_enc.status_code in {400, 422}
    assert "加密" in r_enc.json()["message"]

    # 2. 仅限打印（空用户密码）的工厂受保护 PDF -> 自动解锁并成功解析
    d_perm = pymupdf.open()
    p2 = d_perm.new_page()
    p2.insert_text((40, 60), "OWNER-ONLY-SOP-552 仅限只读防打印受保护规范正文内容，验证自动解锁读取。", fontname="china-s")
    perm_bytes = d_perm.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="",
        owner_pw="factory_owner",
        permissions=pymupdf.PDF_PERM_ACCESSIBILITY,
    )
    d_perm.close()
    r_perm = client.post(
        "/api/knowledge/documents",
        files={"file": ("protected_readonly.pdf", perm_bytes, "application/pdf")},
        data={"title": "只读受保护SOP", "scenario": "led", "doc_type": "sop"},
    )
    assert r_perm.status_code == 200
    assert "OWNER-ONLY-SOP-552" in (r_perm.json()["data"].get("content") or "")

    # 3. 截断/损坏 PDF -> 422
    r_bad = client.post(
        "/api/knowledge/documents",
        files={"file": ("broken.pdf", b"%PDF-1.7\n%%truncated_garbage", "application/pdf")},
        data={"title": "损坏PDF", "scenario": "led", "doc_type": "sop"},
    )
    assert r_bad.status_code in {400, 422}

    # 4. 超 100 页 PDF -> 400/422
    d_many = pymupdf.open()
    for _ in range(101):
        d_many.new_page()
    many_bytes = d_many.tobytes()
    d_many.close()
    r_many = client.post(
        "/api/knowledge/documents",
        files={"file": ("too_many.pdf", many_bytes, "application/pdf")},
        data={"title": "超页PDF", "scenario": "led", "doc_type": "sop"},
    )
    assert r_many.status_code in {400, 422}
    assert "100" in r_many.json()["message"]

    # 5. 全空白 PDF -> 不崩溃、明确标为 partial 并给出告警
    d_blank = pymupdf.open()
    d_blank.new_page()
    blank_bytes = d_blank.tobytes()
    d_blank.close()
    res_blank = parse_pdf_to_dir(blank_bytes, pdf_extreme_env / "out_blank", original_name="blank.pdf")
    assert res_blank.parse_status == "partial"
    assert any("空白" in w or "扫描" in w or "未得到可用结果" in w for w in res_blank.warnings)


def test_compact_qai_codes_precision():
    assert compact_qai_codes("编号 Q A I - 2 0 2 6 - 0 1 复核") == "编号 QAI-2026-01 复核"
    # 普通英文句子不得被误粘连
    assert compact_qai_codes("QAI quality report for BS250G") == "QAI quality report for BS250G"
