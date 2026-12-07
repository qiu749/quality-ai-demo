"""生成精简干货版 8 页《产线 AI 质量助理 · 实景功能说明》汇报 PPT
（去废话、去重复页、内嵌 7 张真实系统界面截图 + 可编辑图表表格与演讲备注）。
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

NAVY = RGBColor(0x0F, 0x29, 0x42)
NAVY_MID = RGBColor(0x18, 0x3E, 0x64)
BLUE = RGBColor(0x25, 0x63, 0xEB)
CYAN = RGBColor(0x7D, 0xD3, 0xFC)
GREEN = RGBColor(0x0F, 0x76, 0x6E)
AMBER = RGBColor(0xB4, 0x53, 0x09)
RED = RGBColor(0xDC, 0x26, 0x26)
INK = RGBColor(0x1E, 0x29, 0x3B)
MUTED = RGBColor(0x64, 0x74, 0x8B)
LINE = RGBColor(0xE2, 0xE8, 0xF0)
BORDER_UI = RGBColor(0xCB, 0xD5, 0xE1)
BG = RGBColor(0xF8, 0xFA, 0xFC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT_ZH = "Microsoft YaHei"
SHOTS_DIR = Path(__file__).resolve().parent / "screenshots"
TOTAL_PAGES = 8


def _set_bg(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_rect(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    *,
    fill: RGBColor,
    line: RGBColor | None = None,
    line_pt: float = 1.0,
    rounded: bool = True,
):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    sh = slide.shapes.add_shape(shape_type, Inches(left), Inches(top), Inches(width), Inches(height))
    if rounded:
        sh.adjustments[0] = 0.04
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    if line is not None:
        sh.line.color.rgb = line
        sh.line.width = Pt(line_pt)
    else:
        sh.line.fill.background()
    return sh


def _add_text(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    *,
    size: float = 13.5,
    bold: bool = False,
    color: RGBColor = INK,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    space_after: float = 4.0,
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = tf.margin_right = Pt(2)
    tf.margin_top = tf.margin_bottom = Pt(2)
    for idx, line in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        run = p.add_run()
        run.text = line
        run.font.name = FONT_ZH
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return tb


def _add_ui_shot(
    slide,
    filename: str,
    left: float,
    top: float,
    max_w: float,
    max_h: float,
    *,
    bar_label: str = "",
) -> tuple[float, float]:
    src = SHOTS_DIR / filename
    bar_h = 0.27 if bar_label else 0.0
    pad = 0.04
    avail_w = max_w - pad * 2
    avail_h = max_h - bar_h - pad * 2

    with Image.open(src) as im:
        im = im.convert("RGB")
        aspect = im.width / im.height
        if avail_w / avail_h > aspect:
            pic_h = avail_h
            pic_w = pic_h * aspect
        else:
            pic_w = avail_w
            pic_h = pic_w / aspect
        if im.width > 1600:
            im = im.resize((1600, int(im.height * (1600 / im.width))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        buf.seek(0)

    box_w = pic_w + pad * 2
    box_h = pic_h + bar_h + pad * 2
    _add_rect(slide, left, top, box_w, box_h, fill=WHITE, line=BORDER_UI, line_pt=1.2, rounded=False)
    if bar_label:
        _add_rect(slide, left, top, box_w, bar_h, fill=RGBColor(0xF1, 0xF5, 0xF9), line=BORDER_UI, line_pt=0.7, rounded=False)
        _add_text(
            slide, left + 0.12, top + 0.03, box_w - 0.24, 0.22, bar_label, size=9.2, bold=True, color=NAVY, space_after=0
        )

    slide.shapes.add_picture(buf, Inches(left + pad), Inches(top + bar_h + pad), width=Inches(pic_w), height=Inches(pic_h))
    return box_w, box_h


def _add_header(slide, page_no: int, title: str, subtitle: str = "") -> None:
    _set_bg(slide, BG)
    _add_rect(slide, 0, 0, 13.333, 0.08, fill=NAVY, rounded=False)
    _add_text(slide, 0.65, 0.34, 12.0, 0.48, title, size=23, bold=True, color=NAVY)
    if subtitle:
        _add_text(slide, 0.65, 0.86, 12.0, 0.32, subtitle, size=12, color=MUTED)
    _add_text(slide, 0.65, 7.1, 8.0, 0.26, "产线 AI 质量助理 · 实景功能说明", size=9.2, color=MUTED)
    _add_text(slide, 11.8, 7.1, 0.9, 0.26, f"{page_no:02d} / {TOTAL_PAGES:02d}", size=9.2, bold=True, color=MUTED, align=PP_ALIGN.RIGHT)


def _add_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def _style_cell(cell, text: str, *, size: float = 12, bold: bool = False, color: RGBColor = INK, bg: RGBColor | None = None):
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    if bg is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = bg
    tf = cell.text_frame
    tf.word_wrap = True
    tf.margin_left = Pt(9)
    tf.margin_right = Pt(9)
    tf.margin_top = Pt(5)
    tf.margin_bottom = Pt(5)
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.name = FONT_ZH
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def build_deck(out_path: Path) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # =========================================================================
    # Slide 1: Cover
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    _set_bg(s1, NAVY)
    _add_rect(s1, 0, 0, 0.2, 7.5, fill=BLUE, rounded=False)
    _add_text(s1, 0.8, 1.1, 11.5, 0.85, "产线 AI 质量助理", size=40, bold=True, color=WHITE)
    _add_text(
        s1,
        0.8,
        2.15,
        11.2,
        1.1,
        "连接现有质检数据的网页工具，直接解决 3 件事：\n① 提前标出快不合格的机台   ② 30 秒自动查原因写报告   ③ 定时把异常推到工作群",
        size=17,
        color=RGBColor(0xE2, 0xEE, 0xFA),
        space_after=8,
    )

    kpis = [
        ("提前 1–3 天", "出次品前标记下漂与波动机台", RGBColor(0x6E, 0xE7, 0xB7)),
        ("1 小时 → 30 秒", "自动拉同款机台对比并出步骤", CYAN),
        ("89.1% / 91.2%", "5,500 条真实历史记录盲测准度", RGBColor(0x6E, 0xE7, 0xB7)),
        ("0 元硬件", "内网部署、只读数据、不停产", CYAN),
    ]
    for i, (val, desc, col) in enumerate(kpis):
        x = 0.8 + i * 2.98
        _add_rect(s1, x, 3.9, 2.78, 1.65, fill=NAVY_MID, line=RGBColor(0x33, 0x5E, 0x8A))
        _add_text(s1, x + 0.18, 4.14, 2.42, 0.5, val, size=24, bold=True, color=col)
        _add_text(s1, x + 0.18, 4.78, 2.42, 0.65, desc, size=12, color=RGBColor(0xD8, 0xE6, 0xF5))

    _add_text(s1, 0.8, 6.72, 11.5, 0.3, "共 8 页：效率与实测（P2） · 7 张系统真实界面（P3–P6） · 权限与岗位用法（P7） · 2 周试跑计划（P8）", size=11, color=RGBColor(0x94, 0xB0, 0xCC))
    _add_notes(s1, "10 秒开场：讲清这个工具干哪 3 件事，接下来直接看实测数据和真实系统界面。")

    # =========================================================================
    # Slide 2: Time Comparison + 5,500-Record Backtest
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    _add_header(s2, 2, "效率对比与 5,500 条真实记录回测", "左：日常耗时变化（按 1 个车间测算）｜右：挡住后几天真实结果做的历史盲测")

    tbl = s2.shapes.add_table(5, 3, Inches(0.65), Inches(1.55), Inches(6.05), Inches(3.85)).table
    tbl.columns[0].width = Inches(2.15)
    tbl.columns[1].width = Inches(1.95)
    tbl.columns[2].width = Inches(1.95)
    for c, h in enumerate(["工作项", "现在耗时", "上线后"]):
        _style_cell(tbl.cell(0, c), h, size=12.5, bold=True, color=WHITE, bg=NAVY)
    rows2 = [
        ["早班全车间巡查", "40 分钟翻报表", "3 分钟看群提醒"],
        ["查 1 台异常机台", "30–60 分钟导表对比", "30 秒出对比报告"],
        ["写异常报告初稿", "2–4 小时手工整理", "5 分钟一键生成"],
        ["发现异常时机", "测出不合格之后", "提前 1–3 天预警"],
    ]
    for r_i, rv in enumerate(rows2, 1):
        bg = WHITE if r_i % 2 == 1 else BG
        for c, val in enumerate(rv):
            _style_cell(tbl.cell(r_i, c), val, size=12, bold=(c in (0, 2)), color=GREEN if c == 2 else INK, bg=bg)

    _add_rect(s2, 0.65, 5.65, 6.05, 1.15, fill=WHITE, line=LINE)
    _add_text(
        s2,
        0.85,
        5.8,
        5.65,
        0.88,
        "核心回测说明（5,500 条历史抽检数据）：\n"
        "• 工序一 89.1%：报 10 次高风险，约 9 次后续确实偏低\n"
        "• 工序二 91.2%：10 次有 9 次预测贴近实测  ｜  工序三 91 分：换新产品后排险得分",
        size=11.4,
        color=INK,
        space_after=3,
    )

    _add_rect(s2, 6.95, 1.55, 5.73, 5.25, fill=WHITE, line=LINE)
    chart_data = CategoryChartData()
    chart_data.categories = ["工序一\n预警准度", "工序二\n数值贴近率", "工序三\n风险排序分"]
    chart_data.add_series("历史盲测 (%)", (89.1, 91.2, 91.0))
    ch_shape = s2.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(7.15), Inches(1.75), Inches(5.33), Inches(4.85), chart_data
    )
    ch = ch_shape.chart
    ch.has_legend = False
    ch.value_axis.maximum_scale = 100.0
    ch.value_axis.minimum_scale = 0.0
    ch.category_axis.tick_labels.font.name = FONT_ZH
    ch.category_axis.tick_labels.font.size = Pt(11.5)
    ser = ch.series[0]
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = BLUE
    ser.has_data_labels = True
    ser.data_labels.font.size = Pt(12)
    ser.data_labels.font.bold = True
    ser.data_labels.number_format = '0.0"%"'
    _add_notes(s2, "一页看清两个核心问题：能省多少时间、历史真实数据测出来准不准。")

    # =========================================================================
    # Slide 3: REAL UI 01 — Forecast Workbench (01_workbench.png)
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, 3, "界面 01｜预测预警工作台（顶栏「ML 预测预警」）", "全车间 125 台次按风险排序，顶部自带近 7/30 天效果账本")

    _add_ui_shot(
        s3,
        "01_workbench.png",
        left=0.65,
        top=1.45,
        max_w=7.75,
        max_h=5.42,
        bar_label="实际界面 · 预测预警工作台（效果账本 + 实时机台榜 + 一键 8D 初稿）",
    )

    wb_pts = [
        ("顶部 · 效果账本", GREEN, "切近 7/30 天看：核查次数、真异常占比、自动巡检省算力次数、每周自动更新状态。"),
        ("列表 · 风险排序", RED, "125 台次按风险分置顶，标出当前值、下一次预测值、合格底线及波动放大倍数，支持搜机台号/型号。"),
        ("右侧 · 3 个操作按钮", BLUE, "• AI 排查：30 秒生成单机对比报告\n• 现场核查：标真异常 / 误报 / 已处置\n• 生成 8D 初稿：确认真异常后 5 分钟成稿。"),
    ]
    for idx, (nt, nc, nd) in enumerate(wb_pts):
        y = 1.45 + idx * 1.84
        h = 1.68 if idx < 2 else 1.74
        _add_rect(s3, 8.6, y, 4.08, h, fill=WHITE, line=LINE)
        _add_rect(s3, 8.6, y, 0.1, h, fill=nc, rounded=False)
        _add_text(s3, 8.82, y + 0.12, 3.74, 0.3, nt, size=12.8, bold=True, color=nc, space_after=2)
        _add_text(s3, 8.82, y + 0.48, 3.74, h - 0.56, nd, size=11.4, color=INK, space_after=3)
    _add_notes(s3, "指着实景图讲 3 个区域：顶部看账本、中间看排第一的高风险机台、最右侧直接点 3 个按钮。")

    # =========================================================================
    # Slide 4: REAL UI 02 — Smart Analysis Report (02_report.png)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    _add_header(s4, 4, "界面 02｜智能分析与真实排查案例（首页）", "点「AI 排查」或直接打字提问，30 秒输出对比报告")

    _add_rect(s4, 0.65, 1.45, 4.65, 5.42, fill=WHITE, line=LINE)
    rep_pts = [
        ("案例背景（G02022474）", RED, "抽检报表全部显示“合格”，但系统检出其近期波动放大 2.3 倍、逼近 38g 底线。"),
        ("系统 30 秒输出内容", BLUE, "• 顶部 6 张核心指标卡（风险分、实测、预测、底线）\n• 蓝框直接定性：单机退化还是批次共性\n• 同款产品 3 台机对比表（另 2 台平稳，排除原材料问题）\n• 具体排查步骤与复测建议"),
        ("后续操作", GREEN, "右上角一键导出文档或打印 PDF；底部可继续追问受影响批次。"),
    ]
    y_cur = 1.62
    heights = (1.35, 2.38, 1.18)
    for (rt, rc, rd), rh in zip(rep_pts, heights):
        _add_rect(s4, 0.85, y_cur, 4.25, rh, fill=BG, line=LINE)
        _add_rect(s4, 0.85, y_cur, 0.09, rh, fill=rc, rounded=False)
        _add_text(s4, 1.05, y_cur + 0.1, 3.95, 0.28, rt, size=12.2, bold=True, color=rc, space_after=2)
        _add_text(s4, 1.05, y_cur + 0.42, 3.95, rh - 0.48, rd, size=11.2, color=INK, space_after=2.5)
        y_cur += rh + 0.16

    _add_ui_shot(
        s4,
        "02_report.png",
        left=5.52,
        top=1.45,
        max_w=7.16,
        max_h=5.42,
        bar_label="实际界面 · 智能分析自动生成的 G02022474 单机排查报告",
    )
    _add_notes(s4, "真实案例：抽检全合格时提前发现 G02022474 波动放大 2.3 倍，通过同款 3 台机对比排除原材料问题。")

    # =========================================================================
    # Slide 5: REAL UI 03 & 04 — Schedules & Risk Ledger
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, 5, "界面 03 & 04｜自动巡检与风险事件台账", "定时自动扫描推送到工作群，发现的风险统一归档跟踪")

    # Left: Schedules
    _add_rect(s5, 0.65, 1.45, 5.88, 5.42, fill=WHITE, line=LINE)
    _add_rect(s5, 0.65, 1.45, 5.88, 0.42, fill=GREEN, rounded=False)
    _add_text(s5, 0.84, 1.52, 5.5, 0.28, "模块 03 · 自动巡检（定时扫描 + 群推送）", size=12.8, bold=True, color=WHITE)
    _add_ui_shot(s5, "03_schedules.png", left=0.81, top=1.97, max_w=5.56, max_h=3.5, bar_label="实际界面 · 自动巡检")
    _add_text(
        s5,
        0.84,
        5.58,
        5.5,
        1.2,
        "• 按天（如早 08:00）、周或小时自动扫描全车间。\n"
        "• 开启「雷达触发」：无高风险不发消息；检出高风险直推企微/钉钉/飞书群。",
        size=11.4,
        color=INK,
        space_after=4,
    )

    # Right: Risks
    _add_rect(s5, 6.8, 1.45, 5.88, 5.42, fill=WHITE, line=LINE)
    _add_rect(s5, 6.8, 1.45, 5.88, 0.42, fill=AMBER, rounded=False)
    _add_text(s5, 6.99, 1.52, 5.5, 0.28, "模块 04 · 风险事件（统一跟踪台账）", size=12.8, bold=True, color=WHITE)
    _add_ui_shot(s5, "04_risks.png", left=6.96, top=1.97, max_w=5.56, max_h=3.5, bar_label="实际界面 · 风险事件")
    _add_text(
        s5,
        6.99,
        5.58,
        5.5,
        1.2,
        "• 自动汇集巡检与排查出的异常，同机台重复异常自动合并计数。\n"
        "• 支持「待确认 / 跟踪中 / 已关闭」状态流转，点详情一键继续追查。",
        size=11.4,
        color=INK,
        space_after=4,
    )
    _add_notes(s5, "左图是定时巡检，右图是异常台账，覆盖从自动发现、群推送到跟踪闭环。")

    # =========================================================================
    # Slide 6: REAL UI 05, 06, 07 — Knowledge, Skills, Memories
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, 6, "界面 05、06、07｜知识库 · 技能库 · 长期记忆", "导入厂内规范、复用标准模板、留存核查经验并 48h 降噪")

    tri = [
        ("模块 05 · 知识库", BLUE, "05_knowledge.png", "实际界面 · 知识库",
         "• 上传 PDF（含表格/扫描件）、Word、文本。\n• 排查建议自动引用厂内规范并按车间分开存放。"),
        ("模块 06 · 技能库", NAVY_MID, "07_skills.png", "实际界面 · 技能库",
         "• 内置多机台对比、良率排查、交接班简报等 4 套模板。\n• 支持新增模板；敏感操作需人工点确认执行。"),
        ("模块 07 · 长期记忆", GREEN, "06_memories.png", "实际界面 · 长期记忆",
         "• 核查标「真异常/误报」自动沉淀进团队共享记忆。\n• 误报机台 48 小时不再重复告警，每条可改删。"),
    ]
    for i, (tt, col, shot, slabel, desc) in enumerate(tri):
        x = 0.65 + i * 4.1
        _add_rect(s6, x, 1.45, 3.84, 5.42, fill=WHITE, line=LINE)
        _add_rect(s6, x, 1.45, 3.84, 0.42, fill=col, rounded=False)
        _add_text(s6, x + 0.16, 1.52, 3.52, 0.28, tt, size=12.6, bold=True, color=WHITE)
        _add_ui_shot(s6, shot, left=x + 0.12, top=1.97, max_w=3.6, max_h=2.65, bar_label=slabel)
        _add_text(s6, x + 0.16, 4.76, 3.52, 1.98, desc, size=11.4, color=INK, space_after=6)
    _add_notes(s6, "三个配套界面：知识库管厂内文档、技能库管标准模板、长期记忆管核查经验与误报降噪。")

    # =========================================================================
    # Slide 7: Module 08 Security + Role Usage Table
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, 7, "权限安全（模块 08）与各岗位日常用法", "内网只读部署不影响生产，各岗位只用自己对应的 1–2 个入口")

    _add_rect(s7, 0.65, 1.45, 12.03, 1.55, fill=WHITE, line=NAVY_MID, line_pt=1.2)
    _add_rect(s7, 0.65, 1.45, 0.14, 1.55, fill=NAVY, rounded=False)
    _add_text(s7, 0.96, 1.56, 11.4, 0.3, "模块 08 · 用户与审计（安全与维护边界）", size=14, bold=True, color=NAVY)
    _add_text(
        s7,
        0.96,
        1.94,
        11.4,
        0.95,
        "• 只看不改：只读现有质检数据，不修改业务单据、不触碰设备控制，零停产风险。\n"
        "• 权限与审计：4 级分权（只读/员工/主管/管理员）+ 车间隔离；首登改密、输错锁定、操作全记审计日志。\n"
        "• 内网与更新：全栈内网部署、隐藏敏感条码；支持每周凌晨自动用最新数据重训并记录准度。",
        size=11.5,
        color=INK,
        space_after=4,
    )

    _add_text(s7, 0.65, 3.22, 11.0, 0.32, "各岗位日常使用清单", size=14, bold=True, color=NAVY)
    rtbl = s7.shapes.add_table(5, 3, Inches(0.65), Inches(3.62), Inches(12.03), Inches(3.2)).table
    rtbl.columns[0].width = Inches(2.1)
    rtbl.columns[1].width = Inches(2.7)
    rtbl.columns[2].width = Inches(7.23)
    for c, h in enumerate(["岗位角色", "常用入口", "实际操作"]):
        _style_cell(rtbl.cell(0, c), h, size=12, bold=True, color=WHITE, bg=NAVY)
    rrows = [
        ["运营 / 管理层", "群简报、效果账本", "看早班群推送；每周看预测页顶部效果账本（真异常占比、自动巡检次数）。"],
        ["车间主管 / 班长", "预测预警榜、AI 排查", "看红色高风险机台，点「AI 排查」照对比表和排查步骤派人点检。"],
        ["一线质量同事", "现场核查、生成 8D 初稿", "现场复测后点「真异常 / 误报」；确认真异常点「生成 8D 初稿」微调发单。"],
        ["IT / 管理员", "用户与审计、重训计划", "开账号分权限、配置每周凌晨自动更新、按需查看审计日志。"],
    ]
    for r_i, rv in enumerate(rrows, 1):
        bg = WHITE if r_i % 2 == 1 else BG
        for c, val in enumerate(rv):
            _style_cell(rtbl.cell(r_i, c), val, size=11.6, bold=(c == 0), color=NAVY if c == 0 else INK, bg=bg)
    _add_notes(s7, "一页讲清 IT 关心的安全边界，以及各业务岗位每天具体点哪里。")

    # =========================================================================
    # Slide 8: 2-Week Pilot Plan & Decision
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    _set_bg(s8, NAVY)
    _add_rect(s8, 0, 0, 0.2, 7.5, fill=RGBColor(0x10, 0xB9, 0x81), rounded=False)
    _add_text(s8, 0.8, 0.65, 11.5, 0.6, "建议先批 1 个车间试跑 2 周", size=30, bold=True, color=WHITE)
    _add_text(s8, 0.8, 1.32, 11.5, 0.36, "上线条件：复用现有内网服务器，0 元硬件采购，只读接入不停产", size=13.5, color=CYAN)

    pilots = [
        ("第 1–2 天", "内网部署接入", "装在现有内网服务器\n只读接通质检数据\n连上企微 / 钉钉群机器人"),
        ("第 3–4 天", "导入厂内规范", "上传 3–5 份现有检验规范\n与历史故障案例\n配好早班自动巡检时间"),
        ("第 5–11 天", "2–3 人日常试用", "看早班群提醒\n用「AI 排查」与「8D 初稿」\n现场复测随手标真假"),
        ("第 12–14 天", "看数据复盘决策", "核对顶部「效果账本」\n真异常拦截数与节省工时\n决定是否推广全厂"),
    ]
    for i, (day, pt, pd) in enumerate(pilots):
        x = 0.8 + i * 2.98
        _add_rect(s8, x, 2.05, 2.78, 2.65, fill=NAVY_MID, line=RGBColor(0x33, 0x5E, 0x8A))
        _add_rect(s8, x + 0.18, 2.25, 1.2, 0.32, fill=BLUE)
        _add_text(s8, x + 0.18, 2.28, 1.2, 0.26, day, size=10.8, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s8, x + 0.18, 2.72, 2.42, 0.38, pt, size=15, bold=True, color=WHITE)
        _add_text(s8, x + 0.18, 3.2, 2.42, 1.3, pd, size=12, color=RGBColor(0xCF, 0xDF, 0xEE))

    _add_rect(s8, 0.8, 5.05, 11.72, 1.48, fill=RGBColor(0x11, 0x3C, 0x4E), line=RGBColor(0x10, 0xB9, 0x81), line_pt=1.5)
    _add_text(s8, 1.08, 5.26, 11.1, 0.36, "待确认事项：选定 1 个试跑车间 + 2–3 位试用同事", size=17, bold=True, color=RGBColor(0x6E, 0xE7, 0xB7))
    _add_text(
        s8,
        1.08,
        5.74,
        11.1,
        0.65,
        "全部 8 大模块已开发就绪，随时可现场花 5 分钟演示：预警榜 → 30 秒排查 → 一键生成 8D 初稿。",
        size=13.5,
        color=WHITE,
    )
    _add_text(s8, 11.6, 7.08, 1.0, 0.26, f"{TOTAL_PAGES:02d} / {TOTAL_PAGES:02d}", size=9.2, bold=True, color=RGBColor(0x94, 0xB0, 0xCC), align=PP_ALIGN.RIGHT)
    _add_notes(s8, "直接确认两件事：选哪个车间试跑、安排哪 2-3 位同事试用。")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "quality-ai-copilot-pitch.pptx"
    saved = build_deck(target)
    print(f"Generated: {saved} ({saved.stat().st_size:,} bytes)")
