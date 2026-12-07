"""生成面向业务运营的 12 页「实景产品推介 + 8 大功能详细说明书」汇报 PPT
（通俗大白话、零技术工艺黑话、内嵌 7 张真实系统界面截图 + 可编辑图表表格与演讲备注）。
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
BLUE_SOFT = RGBColor(0xEF, 0xF6, 0xFF)
CYAN = RGBColor(0x7D, 0xD3, 0xFC)
GREEN = RGBColor(0x0F, 0x76, 0x6E)
GREEN_SOFT = RGBColor(0xEC, 0xFD, 0xF5)
AMBER = RGBColor(0xB4, 0x53, 0x09)
AMBER_SOFT = RGBColor(0xFF, 0xFB, 0xEB)
RED = RGBColor(0xDC, 0x26, 0x26)
RED_SOFT = RGBColor(0xFE, 0xF2, 0xF2)
INK = RGBColor(0x1E, 0x29, 0x3B)
MUTED = RGBColor(0x64, 0x74, 0x8B)
LINE = RGBColor(0xE2, 0xE8, 0xF0)
BORDER_UI = RGBColor(0xCB, 0xD5, 0xE1)
BG = RGBColor(0xF8, 0xFA, 0xFC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT_ZH = "Microsoft YaHei"
SHOTS_DIR = Path(__file__).resolve().parent / "screenshots"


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
        sh.adjustments[0] = 0.05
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
    size: float = 14,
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
    """Place a crisp aspect-ratio-preserving real UI screenshot inside a clean browser-style frame."""
    src = SHOTS_DIR / filename
    bar_h = 0.28 if bar_label else 0.0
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
        # Downscale cleanly to 1600px max for sharp projection & light file size
        if im.width > 1600:
            im = im.resize((1600, int(im.height * (1600 / im.width))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        buf.seek(0)

    box_w = pic_w + pad * 2
    box_h = pic_h + bar_h + pad * 2
    # Outer white card with border
    _add_rect(slide, left, top, box_w, box_h, fill=WHITE, line=BORDER_UI, line_pt=1.25, rounded=False)
    if bar_label:
        _add_rect(slide, left, top, box_w, bar_h, fill=RGBColor(0xF1, 0xF5, 0xF9), line=BORDER_UI, line_pt=0.75, rounded=False)
        for idx, dot_c in enumerate((RGBColor(0xF8, 0x71, 0x71), RGBColor(0xFB, 0xBF, 0x24), RGBColor(0x34, 0xD3, 0x99))):
            dot = slide.shapes.add_shape(
                MSO_SHAPE.OVAL, Inches(left + 0.1 + idx * 0.14), Inches(top + 0.095), Inches(0.085), Inches(0.085)
            )
            dot.fill.solid()
            dot.fill.fore_color.rgb = dot_c
            dot.line.fill.background()
        _add_text(
            slide, left + 0.56, top + 0.03, box_w - 0.66, 0.22, bar_label, size=9.2, bold=True, color=NAVY, space_after=0
        )

    slide.shapes.add_picture(buf, Inches(left + pad), Inches(top + bar_h + pad), width=Inches(pic_w), height=Inches(pic_h))
    return box_w, box_h


def _add_header(slide, page_no: int, tag: str, title: str, subtitle: str = "") -> None:
    _set_bg(slide, BG)
    _add_rect(slide, 0, 0, 13.333, 0.08, fill=NAVY, rounded=False)
    _add_text(slide, 0.65, 0.24, 9.5, 0.28, tag, size=10.8, bold=True, color=BLUE)
    _add_text(slide, 0.65, 0.52, 12.0, 0.5, title, size=23, bold=True, color=NAVY)
    if subtitle:
        _add_text(slide, 0.65, 1.04, 12.0, 0.34, subtitle, size=12.2, color=MUTED)
    _add_text(slide, 0.65, 7.1, 9.5, 0.26, "产线 AI 质量助理 · 实景产品推介与详细功能说明书（运营通俗版）", size=9.2, color=MUTED)
    _add_text(slide, 11.8, 7.1, 0.9, 0.26, f"{page_no:02d} / 12", size=9.2, bold=True, color=MUTED, align=PP_ALIGN.RIGHT)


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
    _add_rect(s1, 0, 0, 0.22, 7.5, fill=BLUE, rounded=False)
    _add_rect(s1, 0.78, 0.7, 6.8, 0.38, fill=NAVY_MID, line=RGBColor(0x3B, 0x82, 0xF6))
    _add_text(s1, 0.94, 0.76, 6.5, 0.28, "真实系统实景截屏 + 全功能说明书（运营通俗版） · 0 元硬件 · 零停产风险", size=11.2, bold=True, color=CYAN)
    _add_text(s1, 0.78, 1.35, 11.6, 1.35, "产线 AI 质量助理\n给工厂配一位 24 小时「智能体检医生」", size=37, bold=True, color=WHITE)

    _add_rect(s1, 0.78, 2.92, 11.75, 1.15, fill=NAVY_MID, line=RGBColor(0x6E, 0xE7, 0xB7), line_pt=1.5)
    _add_text(
        s1,
        1.02,
        3.08,
        11.25,
        0.85,
        "一秒听懂：就像人的血压还没到高血压标准，但连着 3 天往红线爬——普通体检单还写着“正常”，\n这套已开发完成的系统却能提前 1–3 天拉响警报，30 秒帮你查清原因，还顺手把异常报告初稿写好。",
        size=14.2,
        color=WHITE,
    )

    kpis = [
        ("提前 1–3 天", "在还没做出次品前\n先拦下变差的机器", RGBColor(0x6E, 0xE7, 0xB7)),
        ("省 70% 时间", "以前查 1 小时写半天\n现在几十秒自动搞定", CYAN),
        ("约 9 成准度", "5,500 条真实记录盲测\n报 10 次约 9 次真偏低", RGBColor(0x6E, 0xE7, 0xB7)),
        ("8 大实景模块", "本套 PPT 内附 7 张实拍\n界面，随时现场演示", CYAN),
    ]
    for i, (val, desc, col) in enumerate(kpis):
        x = 0.78 + i * 2.98
        _add_rect(s1, x, 4.46, 2.8, 1.72, fill=NAVY_MID, line=RGBColor(0x33, 0x5E, 0x8A))
        _add_text(s1, x + 0.18, 4.66, 2.44, 0.5, val, size=26, bold=True, color=col)
        _add_text(s1, x + 0.18, 5.26, 2.44, 0.75, desc, size=12, color=RGBColor(0xD8, 0xE6, 0xF5))

    _add_text(s1, 0.78, 6.76, 11.8, 0.3, "上篇：痛点、真实排查界面与实测准度（1–4 页）  |  中篇：8 大功能实景说明书（5–9 页）  |  下篇：安全算账与两周试跑（10–12 页）", size=10.8, color=RGBColor(0x94, 0xB0, 0xCC))
    _add_notes(s1, "开场强调：这不是概念 PPT，后面每一页展示的都是已经开发完成、跑通真实数据的系统实景界面，今天就能 5 分钟现场演示。")

    # =========================================================================
    # Slide 2: 4 Business Pains
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    _add_header(s2, 2, "上篇 · 为什么要上（1/3）", "现在最花钱、最耗人力的 4 个现实问题", "不用懂任何生产工艺，从公司经营角度一眼看明白")

    pains = [
        ("发现太晚", "发烧 40 度才看病", "只有真测出残次品才知道出事，那时一整批货往往已经做完，只能返工甚至赔客户，损失很大。"),
        ("太费人工", "天天埋头做 Excel", "早班翻报表 40 分钟、查一台异常机器导表 1 小时、写一份异常报告熬半天，人效被严重消耗。"),
        ("留不住人", "经验全在老员工脑里", "哪台机器爱出毛病、刚保养完容易虚惊一场，全靠老员工记。一换班或离职，新人又要重新交学费。"),
        ("难看回报", "怕系统难用且看不到账", "传统软件难学又爱瞎报警，一线嫌烦不用；领导也说不清上了之后到底省了多少人工和损失。"),
    ]
    for i, (tag, title, desc) in enumerate(pains):
        x = 0.65 + i * 3.05
        _add_rect(s2, x, 1.72, 2.86, 3.85, fill=WHITE, line=LINE)
        _add_rect(s2, x, 1.72, 2.86, 0.1, fill=RED, rounded=False)
        _add_rect(s2, x + 0.2, 1.98, 1.15, 0.34, fill=RED_SOFT)
        _add_text(s2, x + 0.2, 2.02, 1.15, 0.26, tag, size=11, bold=True, color=RED, align=PP_ALIGN.CENTER)
        _add_text(s2, x + 0.2, 2.48, 2.46, 0.48, title, size=16.5, bold=True, color=NAVY)
        _add_text(s2, x + 0.2, 3.08, 2.46, 2.25, desc, size=12.6, color=MUTED)

    _add_rect(s2, 0.65, 5.88, 12.03, 0.88, fill=BLUE_SOFT, line=BLUE)
    _add_text(s2, 0.9, 6.06, 11.5, 0.55, "我们想解决的很简单：帮公司少报废一批货、帮员工每天省下 2 小时做表时间、把老师傅的经验留在系统里。", size=14.2, bold=True, color=NAVY)
    _add_notes(s2, "四个痛点对应四笔账：少赔钱、省人效、留经验、看得见成效。")

    # =========================================================================
    # Slide 3: Real Case + Real UI Screenshot (02_report.png)
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, 3, "上篇 · 真实案例与系统实景（2/3）", "报表明明写着“100% 合格”，点一下 30 秒生成这份排查报告", "右侧就是系统真实生成的界面（模块 01 · 智能分析），彻底告别人工 1 小时导 Excel")

    # Left story panel
    _add_rect(s3, 0.65, 1.62, 4.75, 5.2, fill=WHITE, line=LINE)
    _add_rect(s3, 0.65, 1.62, 4.75, 0.48, fill=NAVY, rounded=False)
    _add_text(s3, 0.85, 1.71, 4.35, 0.3, "这台 1 号机器是怎么提前防住的？", size=13.5, bold=True, color=WHITE)

    steps3 = [
        ("① 按老办法没人会管", RED, "当周抽检报表全部显示“合格”，但 AI 发现它波动比平时放大了 2.3 倍，贴近合格底线。"),
        ("② 30 秒自动拉同款机器对比", BLUE, "如右图所示，系统把做同款产品的 3 台机器拉成一张对比表——另 2 台很稳，唯独它掉链子。"),
        ("③ 排除原材料、精准拦截", GREEN, "不用停整批料，现场直接重点检查这 1 台，在做出残次品之前就防住了批量事故。"),
    ]
    for idx, (st, sc, sd) in enumerate(steps3):
        y = 2.26 + idx * 1.44
        _add_rect(s3, 0.85, y, 4.35, 1.28, fill=BG, line=LINE)
        _add_rect(s3, 0.85, y, 0.09, 1.28, fill=sc, rounded=False)
        _add_text(s3, 1.06, y + 0.1, 4.0, 0.3, st, size=12.5, bold=True, color=sc, space_after=2)
        _add_text(s3, 1.06, y + 0.44, 4.0, 0.78, sd, size=11.4, color=INK, space_after=2)

    # Right REAL UI screenshot (02_report.png)
    _add_ui_shot(
        s3,
        "02_report.png",
        left=5.62,
        top=1.62,
        max_w=7.06,
        max_h=5.2,
        bar_label="真实系统界面 · 首页「智能分析」30 秒自动生成的排查报告（G02022474）",
    )
    _add_notes(s3, "指着右侧真实的系统截图讲解：上面 6 张数字卡一眼看出风险分 77.8 分和 38g 底线，蓝色框一句话定性，下面直接排出同款产品 3 台机实测对比表，右上角还能直接一键导出文档或打印 PDF。")

    # =========================================================================
    # Slide 4: Proof (5,500 Real Records Blind Test)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    _add_header(s4, 4, "上篇 · 实际准不准（3/3）", "已用公司 5,500 条真实历史记录做过“遮答案盲猜测试”", "挡住最后几天的真实结果让系统自己猜，不拿假数据充数")

    _add_rect(s4, 0.65, 1.68, 6.5, 4.95, fill=WHITE, line=LINE)
    chart_data = CategoryChartData()
    chart_data.categories = ["核心工序一\n(主力预警)", "核心工序二\n(数值预测)", "核心工序三\n(新款式排险)"]
    chart_data.add_series("实测表现 (%)", (89.1, 91.2, 91.0))

    ch_shape = s4.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.85), Inches(1.88), Inches(6.1), Inches(4.55), chart_data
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

    proofs = [
        ("89.1% · 报 10 次约 9 次是真的", GREEN, "在最常出问题的核心工序上，系统发出的高风险警报约 9 成准确，可直接用来盯产线。"),
        ("91.2% · 10 次有 9 次估得很准", BLUE, "能提前算清下一批离不合格底线还有多少安全空间，配合下滑警报抓变差的机器。"),
        ("91 分 · 换了新产品也排得准", AMBER, "哪怕车间刚切换了 30% 以上没见过的新款式，照样能把最危险的机器排到最前面。"),
    ]
    for i, (pt, col, pd) in enumerate(proofs):
        y = 1.68 + i * 1.7
        _add_rect(s4, 7.42, y, 5.26, 1.54, fill=WHITE, line=LINE)
        _add_rect(s4, 7.42, y, 0.12, 1.54, fill=col, rounded=False)
        _add_text(s4, 7.72, y + 0.16, 4.8, 0.36, pt, size=15, bold=True, color=col)
        _add_text(s4, 7.72, y + 0.58, 4.8, 0.85, pd, size=12, color=MUTED)
    _add_notes(s4, "用真实数据证明不是空谈，接下来直接带大家看真实系统里的 8 大功能界面。")

    # =========================================================================
    # Slide 5: Feature Manual Overview — All 8 Modules Map
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, 5, "中篇 · 产品功能说明书（总览）", "系统全景地图：已开发完成的 8 大现成功能模块", "不是概念原型，后面几页逐一展示真实系统界面截图")

    mods = [
        ("01 智能分析", "对话式 AI 助理", "打字提问 30 秒查数据、出定制报告，一键导出 PDF。", BLUE),
        ("02 预测预警", "红绿灯榜 + 效果账本", "按风险排序，一键排查/核查/出 8D 初稿，自带 ROI 账本。", GREEN),
        ("03 自动巡检", "定时体检 + 群推送", "正常安静跳过，有高风险才往企微/钉钉推告警和步骤。", GREEN),
        ("04 风险事件", "异常跟踪台账", "相同问题自动合并计数，状态流转防遗漏。", AMBER),
        ("05 知识库", "公司规范与案例库", "传进厂里现成 PDF/Word，AI 严格按咱们规矩提建议。", BLUE),
        ("06 技能库", "标准分析套路", "内置常用分析模板，一句话生成新模板，全员对齐标准。", NAVY_MID),
        ("07 长期记忆", "共享经验 + 48h 降噪", "标一次误报两天不打扰，老师傅经验全团队共享。", GREEN),
        ("08 用户与审计", "4 级分权与留痕", "按岗位分权限、操作全记录、只看不改零停产风险。", NAVY_MID),
    ]
    for i, (mt, msub, mdesc, col) in enumerate(mods):
        r, c = divmod(i, 4)
        x = 0.65 + c * 3.05
        y = 1.72 + r * 2.55
        _add_rect(s5, x, y, 2.86, 2.32, fill=WHITE, line=LINE)
        _add_rect(s5, x, y, 2.86, 0.44, fill=col, rounded=False)
        _add_text(s5, x + 0.14, y + 0.08, 2.58, 0.3, mt, size=13, bold=True, color=WHITE)
        _add_text(s5, x + 0.16, y + 0.56, 2.54, 0.32, msub, size=13, bold=True, color=NAVY)
        _add_text(s5, x + 0.16, y + 0.94, 2.54, 1.25, mdesc, size=11.5, color=MUTED)
    _add_notes(s5, "这一页是整套系统的功能地图。接下来 3 页我们全部用真实系统的界面截屏，带大家身临其境看一遍员工每天点哪里、看什么。")

    # =========================================================================
    # Slide 6: REAL UI — Module 02 Live Forecast Workbench (01_workbench.png)
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, 6, "中篇 · 实景功能说明书（核心主打 · 模块 02）", "每天打开最多的主屏：125 台次实时预警榜 + 效果账本", "左侧为真实系统截屏——谁快出次品、预计几天触红线、近 30 天成效一眼看清")

    # Left: HUGE crisp real UI screenshot of Workbench
    _add_ui_shot(
        s6,
        "01_workbench.png",
        left=0.65,
        top=1.58,
        max_w=7.65,
        max_h=5.32,
        bar_label="真实系统界面 · 顶栏「ML 预测预警」工作台（含效果账本 + 实时预警榜 + 一键 8D 初稿）",
    )

    # Right: 3 clear plain-language callouts pointing at the screenshot
    wb_notes = [
        ("① 顶部「效果账本」（给领导查账）", GREEN, "可切近 7 天 / 30 天，直接看现场核查几次、真问题有效率、自动巡检省了多少人工，以及定时自动更新是否已开启。"),
        ("② 红灯机器自动排第一（不用翻表）", RED, "实时监控 125 台次，把快跌破红线的机器排最前，直接标出“均值下漂 / 离散放大 2.3× / 约 5.4 天触限”，搜机台号秒查。"),
        ("③ 最右侧三大一键按钮（闭环提效）", BLUE, "• 点「AI 排查」：30 秒生成上页那样的对比报告\n• 点「现场核查」：标真问题 / 误报 / 已修好\n• 点「生成 8D 初稿」：确认真问题后 5 分钟出规范异常报告初稿。"),
    ]
    for idx, (nt, nc, nd) in enumerate(wb_notes):
        y = 1.58 + idx * 1.81
        h = 1.66 if idx < 2 else 1.72
        _add_rect(s6, 8.5, y, 4.18, h, fill=WHITE, line=LINE)
        _add_rect(s6, 8.5, y, 0.1, h, fill=nc, rounded=False)
        _add_text(s6, 8.72, y + 0.1, 3.84, 0.32, nt, size=12.4, bold=True, color=nc, space_after=2)
        _add_text(s6, 8.72, y + 0.44, 3.84, h - 0.5, nd, size=11.0, color=INK, space_after=2)
    _add_notes(s6, "这页是全场最具说服力的实景图！可以让运营领导直接看到顶部 4 张「效果账本」卡片，再看第一行 G02022474 右侧的三个按钮：AI 排查、现场核查、生成 8D 初稿。")

    # =========================================================================
    # Slide 7: REAL UI — Modules 03 (Schedules) & 04 (Risk Ledger)
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, 7, "中篇 · 实景功能说明书（模块 03 & 04）", "无人值守与问题闭环：「自动巡检」与「风险事件台账」实景界面", "让异常主动发群找人，且每条问题自动归档跟踪、绝不漏项")

    # Left card: Module 03
    _add_rect(s7, 0.65, 1.58, 5.88, 5.32, fill=WHITE, line=LINE)
    _add_rect(s7, 0.65, 1.58, 5.88, 0.44, fill=GREEN, rounded=False)
    _add_text(s7, 0.84, 1.65, 5.5, 0.28, "模块 03 · 自动巡检（定时体检 + 企微/钉钉群推送）", size=13, bold=True, color=WHITE)
    _add_ui_shot(s7, "03_schedules.png", left=0.81, top=2.12, max_w=5.56, max_h=3.45, bar_label="实景界面 · 左侧菜单「自动巡检」")
    _add_text(
        s7,
        0.84,
        5.66,
        5.5,
        1.15,
        "• 自由设排班（每天早 8 点 / 每周一），替代人工每天 40 分钟翻报表。\n"
        "• 开启「ML 雷达触发」：产线平稳安静跳过，检出高风险才往工作群发告警卡片。",
        size=11.4,
        color=INK,
        space_after=4,
    )

    # Right card: Module 04
    _add_rect(s7, 6.8, 1.58, 5.88, 5.32, fill=WHITE, line=LINE)
    _add_rect(s7, 6.8, 1.58, 5.88, 0.44, fill=AMBER, rounded=False)
    _add_text(s7, 6.99, 1.65, 5.5, 0.28, "模块 04 · 风险事件（异常问题统一跟踪台账）", size=13, bold=True, color=WHITE)
    _add_ui_shot(s7, "04_risks.png", left=6.96, top=2.12, max_w=5.56, max_h=3.45, bar_label="实景界面 · 左侧菜单「风险事件」")
    _add_text(
        s7,
        6.99,
        5.66,
        5.5,
        1.15,
        "• 自动汇集巡检与排查出的高/中风险，相同问题自动合并计数，告别满屏重复告警。\n"
        "• 支持「待确认 / 跟踪中 / 已关闭」状态流转，点「查看详情」一键接力深查。",
        size=11.4,
        color=INK,
        space_after=4,
    )
    _add_notes(s7, "左边是自动巡检界面，可以看到已经配好的早班 08:00 雷达巡检；右边是风险事件台账，高/中风险一目了然，不会报完警就没人跟进。")

    # =========================================================================
    # Slide 8: REAL UI — Modules 05 (Knowledge), 06 (Skills), 07 (Memories)
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    _add_header(s8, 8, "中篇 · 实景功能说明书（模块 05、06、07）", "把公司资产装进系统：「知识库」「技能库」「长期记忆」实景界面", "让 AI 按咱们厂规矩干活、统一报告标准、留住老师傅经验且 48h 防骚扰")

    tri_ui = [
        (
            "模块 05 · 企业知识库",
            BLUE,
            "05_knowledge.png",
            "实景 · 知识库",
            "• 直接传厂内 PDF（含表格和扫描件）、Word 与故障案例。\n"
            "• 排查建议自动引用本厂规范并标出处，按车间独立隔离。",
        ),
        (
            "模块 06 · 分析技能库",
            NAVY_MID,
            "07_skills.png",
            "实景 · 技能库",
            "• 内置多机台对比、良率五步排查、交接班简报等标准模板。\n"
            "• 一句话造新模板；涉及敏感动作强制人工审批才执行。",
        ),
        (
            "模块 07 · 长期记忆库",
            GREEN,
            "06_memories.png",
            "实景 · 长期记忆",
            "• 现场点「误报/真异常」自动沉淀进团队共享记忆，换班不丢。\n"
            "• 标过误报的机器 48 小时自动降噪，不再重复刷屏打扰。",
        ),
    ]
    for i, (tt, col, shot, slabel, desc) in enumerate(tri_ui):
        x = 0.65 + i * 4.1
        _add_rect(s8, x, 1.58, 3.84, 5.32, fill=WHITE, line=LINE)
        _add_rect(s8, x, 1.58, 3.84, 0.44, fill=col, rounded=False)
        _add_text(s8, x + 0.16, 1.65, 3.52, 0.28, tt, size=12.8, bold=True, color=WHITE)
        _add_ui_shot(s8, shot, left=x + 0.12, top=2.12, max_w=3.6, max_h=2.55, bar_label=slabel)
        _add_text(s8, x + 0.16, 4.78, 3.52, 1.98, desc, size=11.3, color=INK, space_after=6)
    _add_notes(s8, "这三个真实界面展示了系统如何从通用软件变成咱们公司自己的专属专家：传规范、定套路、留经验。")

    # =========================================================================
    # Slide 9: Module 8 + Role Guide
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    _add_header(s9, 9, "中篇 · 功能说明书（模块 08 & 角色分工）", "「用户与审计」安全管控 + 不同岗位每天怎么用", "权限清清楚楚、操作全留痕，各岗位 10 分钟就能上手")

    _add_rect(s9, 0.65, 1.6, 12.03, 1.38, fill=WHITE, line=NAVY_MID, line_pt=1.2)
    _add_rect(s9, 0.65, 1.6, 0.16, 1.38, fill=NAVY, rounded=False)
    _add_text(s9, 0.98, 1.71, 11.4, 0.32, "模块 08 · 用户与审计（企业级安全管控）", size=14.2, bold=True, color=NAVY)
    _add_text(
        s9,
        0.98,
        2.09,
        11.4,
        0.78,
        "• 4 级岗位分权（只读查看 / 一线员工 / 主管 / 管理员）+ 车间隔离      • 首次登录强制改密 + 输错多次自动锁定 + 离职一键踢下线\n"
        "• 全量操作审计日志（登录、核查、改计划、更新模型全可追溯）           • 全栈部署在公司内网，敏感条码自动隐藏，对生产系统只看不改",
        size=11.6,
        color=INK,
    )

    _add_text(s9, 0.65, 3.18, 11.0, 0.34, "不同岗位日常使用速查表", size=14.2, bold=True, color=NAVY)
    rtbl = s9.shapes.add_table(5, 4, Inches(0.65), Inches(3.58), Inches(12.03), Inches(3.2)).table
    rtbl.columns[0].width = Inches(1.9)
    rtbl.columns[1].width = Inches(2.5)
    rtbl.columns[2].width = Inches(4.53)
    rtbl.columns[3].width = Inches(3.1)
    for c, h in enumerate(["岗位角色", "最常用界面", "每天实际动作", "最直接的好处"]):
        _style_cell(rtbl.cell(0, c), h, size=11.5, bold=True, color=WHITE, bg=NAVY)
    rrows = [
        ["运营 / 管理层", "效果账本、早班群简报", "每天 2 分钟看群推送；每周看预测页顶部效果账本", "随时掌控风险与投入产出"],
        ["车间主管 / 班长", "预测预警榜、AI 排查", "看到红灯点「AI 排查」，照对比表和 3 步派人点检", "提前拦报废，少救火少加班"],
        ["一线质量同事", "智能分析、核查、8D 初稿", "复测后点真异常/误报；真异常一键生成报告初稿", "每天省 1–2 小时做表写文档"],
        ["IT / 管理员", "用户与审计、自动更新", "开账号分权限、设凌晨自动更新，零日常维护", "只看不改零风险、内网好管控"],
    ]
    for r_i, rv in enumerate(rrows, 1):
        bg = WHITE if r_i % 2 == 1 else BG
        for c, val in enumerate(rv):
            _style_cell(rtbl.cell(r_i, c), val, size=11.2, bold=(c in (0, 3)), color=GREEN if c == 3 else INK, bg=bg)
    _add_notes(s9, "这张表可以直接发给各部门负责人看：每个人每天只需要用自己那 2 个按钮，学习成本几乎为零。")

    # =========================================================================
    # Slide 10: 4 Reassurances
    # =========================================================================
    s10 = prs.slides.add_slide(blank)
    _add_header(s10, 10, "下篇 · 拍板定心丸（1/3）", "零停产风险、0 元买硬件、数据不出厂、10 分钟上手", "把管理层、IT 和车间最担心的 4 个顾虑全部提前兜底")

    safes = [
        ("🛡️ 绝不影响正常生产", "就像汽车的“预警提示灯”——只看现有数据、只给人发提醒，绝不修改任何业务单据，也绝不碰机器开关，零停产风险。", BLUE),
        ("💰 0 元买新硬件", "不用买任何传感器，也不用改造机器。直接装在公司现有内网电脑/服务器上，复用已有质检数据即可上线。", GREEN),
        ("🔒 数据全留公司内网", "整套系统部署在公司内部，敏感信息自动隐藏；数字 100% 由真实数据算出，没查到数据如实提示，绝不瞎编。", NAVY_MID),
        ("🔄 换新产品自动更新", "不用担心过两个月变不准：支持每周凌晨自动用最新产线数据自我更新，历次准度记录透明可查。", AMBER),
    ]
    for i, (st, sd, col) in enumerate(safes):
        r, c = divmod(i, 2)
        x = 0.65 + c * 6.18
        y = 1.7 + r * 2.58
        _add_rect(s10, x, y, 5.85, 2.32, fill=WHITE, line=LINE)
        _add_rect(s10, x, y, 0.12, 2.32, fill=col, rounded=False)
        _add_text(s10, x + 0.3, y + 0.28, 5.3, 0.4, st, size=17, bold=True, color=NAVY)
        _add_text(s10, x + 0.3, y + 0.82, 5.3, 1.25, sd, size=13, color=MUTED)
    _add_notes(s10, "把安全、成本、隐私、维护四大顾虑一次性讲透，扫清立项前的最后障碍。")

    # =========================================================================
    # Slide 11: Simple ROI Math
    # =========================================================================
    s11 = prs.slides.add_slide(blank)
    _add_header(s11, 11, "下篇 · 算清投入产出（2/3）", "1 个车间上线后，每天省下的人力与防住的风险", "按 1 个车间 4 位质量同事的日常工作保守测算")

    tbl = s11.shapes.add_table(6, 4, Inches(0.65), Inches(1.74), Inches(12.03), Inches(3.85)).table
    tbl.columns[0].width = Inches(2.9)
    tbl.columns[1].width = Inches(2.8)
    tbl.columns[2].width = Inches(3.33)
    tbl.columns[3].width = Inches(3.0)
    for c, h in enumerate(["日常工作", "现在做法", "用了 AI 助理后", "带来的直接好处"]):
        _style_cell(tbl.cell(0, c), h, size=13, bold=True, color=WHITE, bg=NAVY)
    rows11 = [
        ["每天早班查全车间状态", "人工翻报表 40 分钟", "3 分钟看工作群提醒", "每天省下大半小时"],
        ["查一台异常机器原因", "导 Excel 对比 1 小时", "30 秒出对比和步骤", "排查快几十倍"],
        ["写一份异常改善报告", "手工拼数据写 2–4 小时", "5 分钟自动出初稿", "把人从做表里解放"],
        ["发现批量次品的时机", "爆出不合格后才发现", "提前 1–3 天拦截", "少报废、少返工、少客诉"],
        ["试点硬件采购成本", "—", "0 元（零硬件改造）", "几乎零成本启动"],
    ]
    for r_i, rv in enumerate(rows11, 1):
        bg = WHITE if r_i % 2 == 1 else BG
        for c, val in enumerate(rv):
            _style_cell(tbl.cell(r_i, c), val, size=12.5, bold=(c in (0, 2)), color=GREEN if c == 2 else INK, bg=bg)

    _add_rect(s11, 0.65, 5.88, 12.03, 0.88, fill=GREEN_SOFT, line=GREEN)
    _add_text(
        s11,
        0.92,
        6.04,
        11.5,
        0.56,
        "预测页顶部自带「效果账本」：近 7 天 / 30 天拦了几个真问题、省了多少次人工巡检，运营随时打开一看就清楚。",
        size=13.5,
        bold=True,
        color=GREEN,
    )
    _add_notes(s11, "不堆复杂公式，直接看人工工时省多少、提前拦住一次批量返工值多少、硬件投入是 0 元。")

    # =========================================================================
    # Slide 12: 2-Week Pilot Call to Action
    # =========================================================================
    s12 = prs.slides.add_slide(blank)
    _set_bg(s12, NAVY)
    _add_rect(s12, 0, 0, 0.22, 7.5, fill=RGBColor(0x10, 0xB9, 0x81), rounded=False)
    _add_text(s12, 0.78, 0.56, 7.0, 0.32, "下篇 · 怎么低风险先试起来？（3/3）", size=12, bold=True, color=CYAN)
    _add_text(s12, 0.78, 0.94, 11.8, 0.65, "不求一次铺全厂：建议先批 1 个车间试跑 2 周", size=29, bold=True, color=WHITE)

    pilots = [
        ("第 1–2 天", "装进内网连上数据", "装在公司现有服务器\n只读接通质检数据\n连上企微 / 钉钉工作群"),
        ("第 3–4 天", "喂进厂里的手册", "把现有 3–5 份处理规范\n直接传进系统知识库\n让 AI 按咱们规矩提建议"),
        ("第 5–11 天", "2–3 位同事试用", "每天看早班群提醒\n体验 30 秒查原因\n试用一键生成报告初稿"),
        ("第 12–14 天", "看账本决定推广", "打开顶部「效果账本」\n看真拦截数和省下工时\n好用再推广，零试错成本"),
    ]
    for i, (day, pt, pd) in enumerate(pilots):
        x = 0.78 + i * 3.0
        _add_rect(s12, x, 1.98, 2.8, 2.65, fill=NAVY_MID, line=RGBColor(0x33, 0x5E, 0x8A))
        _add_rect(s12, x + 0.18, 2.18, 1.25, 0.34, fill=BLUE)
        _add_text(s12, x + 0.18, 2.22, 1.25, 0.26, day, size=11, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s12, x + 0.18, 2.68, 2.44, 0.4, pt, size=15, bold=True, color=WHITE)
        _add_text(s12, x + 0.18, 3.16, 2.44, 1.3, pd, size=12, color=RGBColor(0xCF, 0xDF, 0xEE))

    _add_rect(s12, 0.78, 4.98, 11.8, 1.62, fill=RGBColor(0x11, 0x3C, 0x4E), line=RGBColor(0x10, 0xB9, 0x81), line_pt=1.5)
    _add_text(s12, 1.08, 5.18, 11.2, 0.38, "今天会议只需拍板 1 件事：选定 1 个试跑车间 + 2–3 位试用同事", size=17, bold=True, color=RGBColor(0x6E, 0xE7, 0xB7))
    _add_text(
        s12,
        1.08,
        5.66,
        11.2,
        0.78,
        "上面所有实景界面均已开发就绪，现在即可花 5 分钟现场演示：\n"
        "① 看实时红黄绿预警榜与效果账本   →   ② 点一台机器 30 秒查清原因   →   ③ 一键生成 8D 异常报告初稿",
        size=13.5,
        color=WHITE,
    )
    _add_text(s12, 11.6, 7.05, 1.0, 0.28, "12 / 12", size=9.5, bold=True, color=RGBColor(0x94, 0xB0, 0xCC), align=PP_ALIGN.RIGHT)
    _add_notes(s12, "收尾直接促成低门槛拍板：不需要花预算买硬件，只要批 1 个车间和 2-3 位试用同事，两周后看真实效果账本决定推广。")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "quality-ai-copilot-pitch.pptx"
    saved = build_deck(target)
    print(f"Generated: {saved} ({saved.stat().st_size:,} bytes)")
