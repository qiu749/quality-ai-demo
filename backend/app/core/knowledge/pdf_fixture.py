"""生成带中文、表格和插图的演示 PDF，仅供测试与验收，不含工厂数据。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

DEFAULT_MARKERS = {
    "body": "QAI-KB-PDF-LED-K7M4BODY",
    "table": "QAI-KB-PDF-LED-K7M4TABLE",
    "fig": "QAI-KB-PDF-LED-K7M4FIG",
    "col": "QAI-KB-PDF-LED-K7M4COL",
}

OCR_MARKER = "QAI-KB-OCR-LED-W3P8SCAN"
SEMANTIC_MARKER = "QAI-KB-SEM-LED-H5Q2BOND"
# 正文用词与验收时的语义查询刻意错开，不出现「焊线拉力不够」「该先检查什么」
SEMANTIC_TITLE = "LED 封装金线键合强度不足的排查说明（DEMO）"
SEMANTIC_BODY = (
    "当金线键合强度持续低于规格下限时，应优先核对焊线参数与线材批次，"
    "并对照同一型号的历史拉力分布。不要把一般经验直接写成当前批次的根因。"
    f"文档标记 {SEMANTIC_MARKER}。"
)
SEMANTIC_QUERY = "焊线拉力不够该先检查什么？"


def build_demo_pdf(
    dest: Path,
    *,
    markers: dict[str, str] | None = None,
    title: str = "LED 封装拉力检验标准（DEMO）",
    fontname: str = "china-ss",
) -> Path:
    """写入一份出生型 PDF：中文正文、有线表格、插入图和双栏附录。"""
    import pymupdf

    markers = {**DEFAULT_MARKERS, **(markers or {})}
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

    fig_pix = _make_chart_pixmap(pymupdf, fontname)

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 28), "内部演示文档 DEMO  不是工厂正式工艺", fontname=fontname, fontsize=8, color=(0.4, 0.4, 0.4))
    page.insert_text((50, 58), title, fontname=fontname, fontsize=18)
    page.insert_text((50, 82), f"文档标记 {markers['body']}", fontname=fontname, fontsize=11)
    body = (
        "本页说明拉力测试的规格判定方法。预测力值接近边界时，应对照规格上下限与 SHAP 贡献，"
        "不得把一般经验直接认定为当前批次根因。"
    )
    page.insert_textbox(pymupdf.Rect(50, 100, 545, 160), body, fontname=fontname, fontsize=11)

    table_caption = f"表 1 拉力规格示例 {markers['table']}"
    page.insert_text((50, 175), table_caption, fontname=fontname, fontsize=12)
    rows = [
        ["测试项目", "下限 (gf)", "上限 (gf)", "判定标记"],
        ["金线拉力", "8.0", "20.0", "规格内"],
        ["铝线拉力", "6.5", "18.0", markers["table"]],
        ["推球", "10.0", "25.0", "规格内"],
    ]
    _draw_table(page, origin=(50, 195), col_widths=[130, 110, 110, 140], row_height=24, rows=rows, fontname=fontname)

    img_rect = pymupdf.Rect(90, 330, 470, 560)
    page.insert_image(img_rect, pixmap=fig_pix)
    page.draw_rect(img_rect, color=(0.2, 0.2, 0.2), width=0.5)
    fig_caption = f"图 1 拉力趋势示意图 {markers['fig']}"
    page.insert_text((90, 575), fig_caption, fontname=fontname, fontsize=11)
    page.insert_text((50, 820), "第 1 页 / 共 2 页  不得作为正式工艺", fontname=fontname, fontsize=8, color=(0.4, 0.4, 0.4))

    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((50, 28), "内部演示文档 DEMO  不是工厂正式工艺", fontname=fontname, fontsize=8, color=(0.4, 0.4, 0.4))
    p2.insert_text((50, 60), "附录：排查方向", fontname=fontname, fontsize=16)
    left = "左侧栏：检查配粉是否对齐、点胶与固晶过站是否缺失。若配粉未对齐，优先核对批次与粉单。"
    right = f"右侧栏：对照 SPC 控制限。若实测超出控制限，再查看设备与胶材批次。\n{markers['col']}"
    p2.insert_textbox(pymupdf.Rect(50, 90, 280, 420), left, fontname=fontname, fontsize=11)
    p2.insert_textbox(pymupdf.Rect(310, 90, 545, 420), right, fontname=fontname, fontsize=11)
    p2.insert_text((50, 820), "第 2 页 / 共 2 页  不得作为正式工艺", fontname=fontname, fontsize=8, color=(0.4, 0.4, 0.4))

    doc.save(str(dest), deflate=True, garbage=4)
    doc.close()
    return dest


def _draw_table(page: Any, *, origin: tuple[float, float], col_widths: list[int], row_height: int, rows: list[list[str]], fontname: str) -> None:
    import pymupdf

    x0, y0 = origin
    ncols = len(col_widths)
    nrows = len(rows)
    width = sum(col_widths)
    for r in range(nrows + 1):
        y = y0 + r * row_height
        page.draw_line(pymupdf.Point(x0, y), pymupdf.Point(x0 + width, y), color=(0.1, 0.15, 0.2), width=0.8)
    for c in range(ncols + 1):
        x = x0 + sum(col_widths[:c])
        page.draw_line(pymupdf.Point(x, y0), pymupdf.Point(x, y0 + nrows * row_height), color=(0.1, 0.15, 0.2), width=0.8)
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            x = x0 + sum(col_widths[:c])
            rect = pymupdf.Rect(x, y0 + r * row_height, x + col_widths[c], y0 + (r + 1) * row_height)
            page.insert_textbox(rect + (3, 5, -3, -2), cell, fontname=fontname, fontsize=10, align=1)


def _make_chart_pixmap(pymupdf: Any, fontname: str) -> Any:
    tmp = pymupdf.open()
    fp = tmp.new_page(width=380, height=230)
    fp.draw_rect(pymupdf.Rect(0, 0, 380, 230), color=(0.15, 0.3, 0.5), fill=(0.95, 0.97, 0.99))
    vals = [50, 90, 64, 110]
    labels = ["W1", "W2", "W3", "W4"]
    for i, (val, label) in enumerate(zip(vals, labels)):
        x = 50 + i * 80
        fp.draw_rect(pymupdf.Rect(x, 180 - val, x + 44, 180), color=(0.12, 0.3, 0.55), fill=(0.2, 0.45, 0.75))
        fp.insert_text((x + 8, 198), label, fontname="helv", fontsize=10, color=(0.15, 0.15, 0.2))
    fp.insert_text((16, 22), "拉力趋势（DEMO）", fontname=fontname, fontsize=13, color=(0.1, 0.15, 0.25))
    pix = fp.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
    tmp.close()
    return pix


def build_scanned_pdf(dest: Path, *, marker: str | None = None, title: str = "LED 封装扫描件外观检查（DEMO）") -> Path:
    """把中文文字先画成图再嵌入 PDF，不含可提取文本层，只能靠 OCR 读出标记。"""
    import pymupdf

    marker = marker or OCR_MARKER
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = pymupdf.open()
    page = src.new_page(width=595, height=842)
    fontname = "china-ss"
    page.insert_text((50, 28), "内部演示文档 DEMO  不是工厂正式工艺", fontname=fontname, fontsize=9, color=(0.35, 0.35, 0.35))
    page.insert_text((50, 80), title, fontname=fontname, fontsize=20)
    page.insert_textbox(
        pymupdf.Rect(50, 120, 545, 260),
        "本页为扫描件风格的演示页。外观检查时关注焊点、线弧与胶材残留，记录异常位置。"
        "识别结果仅供参考，不得当作已证实根因。",
        fontname=fontname,
        fontsize=14,
    )
    page.insert_text((50, 280), "唯一标记", fontname=fontname, fontsize=18)
    # 拉丁标记用西文等宽体，避免中文字体把字母拆开导致 OCR 插空格
    page.insert_text((50, 320), marker, fontname="cour", fontsize=16)
    page.insert_textbox(
        pymupdf.Rect(50, 350, 545, 500),
        "若扫描页文字未能进入知识库，说明 OCR 未生效。本夹具用于验收本机中文识别。",
        fontname=fontname,
        fontsize=14,
    )
    page.insert_text((50, 800), "第 1 页  扫描件 DEMO", fontname=fontname, fontsize=9, color=(0.35, 0.35, 0.35))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(2.4, 2.4), alpha=False)
    src.close()

    out = pymupdf.open()
    npage = out.new_page(width=595, height=842)
    npage.insert_image(npage.rect, pixmap=pix)
    out.save(str(dest), deflate=True, garbage=4)
    out.close()

    # 确认可提取文本层没有验收标记
    check = pymupdf.open(str(dest))
    layer = "".join(p.get_text("text") or "" for p in check)
    check.close()
    if marker in layer:
        raise RuntimeError("扫描夹具的文本层不应包含 OCR 标记")
    return dest


def build_semantic_markdown() -> str:
    return f"# {SEMANTIC_TITLE}\n\n{SEMANTIC_BODY}\n"



if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/qai-kb-pdf-led-demo.pdf")
    path = build_demo_pdf(target)
    print(path, path.stat().st_size)
