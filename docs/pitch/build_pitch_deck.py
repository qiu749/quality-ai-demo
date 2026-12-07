"""生成面向运营与管理层的 10 页通俗汇报 PPT（零技术黑话，直击降损、提效、零风险与两周试点）。"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

NAVY = RGBColor(0x10, 0x2A, 0x43)
NAVY_MID = RGBColor(0x18, 0x3F, 0x66)
BLUE = RGBColor(0x1E, 0x5A, 0xA8)
BLUE_SOFT = RGBColor(0xEE, 0xF5, 0xFC)
CYAN = RGBColor(0x7D, 0xD3, 0xFC)
GREEN = RGBColor(0x14, 0x7A, 0x4B)
GREEN_SOFT = RGBColor(0xE9, 0xF7, 0xF0)
AMBER = RGBColor(0xB9, 0x77, 0x0E)
AMBER_SOFT = RGBColor(0xFE, 0xF6, 0xE7)
RED = RGBColor(0xC0, 0x39, 0x2B)
RED_SOFT = RGBColor(0xFD, 0xF0, 0xEF)
INK = RGBColor(0x17, 0x20, 0x2E)
MUTED = RGBColor(0x5C, 0x68, 0x78)
LINE = RGBColor(0xDF, 0xE6, 0xF0)
BG = RGBColor(0xF6, 0xF8, 0xFB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT_ZH = "Microsoft YaHei"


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
        sh.adjustments[0] = 0.06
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
        p.space_after = Pt(5)
        run = p.add_run()
        run.text = line
        run.font.name = FONT_ZH
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return tb


def _add_header(slide, page_no: int, tag: str, title: str, subtitle: str = "") -> None:
    _set_bg(slide, BG)
    _add_rect(slide, 0, 0, 13.333, 0.08, fill=NAVY, rounded=False)
    _add_text(slide, 0.65, 0.28, 9.0, 0.3, tag, size=11, bold=True, color=BLUE)
    _add_text(slide, 0.65, 0.58, 11.8, 0.54, title, size=24, bold=True, color=NAVY)
    if subtitle:
        _add_text(slide, 0.65, 1.12, 11.8, 0.36, subtitle, size=13, color=MUTED)
    _add_text(
        slide,
        0.65,
        7.08,
        9.2,
        0.28,
        "智能质量预警助手 · 车间提效与降损方案（运营汇报版）",
        size=9.5,
        color=MUTED,
    )
    _add_text(slide, 11.8, 7.08, 0.9, 0.28, f"{page_no:02d} / 10", size=9.5, bold=True, color=MUTED, align=PP_ALIGN.RIGHT)


def _add_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def _style_cell(cell, text: str, *, size: float = 12, bold: bool = False, color: RGBColor = INK, bg: RGBColor | None = None, align=PP_ALIGN.LEFT):
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    if bg is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = bg
    tf = cell.text_frame
    tf.word_wrap = True
    tf.margin_left = Pt(8)
    tf.margin_right = Pt(8)
    tf.margin_top = Pt(6)
    tf.margin_bottom = Pt(6)
    p = tf.paragraphs[0]
    p.alignment = align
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
    _add_rect(s1, 0.78, 0.78, 5.2, 0.38, fill=NAVY_MID, line=RGBColor(0x3B, 0x6E, 0xA5))
    _add_text(s1, 0.94, 0.84, 5.0, 0.28, "不买新硬件 · 不改生产线 · 已有质检数据直接上线", size=11.5, bold=True, color=CYAN)
    _add_text(s1, 0.78, 1.48, 11.6, 1.45, "智能质量预警助手\n把“出了不良再救火”变成“提前 1–3 天拦隐患”", size=36, bold=True, color=WHITE)
    _add_text(
        s1,
        0.78,
        3.08,
        10.8,
        0.9,
        "给车间和质量团队配一位 24 小时在线的智能助手：自动盯着每台机台的抽检走势，\n还没测出不合格就提前亮红灯，30 秒帮你查清原因，5 分钟自动起草异常改善报告。",
        size=15.5,
        color=RGBColor(0xD8, 0xE6, 0xF5),
    )

    kpis = [
        ("约 9 成", "焊线拉力预警准确率\n报 10 次警，约 9 次是真的偏低", RGBColor(0x6E, 0xE7, 0xB7)),
        ("省 70%+", "人工查数与写报告工时\n早巡 40 分钟缩到 3 分钟", CYAN),
        ("提前 1–3 天", "发现走下坡路的机台\n在还没爆出批量不良前拦下", RGBColor(0x6E, 0xE7, 0xB7)),
        ("0 元硬件", "不改造机台、不影响生产\n先拿 1 个车间试跑 2 周看账", CYAN),
    ]
    for i, (val, desc, col) in enumerate(kpis):
        x = 0.78 + i * 2.98
        _add_rect(s1, x, 4.48, 2.8, 1.75, fill=NAVY_MID, line=RGBColor(0x2F, 0x5A, 0x88))
        _add_text(s1, x + 0.18, 4.68, 2.44, 0.52, val, size=27, bold=True, color=col)
        _add_text(s1, x + 0.18, 5.3, 2.44, 0.78, desc, size=11.5, color=RGBColor(0xD0, 0xDF, 0xEE))

    _add_text(s1, 0.78, 6.75, 11.8, 0.32, "车间运营与质量提效汇报方案  |  已在公司真实质检数据上跑通，支持现场 5 分钟演示", size=11, color=RGBColor(0x94, 0xB0, 0xCC))
    _add_notes(s1, "开场不用讲任何技术词，直接抛核心价值：不花钱买硬件、不改生产线，用咱们现有质检数据就能提前 1-3 天拦住走下坡路的机台，还能帮质量团队省下 70% 翻表写报告的时间。")

    # =========================================================================
    # Slide 2: Pain Points
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    _add_header(s2, 2, "一、车间现状与痛点", "为什么报表合格率 99.9%，车间还是会突发批量异常？", "不是员工不努力，而是靠人工翻报表已经很难盯住上百台高频运转的机台")

    pains = [
        ("发现太晚", "报表藏着“隐形炸弹”", "机台其实已经连续下滑几天了，但只要还没跌破合格线，报表上依然是 100% 合格。等真测出不合格，整批货往往已经做完。"),
        ("人效浪费", "质量人员天天在做表", "早上翻系统看抽检要花 40 分钟；查一台异常机台，要导 Excel、比同款产品、翻批次，来回折腾 1 小时。"),
        ("写报告慢", "复盘与发单耗时太长", "确认真问题后，整理数据对比表、查波及哪些工单、按规范起草异常改善报告，动辄耗掉工程师 2–4 小时。"),
        ("经验难留", "靠人盯人、换班就断档", "哪台机刚换完耗材在磨合、哪款产品容易偏低，经验都在老师傅脑子里，一换班同类误报和排查又要重来一遍。"),
    ]
    for i, (badge, title, desc) in enumerate(pains):
        x = 0.65 + i * 3.05
        _add_rect(s2, x, 1.75, 2.86, 3.85, fill=WHITE, line=LINE)
        _add_rect(s2, x, 1.75, 2.86, 0.1, fill=RED, rounded=False)
        _add_rect(s2, x + 0.2, 2.02, 1.15, 0.34, fill=RED_SOFT)
        _add_text(s2, x + 0.2, 2.06, 1.15, 0.26, badge, size=11, bold=True, color=RED, align=PP_ALIGN.CENTER)
        _add_text(s2, x + 0.2, 2.52, 2.46, 0.55, title, size=16, bold=True, color=NAVY)
        _add_text(s2, x + 0.2, 3.16, 2.46, 2.25, desc, size=12.5, color=MUTED)

    _add_rect(s2, 0.65, 5.9, 12.03, 0.88, fill=BLUE_SOFT, line=RGBColor(0xBF, 0xD7, 0xF0))
    _add_text(
        s2,
        0.9,
        6.08,
        11.5,
        0.55,
        "一句话总结：车间真正缺的不是“多一张大屏报表”，而是一位能替人 24 小时盯机台、自动查原因、帮写报告的智能助手。",
        size=14,
        bold=True,
        color=NAVY,
    )
    _add_notes(s2, "讲这一页时结合车间的日常感受：运营最怕两件事——一是突发批量客诉/报废，二是人手不够、天天加班做表。这四点基本每家工厂都会点头。")

    # =========================================================================
    # Slide 3: What It Does in 3 Sentences
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, 3, "二、它到底能帮车间做什么？", "3 句话讲明白：替人盯、替人查、替人写", "不需要懂任何电脑技术，会用微信就能上手")

    dos = [
        ("第 1 件事", "24 小时替人盯机台", BLUE, [
            "• 自动盯着全车间每一台机台的抽检走势",
            "• 还没测出不合格，只要开始走下坡路或波动突然变大，立刻亮红灯",
            "• 正常时不打扰，发现苗头才主动往企微/钉钉群发提醒",
            "• 把每天 40 分钟人工翻表，变成 3 分钟看重点清单",
        ]),
        ("第 2 件事", "30 秒替人查原因", GREEN, [
            "• 在异常机台上点一下「AI 排查」，立刻自动展开调查",
            "• 自动拿同款产品其他机台做对比，一眼分清是“单台毛病”还是“整批问题”",
            "• 自动核对关联物料批次与历史记录",
            "• 自动翻出厂里现成的检验规范，告诉你现场第一步、第二步先查什么",
        ]),
        ("第 3 件事", "5 分钟替人写报告和记经验", AMBER, [
            "• 现场确认是真问题后，点一下自动生成规范的异常改善报告初稿",
            "• 对比表、波及工单范围、临时隔离建议全部填好，直接导出打印",
            "• 刚换耗材磨合或已修好的机台，随手点一下标记，48 小时不再重复报警",
            "• 所有现场经验自动沉淀成团队共享知识，新人也能按老手标准排查",
        ]),
    ]
    for i, (step, name, col, blts) in enumerate(dos):
        x = 0.65 + i * 4.12
        _add_rect(s3, x, 1.75, 3.82, 4.95, fill=WHITE, line=LINE)
        _add_rect(s3, x, 1.75, 3.82, 0.88, fill=col, rounded=False)
        _add_text(s3, x + 0.22, 1.84, 3.4, 0.3, step, size=11, bold=True, color=WHITE)
        _add_text(s3, x + 0.22, 2.15, 3.4, 0.38, name, size=17, bold=True, color=WHITE)
        _add_text(s3, x + 0.22, 2.84, 3.38, 3.65, "\n".join(blts), size=12.5, color=INK)
        if i < 2:
            _add_text(s3, x + 3.84, 3.9, 0.28, 0.4, "→", size=22, bold=True, color=BLUE, align=PP_ALIGN.CENTER)

    _add_notes(s3, "用这三件事把产品彻底讲透：替人盯、替人查、替人写。运营领导听完立刻就知道它对日常工作意味着什么。")

    # =========================================================================
    # Slide 4: Real Data Proof (Plain Language + Chart)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    _add_header(s4, 4, "三、真实产线数据实测", "不是画大饼：已用咱们车间 5,500 条真实抽检做过“闭卷考”", "用过去的历史数据去猜后面还没发生的抽检结果，实事求是汇报成绩")

    _add_rect(s4, 0.65, 1.68, 6.75, 4.3, fill=WHITE, line=LINE)
    chart_data = CategoryChartData()
    chart_data.categories = ["焊线拉力", "金球推力", "固晶推力"]
    chart_data.add_series("预警猜对率 (%)", (89.1, 65.6, 86.2))
    chart_data.add_series("数值估准率 (%)", (83.2, 91.2, 46.7))
    chart_data.add_series("挑高风险排序分 (满分100)", (92.4, 73.9, 91.0))

    ch_shape = s4.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.82), Inches(1.84), Inches(6.4), Inches(3.98), chart_data
    )
    ch = ch_shape.chart
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    ch.legend.font.name = FONT_ZH
    ch.legend.font.size = Pt(10.5)
    ch.value_axis.maximum_scale = 100.0
    ch.value_axis.minimum_scale = 0.0
    ch.category_axis.tick_labels.font.name = FONT_ZH
    ch.category_axis.tick_labels.font.size = Pt(11.5)
    for idx, col in enumerate((BLUE, GREEN, AMBER)):
        ser = ch.series[idx]
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = col
        ser.has_data_labels = True
        ser.data_labels.font.size = Pt(9.5)
        ser.data_labels.number_format = "0.0"

    cards4 = [
        ("焊线拉力 · 预警主力", "准确率 89.1%", GREEN, "每报 10 次高风险警，约 9 次是真的偏低；下一批力值预测误差仅约 9%，可直接用于每天盯产线。"),
        ("金球推力 · 估数最准", "91.2% 误差很小", AMBER, "9 成以上抽检预测误差都很小（平均只差 7%）；搭配连续下滑监测，能及时抓出走下坡路的机台。"),
        ("固晶推力 · 排风险很准", "排序 91 分", BLUE, "能自动识别产品尺寸大小，哪怕车间刚切换了 30% 以上新产品，也能把最危险的机台排到最前面。"),
    ]
    for i, (t, badge, col, desc) in enumerate(cards4):
        y = 1.68 + i * 1.46
        _add_rect(s4, 7.6, y, 5.08, 1.34, fill=WHITE, line=LINE)
        _add_rect(s4, 7.6, y, 0.1, 1.34, fill=col, rounded=False)
        _add_text(s4, 7.82, y + 0.1, 3.2, 0.32, t, size=13, bold=True, color=NAVY)
        _add_rect(s4, 11.08, y + 0.1, 1.46, 0.3, fill=col)
        _add_text(s4, 11.08, y + 0.12, 1.46, 0.25, badge, size=9.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s4, 7.82, y + 0.48, 4.72, 0.78, desc, size=11, color=MUTED)

    _add_rect(s4, 0.65, 6.14, 12.03, 0.72, fill=GREEN_SOFT, line=RGBColor(0xBC, 0xE3, 0xCD))
    _add_text(
        s4,
        0.88,
        6.26,
        11.6,
        0.48,
        "重点说明：以上成绩完全靠车间现有质检数据跑出来，0 元硬件投入；未来如接上机台运行参数，准确率还能再上一个台阶。",
        size=12,
        bold=True,
        color=RGBColor(0x14, 0x53, 0x34),
    )
    _add_notes(s4, "用“闭卷考试”给运营解释准确率，大家秒懂：不吹 100%，但 9 成的提前预警准确率 + 0 元硬件投入，投入产出比非常有说服力。")

    # =========================================================================
    # Slide 5: Daily Scene 1 — Morning Patrol Push
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, 5, "四、日常用法（1/3）", "早班巡检：产线正常不打扰，有苗头才推工作群", "把质量人员从“每天早上翻系统找异常”彻底解放出来")

    flow = [
        ("每天早上自动扫描", "08:00 定时把全车间\n上百台机台过一遍", NAVY),
        ("聪明区分“要不要喊人”", "一切平稳 → 自动跳过\n发现苗头 → 启动深查", BLUE),
        ("30 秒整理好排查清单", "自动对比同款产品机台\n翻出厂里对应的操作规范", GREEN),
        ("直接推到企微 / 钉钉群", "值班主管与质量人员\n3 分钟看完就能派人去查", AMBER),
    ]
    for i, (ft, fd, fc) in enumerate(flow):
        x = 0.65 + i * 3.08
        _add_rect(s5, x, 1.75, 2.76, 1.6, fill=WHITE, line=fc, line_pt=1.8)
        _add_rect(s5, x, 1.75, 2.76, 0.44, fill=fc, rounded=False)
        _add_text(s5, x + 0.1, 1.82, 2.56, 0.3, ft, size=12, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s5, x + 0.12, 2.32, 2.52, 0.88, fd, size=11.5, color=INK, align=PP_ALIGN.CENTER)
        if i < 3:
            _add_text(s5, x + 2.78, 2.34, 0.28, 0.4, "→", size=20, bold=True, color=BLUE, align=PP_ALIGN.CENTER)

    _add_rect(s5, 0.65, 3.68, 5.8, 3.0, fill=RED_SOFT, line=RGBColor(0xEE, 0xC6, 0xC6))
    _add_text(s5, 0.9, 3.88, 5.3, 0.36, "以前：人工早巡", size=15.5, bold=True, color=RED)
    _add_text(
        s5,
        0.9,
        4.36,
        5.3,
        2.1,
        "• 每天早上手动登录系统翻查几十页记录，费时 40 分钟以上\n"
        "• 只盯着“不合格”看，容易放过正在下滑的隐患机台\n"
        "• 查到问题后还要截图、写消息、在群里 @ 人跟进",
        size=13,
        color=RGBColor(0x6B, 0x2B, 0x2B),
    )

    _add_rect(s5, 6.88, 3.68, 5.8, 3.0, fill=GREEN_SOFT, line=RGBColor(0xBC, 0xE3, 0xCD))
    _add_text(s5, 7.13, 3.88, 5.3, 0.36, "现在：自动巡检推送", size=15.5, bold=True, color=GREEN)
    _add_text(
        s5,
        7.13,
        4.36,
        5.3,
        2.1,
        "• 上班前系统已经帮全车间做完一轮“体检”\n"
        "• 没问题时不发无用消息，绝不给工作群制造刷屏噪音\n"
        "• 一旦有异常苗头，直接推送“哪台机 + 差多少 + 先查哪 3 步”",
        size=13,
        color=RGBColor(0x15, 0x53, 0x36),
    )
    _add_notes(s5, "强调“不刷屏、不打扰”：运营主管最烦群里天天弹一堆没用的提醒，我们专门做了智能分流，正常时静默跳过，有真苗头才带证据喊人。")

    # =========================================================================
    # Slide 6: Daily Scene 2 — Real Case 30-Second Diagnosis
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, 6, "四、日常用法（2/3）· 真实产线案例", "30 秒一眼分清：是“这台机台的毛病”还是“整批物料问题”？", "真实案例还原：报表还显示 100% 合格，系统提前把走坏的机台精准揪了出来")

    _add_rect(s6, 0.65, 1.7, 5.45, 5.05, fill=WHITE, line=LINE)
    _add_rect(s6, 0.65, 1.7, 5.45, 0.48, fill=NAVY, rounded=False)
    _add_text(s6, 0.85, 1.78, 5.0, 0.32, "真实案例：焊线机台 G02022474 提前预警", size=13.5, bold=True, color=WHITE)

    _add_rect(s6, 0.88, 2.38, 4.98, 1.48, fill=BLUE_SOFT, line=BLUE)
    _add_text(
        s6,
        1.05,
        2.5,
        4.65,
        1.28,
        "系统 30 秒自动给出的结论：\n这台机台虽然还没测出不合格，但已属于「单台明显退化」——\n最低力值只比红线高 1 克，且波动比平时放大了 2.3 倍，若不干预下一批极可能超标。",
        size=12,
        color=NAVY,
    )
    _add_text(
        s6,
        0.88,
        4.08,
        4.98,
        2.45,
        "系统顺手帮你省掉的 3 件繁琐工作：\n"
        "1. 自动把同款产品另外几台机台拉到一张表里对比\n"
        "2. 自动核查同一批金线、同一工单有没有一起出问题\n"
        "3. 自动翻出厂里规范，整理成 4 条按轻重缓急排序的排查清单\n"
        "→ 支持一键导出报告或打印发给现场班长",
        size=12,
        color=INK,
    )

    _add_rect(s6, 6.35, 1.7, 6.33, 2.6, fill=WHITE, line=LINE)
    _add_text(s6, 6.58, 1.85, 5.8, 0.32, "系统自动生成的「同款产品机台对比表」", size=14, bold=True, color=NAVY)
    tbl = s6.shapes.add_table(4, 5, Inches(6.58), Inches(2.28), Inches(5.88), Inches(1.8)).table
    for c, h in enumerate(["机台号", "最近最低值", "离红线余量", "波动倍数", "系统判断"]):
        _style_cell(tbl.cell(0, c), h, size=10.5, bold=True, color=NAVY, bg=BLUE_SOFT)
    trows = [
        ["G02022474 ★", "39.02 g", "仅余 4.8%", "放大 2.3 倍", "高风险"],
        ["G02024610", "39.01 g", "5.2%", "正常(0.66)", "一般关注"],
        ["G02024611", "46.18 g", "5.3%", "正常(0.71)", "一般关注"],
    ]
    for r_i, rv in enumerate(trows, 1):
        bg = RED_SOFT if r_i == 1 else WHITE
        for c, val in enumerate(rv):
            _style_cell(tbl.cell(r_i, c), val, size=10.5, bold=(r_i == 1), color=RED if (r_i == 1 and c in (0, 3, 4)) else INK, bg=bg)

    _add_rect(s6, 6.35, 4.5, 6.33, 2.25, fill=GREEN_SOFT, line=RGBColor(0xBC, 0xE3, 0xCD))
    _add_text(s6, 6.58, 4.66, 5.8, 0.34, "给现场的直接排查建议（一目了然）", size=14, bold=True, color=GREEN)
    _add_text(
        s6,
        6.58,
        5.08,
        5.88,
        1.5,
        "• 第一步：立即对 G02022474 加严抽检，确认波动放大是否继续\n"
        "• 第二步：核对该工单金线批号，确认其他机台是否受同一批料影响\n"
        "• 第三步：联动同款产品另外两台机台同步复核，防患于未然",
        size=12,
        color=RGBColor(0x14, 0x53, 0x34),
    )
    _add_notes(s6, "这是最能让运营眼前一亮的真实案例：不用讲任何技术原理，只看右边这张对比表，谁都能一眼看懂系统帮车间省了多少事、提前避了多大坑。")

    # =========================================================================
    # Slide 7: Daily Scene 3 — 1-Click Incident Report Draft
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, 7, "四、日常用法（3/3）", "确认真问题后，5 分钟一键生成规范异常报告初稿", "不用再熬 2–4 小时手工拼表格、翻工单、写异常改善单")

    steps7 = [
        ("1. 问题说清楚", "自动写明哪台机、哪款产品、偏低多少、谁负责跟进。"),
        ("2. 数据列出来", "自动附上同款产品各机台的实测对比表，有理有据不扯皮。"),
        ("3. 先把货围住", "自动查出受影响的工单和批次范围，给出加严抽检与隔离建议。"),
        ("4. 原因指方向", "结合厂里检验规范列出 Top 3 重点排查方向，提示现场逐项核实。"),
        ("5. 改善定标准", "写明复测多少卡、达到什么标准才能恢复正常生产，直接导出发单。"),
    ]
    for i, (st, sd) in enumerate(steps7):
        x = 0.65 + i * 2.44
        _add_rect(s7, x, 1.82, 2.28, 3.55, fill=WHITE, line=LINE)
        _add_rect(s7, x, 1.82, 2.28, 0.56, fill=NAVY_MID if i % 2 == 0 else BLUE, rounded=False)
        _add_text(s7, x + 0.12, 1.93, 2.04, 0.34, st, size=12.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s7, x + 0.16, 2.58, 1.96, 2.5, sd, size=12, color=INK)

    _add_rect(s7, 0.65, 5.7, 12.03, 1.05, fill=AMBER_SOFT, line=RGBColor(0xEB, 0xD2, 0x9F))
    _add_text(
        s7,
        0.92,
        5.88,
        11.5,
        0.7,
        "操作极简：现场确认异常后点一下「确认真异常」→ 再点「一键生成报告初稿」，\n5 分钟得到完整规范初稿，工程师只需补充现场实测结论就能直接归档发单（兼容企业标准 8D 格式）。",
        size=13,
        bold=True,
        color=RGBColor(0x7A, 0x4E, 0x08),
    )
    _add_notes(s7, "运营非常看重跨部门沟通效率和标准化文档。这个功能让质量人员把时间花在“去现场解决问题”，而不是花在“坐在电脑前写报告”。")

    # =========================================================================
    # Slide 8: Why It Won't Gather Dust (Closed Loop + ROI)
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    _add_header(s8, 8, "五、怎么保证“越用越顺手、不会闲置”？", "三大闭环机制：不瞎报警、自动更新、成效看得见", "提前解决了很多车间数字化系统“上线热闹一周、三个月没人看”的老毛病")

    loops = [
        ("现场随手标一下，系统就记住", BLUE, [
            "• 遇到刚换耗材磨合、或已经调好机的情况，点一下「误报/已处置」",
            "• 48 小时内系统自动降噪，不再反复发警打扰工作群",
            "• 备注自动存进团队共享经验库，换班同事也能一眼看到背景",
        ]),
        ("换了新产品，系统自动跟着更新", GREEN, [
            "• 支持设定每周凌晨自动用最新产线数据自我更新（完全避开生产高峰）",
            "• 产线切换新产品、新线材时，预测自动跟上，不会越用越不准",
            "• 后台自动保留历次更新的准确率记录，效果透明可查",
        ]),
        ("值不值得用，首页自带「成效账本」", AMBER, [
            "• 首页顶部直接展示近 7 天 / 近 30 天运行成效",
            "• 清晰记录：核查了几次、确认真问题几次、有效率多高、自动巡检省了多少人工",
            "• 运营主管随时打开看一眼，系统价值清清楚楚",
        ]),
    ]
    for i, (lt, col, blts) in enumerate(loops):
        x = 0.65 + i * 4.12
        _add_rect(s8, x, 1.78, 3.82, 4.9, fill=WHITE, line=LINE)
        _add_rect(s8, x, 1.78, 3.82, 0.14, fill=col, rounded=False)
        _add_text(s8, x + 0.22, 2.08, 3.38, 0.62, lt, size=16, bold=True, color=NAVY)
        _add_text(s8, x + 0.22, 2.86, 3.38, 3.6, "\n\n".join(blts), size=12.5, color=INK)

    _add_notes(s8, "运营负责人最怕花精力推一个新工具，最后变成鸡肋。这一页直接告诉他们：不瞎报警、不用人工维护、每个月成效明明白白算在首页上。")

    # =========================================================================
    # Slide 9: 4 Concerns & Cost-Benefit Math
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    _add_header(s9, 9, "六、安全顾虑与投入产出账", "零停线风险、0 元硬件投入，算得清的提效账", "既让 IT 和生产部门放心，也让管理层看得见实打实的投入产出")

    # Left: 4 Reassurances
    _add_text(s9, 0.65, 1.65, 5.6, 0.34, "先打消 4 个最大顾虑", size=15, bold=True, color=NAVY)
    faqs = [
        ("会不会影响正常生产？", "绝对不会！只读质检数据，不改系统单据，也不控制机台。"),
        ("数据会不会外泄？", "整套系统装在公司内网服务器，敏感条码自动脱敏，分权管理。"),
        ("要不要买新硬件？", "不用！直接复用现有内网服务器与质检数据，0 元硬件成本。"),
        ("一线员工学得会吗？", "像发微信一样打字提问，或在预警榜点按钮即可，10 分钟上手。"),
    ]
    for i, (q, a) in enumerate(faqs):
        y = 2.08 + i * 1.18
        _add_rect(s9, 0.65, y, 5.55, 1.04, fill=WHITE, line=LINE)
        _add_rect(s9, 0.65, y, 0.1, 1.04, fill=BLUE, rounded=False)
        _add_text(s9, 0.88, y + 0.1, 5.15, 0.3, q, size=12.5, bold=True, color=NAVY)
        _add_text(s9, 0.88, y + 0.44, 5.15, 0.52, a, size=11.5, color=MUTED)

    # Right: ROI Table
    _add_text(s9, 6.48, 1.65, 6.2, 0.34, "一个车间（4 名质量人员）的效率账", size=15, bold=True, color=NAVY)
    t9 = s9.shapes.add_table(6, 3, Inches(6.48), Inches(2.08), Inches(6.2), Inches(4.58)).table
    t9.columns[0].width = Inches(1.85)
    t9.columns[1].width = Inches(2.0)
    t9.columns[2].width = Inches(2.35)
    for c, h in enumerate(["日常事项", "现在", "上线后"]):
        _style_cell(t9.cell(0, c), h, size=12, bold=True, color=WHITE, bg=NAVY)
    r9 = [
        ["早班全车间巡检", "40 分钟 / 天", "3 分钟看群预警"],
        ["查一台异常机台", "30–60 分钟", "30 秒出对比表"],
        ["写异常改善报告", "2–4 小时", "5 分钟自动出初稿"],
        ["发现异常的时机", "爆出不合格后", "提前 1–3 天拦截"],
        ["试点硬件投入", "—", "0 元（零硬件改造）"],
    ]
    for r_i, rv in enumerate(r9, 1):
        bg = WHITE if r_i % 2 == 1 else BG
        for c, val in enumerate(rv):
            _style_cell(t9.cell(r_i, c), val, size=12, bold=(c in (0, 2)), color=GREEN if c == 2 else INK, bg=bg)

    _add_notes(s9, "这一页帮运营领导给老板和 IT 交代：零风险、不花钱买硬件、一线 10 分钟学会，而且光算工时和少报废一次批量货，回报就远超投入。")

    # =========================================================================
    # Slide 10: 2-Week Low-Risk Pilot Plan
    # =========================================================================
    s10 = prs.slides.add_slide(blank)
    _set_bg(s10, NAVY)
    _add_rect(s10, 0, 0, 0.22, 7.5, fill=GREEN, rounded=False)
    _add_text(s10, 0.78, 0.56, 7.0, 0.32, "七、怎么低风险先试起来？", size=12, bold=True, color=CYAN)
    _add_text(s10, 0.78, 0.94, 11.8, 0.65, "建议先选 1 个车间试跑 2 周，好用再推广、不划算零损失", size=27, bold=True, color=WHITE)

    pilots = [
        ("第 1–2 天", "装进内网连上数据", "装在现有内网服务器\n接通只读质检数据\n绑定企微/钉钉工作群"),
        ("第 3–4 天", "导入厂里作业规范", "上传 3–5 份车间现有\n检验规范与排查经验\n系统完成首次学习"),
        ("第 5–11 天", "一线日常试跑 1 周", "2–3 名质量同事每天用\n看早班群提醒、点核查\n试用一键出报告初稿"),
        ("第 12–14 天", "拉成效看板复盘", "看两周拦截了多少真问题\n算清省下多少人工工时\n用真实数据决定全厂推广"),
    ]
    for i, (day, pt, pd) in enumerate(pilots):
        x = 0.78 + i * 3.0
        _add_rect(s10, x, 1.98, 2.8, 2.65, fill=NAVY_MID, line=RGBColor(0x2F, 0x5A, 0x88))
        _add_rect(s10, x + 0.18, 2.18, 1.25, 0.34, fill=BLUE)
        _add_text(s10, x + 0.18, 2.22, 1.25, 0.26, day, size=11, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s10, x + 0.18, 2.68, 2.44, 0.4, pt, size=14.5, bold=True, color=WHITE)
        _add_text(s10, x + 0.18, 3.16, 2.44, 1.3, pd, size=11.8, color=RGBColor(0xCF, 0xDF, 0xEE))

    _add_rect(s10, 0.78, 4.98, 11.8, 1.62, fill=RGBColor(0x12, 0x3C, 0x4E), line=GREEN, line_pt=1.5)
    _add_text(s10, 1.08, 5.18, 11.2, 0.38, "下一步动作：现在就可以现场演示 5 分钟真数据效果", size=16.5, bold=True, color=RGBColor(0x6E, 0xE7, 0xB7))
    _add_text(
        s10,
        1.08,
        5.65,
        11.2,
        0.78,
        "1. 现场看一眼全车间 125 台次实时预警榜   →   2. 点一台高风险机台，30 秒看它怎么查原因\n"
        "3. 点一下「确认真异常」，看它怎么一键出异常报告   →   4. 确认试跑车间与 2–3 位试用同事名单",
        size=13,
        color=WHITE,
    )
    _add_text(s10, 11.6, 7.05, 1.0, 0.28, "10 / 10", size=9.5, bold=True, color=RGBColor(0x94, 0xB0, 0xCC), align=PP_ALIGN.RIGHT)
    _add_notes(s10, "收尾非常轻松：不让领导一次性做大决定，只要批一个车间、2-3 个同事试跑两周，两周后看真实数据决定要不要推广。")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "quality-ai-copilot-pitch.pptx"
    saved = build_deck(target)
    print(f"Generated: {saved} ({saved.stat().st_size:,} bytes)")
