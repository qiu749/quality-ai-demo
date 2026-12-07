"""生成面向业务运营的 12 页「产品推介 + 8 大功能详细说明书」汇报 PPT（通俗大白话、零技术工艺黑话、可编辑图表表格与演讲备注）。"""

from __future__ import annotations

from pathlib import Path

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
BG = RGBColor(0xF8, 0xFA, 0xFC)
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
        p.space_after = Pt(4.5)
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
    _add_text(slide, 0.65, 0.26, 9.5, 0.3, tag, size=11, bold=True, color=BLUE)
    _add_text(slide, 0.65, 0.56, 12.0, 0.52, title, size=24, bold=True, color=NAVY)
    if subtitle:
        _add_text(slide, 0.65, 1.1, 12.0, 0.36, subtitle, size=12.8, color=MUTED)
    _add_text(slide, 0.65, 7.08, 9.5, 0.28, "产线 AI 质量助理 · 产品推介与详细功能说明书（运营通俗版）", size=9.5, color=MUTED)
    _add_text(slide, 11.8, 7.08, 0.9, 0.28, f"{page_no:02d} / 12", size=9.5, bold=True, color=MUTED, align=PP_ALIGN.RIGHT)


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
    _add_rect(s1, 0.78, 0.72, 6.1, 0.38, fill=NAVY_MID, line=RGBColor(0x3B, 0x82, 0xF6))
    _add_text(s1, 0.94, 0.78, 5.8, 0.28, "产品推介 + 全功能说明书（运营通俗版） · 0 元硬件 · 零停产风险", size=11.5, bold=True, color=CYAN)
    _add_text(s1, 0.78, 1.38, 11.6, 1.35, "产线 AI 质量助理\n给工厂配一位 24 小时「智能体检医生」", size=38, bold=True, color=WHITE)

    _add_rect(s1, 0.78, 2.95, 11.7, 1.15, fill=NAVY_MID, line=RGBColor(0x6E, 0xE7, 0xB7), line_pt=1.5)
    _add_text(
        s1,
        1.02,
        3.12,
        11.2,
        0.85,
        "一秒听懂：就像人的血压还没到高血压标准，但连着 3 天都在往高压线爬——普通体检单还写着“正常”，\n我们的 AI 医生却能提前 1–3 天拉响警报，30 秒帮你查清原因，还顺手把处理报告写好。",
        size=14.5,
        color=WHITE,
    )

    kpis = [
        ("提前 1–3 天", "在还没做出次品前\n先拦下变差的机器", RGBColor(0x6E, 0xE7, 0xB7)),
        ("省 70% 时间", "以前查 1 小时写半天\n现在几十秒自动搞定", CYAN),
        ("约 9 成准度", "真实历史数据盲测\n报 10 次约 9 次真偏低", RGBColor(0x6E, 0xE7, 0xB7)),
        ("8 大现成模块", "预警/排查/巡检/知识库\n全部做完，拎包试跑", CYAN),
    ]
    for i, (val, desc, col) in enumerate(kpis):
        x = 0.78 + i * 2.98
        _add_rect(s1, x, 4.48, 2.8, 1.72, fill=NAVY_MID, line=RGBColor(0x33, 0x5E, 0x8A))
        _add_text(s1, x + 0.18, 4.68, 2.44, 0.5, val, size=27, bold=True, color=col)
        _add_text(s1, x + 0.18, 5.28, 2.44, 0.75, desc, size=12, color=RGBColor(0xD8, 0xE6, 0xF5))

    _add_text(s1, 0.78, 6.75, 11.8, 0.3, "上篇：为什么值得上（1–4 页）  |  中篇：8 大功能详细说明书（5–9 页）  |  下篇：安全算账与两周试跑（10–12 页）", size=11, color=RGBColor(0x94, 0xB0, 0xCC))
    _add_notes(s1, "开场用 15 秒讲清这份材料的结构：先用 3 分钟讲清为什么要上、准不准，再带大家逐个看系统里已经做好的 8 大功能，最后算清账和两周试跑计划。")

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
        _add_rect(s2, x, 1.75, 2.86, 3.85, fill=WHITE, line=LINE)
        _add_rect(s2, x, 1.75, 2.86, 0.1, fill=RED, rounded=False)
        _add_rect(s2, x + 0.2, 2.02, 1.15, 0.34, fill=RED_SOFT)
        _add_text(s2, x + 0.2, 2.06, 1.15, 0.26, tag, size=11, bold=True, color=RED, align=PP_ALIGN.CENTER)
        _add_text(s2, x + 0.2, 2.52, 2.46, 0.5, title, size=16.5, bold=True, color=NAVY)
        _add_text(s2, x + 0.2, 3.12, 2.46, 2.25, desc, size=12.8, color=MUTED)

    _add_rect(s2, 0.65, 5.9, 12.03, 0.88, fill=BLUE_SOFT, line=BLUE)
    _add_text(s2, 0.9, 6.08, 11.5, 0.55, "我们想解决的很简单：帮公司少报废一批货、帮员工每天省下 2 小时做表时间、把老师傅的经验留在系统里。", size=14.5, bold=True, color=NAVY)
    _add_notes(s2, "四个痛点对应四笔账：少赔钱、省人效、留经验、看得见成效。")

    # =========================================================================
    # Slide 3: Real Story
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, 3, "上篇 · 真实案例（2/3）", "报表明明写着“100% 合格”，它怎么提前防住一次批量事故？", "用最近公司真实数据里的案例，10 秒看懂它比人工厉害在哪")

    _add_rect(s3, 0.65, 1.75, 5.8, 4.9, fill=WHITE, line=LINE)
    _add_rect(s3, 0.65, 1.75, 5.8, 0.52, fill=NAVY, rounded=False)
    _add_text(s3, 0.88, 1.85, 5.3, 0.32, "真实发生的 3 步拦截过程", size=14.5, bold=True, color=WHITE)
    _add_text(
        s3,
        0.9,
        2.48,
        5.3,
        3.95,
        "1. 按老办法没人会管：\n   1 号机器当周抽检报表全部显示“合格”，完全看不出异常。\n\n"
        "2. AI 助理提前亮红灯：\n   系统发现它最近波动比平时大了 2 倍多，眼看就要跌破合格底线！\n\n"
        "3. 30 秒查明不是原材料问题：\n   点一下「AI 排查」，自动对比做同款产品的 2 号、3 号机器——另两台都很稳，唯独 1 号机掉链子。\n\n"
        "结果：现场提前检查 1 号机，在做出残次品前就把隐患掐灭！",
        size=13,
        color=INK,
    )

    _add_rect(s3, 6.72, 1.75, 5.96, 4.9, fill=WHITE, line=LINE)
    _add_text(s3, 6.98, 1.95, 5.4, 0.36, "系统 30 秒自动拉出的「同款产品 3 台机器对比」", size=14.5, bold=True, color=NAVY)
    machines = [
        ("🚨 1 号机器（提前亮红灯）", "高风险 · 波动放大 2.3 倍", 4.6, RED, RED_SOFT, "虽然还没不合格，但已贴近底线，优先排查！"),
        ("✅ 2 号对照机器（同款产品）", "状态平稳 · 正常范围", 1.7, GREEN, GREEN_SOFT, "波动正常，说明不是原材料批次问题"),
        ("✅ 3 号对照机器（同款产品）", "状态平稳 · 正常范围", 1.5, GREEN, GREEN_SOFT, "一眼对比出差距，30 秒顶人工 1 小时做表"),
    ]
    for i, (mn, ms, bw, col, soft, mnote) in enumerate(machines):
        y = 2.52 + i * 1.32
        _add_rect(s3, 6.98, y, 5.42, 1.15, fill=soft, line=col if i == 0 else LINE)
        _add_text(s3, 7.16, y + 0.1, 3.1, 0.3, mn, size=12.5, bold=True, color=NAVY)
        _add_text(s3, 10.1, y + 0.1, 2.15, 0.3, ms, size=11, bold=True, color=col, align=PP_ALIGN.RIGHT)
        _add_rect(s3, 7.16, y + 0.48, 5.05, 0.18, fill=WHITE, rounded=True)
        _add_rect(s3, 7.16, y + 0.48, bw, 0.18, fill=col, rounded=True)
        _add_text(s3, 7.16, y + 0.74, 5.05, 0.3, mnote, size=11, color=MUTED)
    _add_notes(s3, "这个真实小故事是全场最好懂的一页，讲完右边的对比图，大家立刻就能明白“提前防次品 + 自动对比”有多实用。")

    # =========================================================================
    # Slide 4: Proof (5,500 Real Records Blind Test)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    _add_header(s4, 4, "上篇 · 实际准不准（3/3）", "已用公司 5,500 条真实历史记录做过“遮答案盲猜测试”", "挡住最后几天的真实结果让系统自己猜，不拿假数据充数")

    _add_rect(s4, 0.65, 1.72, 6.5, 4.85, fill=WHITE, line=LINE)
    chart_data = CategoryChartData()
    chart_data.categories = ["核心工序一\n(主力预警)", "核心工序二\n(数值预测)", "核心工序三\n(新款式排险)"]
    chart_data.add_series("实测表现 (%)", (89.1, 91.2, 91.0))

    ch_shape = s4.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.85), Inches(1.92), Inches(6.1), Inches(4.45), chart_data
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
        y = 1.72 + i * 1.66
        _add_rect(s4, 7.42, y, 5.26, 1.5, fill=WHITE, line=LINE)
        _add_rect(s4, 7.42, y, 0.12, 1.5, fill=col, rounded=False)
        _add_text(s4, 7.72, y + 0.16, 4.8, 0.36, pt, size=15, bold=True, color=col)
        _add_text(s4, 7.72, y + 0.58, 4.8, 0.82, pd, size=12, color=MUTED)
    _add_notes(s4, "用真实数据证明不是空谈，接下来就带大家翻一遍产品功能说明书，看看系统里具体有哪些模块。")

    # =========================================================================
    # Slide 5: Feature Manual Overview — All 8 Modules Map
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, 5, "中篇 · 产品功能说明书（总览）", "系统全景地图：已开发完成的 8 大现成功能模块", "不是概念原型，以下 8 个界面模块全部已上线跑通，拎包即可试跑")

    mods = [
        ("01 智能分析", "对话式 AI 助理", "打字提问 30 秒查数据、出定制报告，一键导出 PDF。", BLUE),
        ("02 预测预警", "红绿灯榜 + 效果账本", "按风险排序，一键排查/核查/出异常报告，自带 ROI 账本。", GREEN),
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
        y = 1.78 + r * 2.52
        _add_rect(s5, x, y, 2.86, 2.3, fill=WHITE, line=LINE)
        _add_rect(s5, x, y, 2.86, 0.44, fill=col, rounded=False)
        _add_text(s5, x + 0.14, y + 0.08, 2.58, 0.3, mt, size=13, bold=True, color=WHITE)
        _add_text(s5, x + 0.16, y + 0.56, 2.54, 0.32, msub, size=13, bold=True, color=NAVY)
        _add_text(s5, x + 0.16, y + 0.94, 2.54, 1.25, mdesc, size=11.5, color=MUTED)
    _add_notes(s5, "这一页是整套系统的功能地图。接下来 4 页我们把这 8 个模块分成 4 组，逐个讲清楚“点哪里、怎么用、省多少事”。")

    # =========================================================================
    # Slide 6: Modules 1 & 2 — Smart Chat Analysis + Live Forecast Workbench
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, 6, "中篇 · 功能说明书（模块 01 & 02）", "日常最高频的两块屏幕：「智能分析」与「预测预警」", "一个负责“有事直接问”，一个负责“全车间机器自动排队体检”")

    # Left: Module 1
    _add_rect(s6, 0.65, 1.72, 5.85, 5.0, fill=WHITE, line=LINE)
    _add_rect(s6, 0.65, 1.72, 5.85, 0.54, fill=BLUE, rounded=False)
    _add_text(s6, 0.88, 1.82, 5.4, 0.34, "模块 01 · 智能分析（首页对话窗）", size=15, bold=True, color=WHITE)
    _add_text(
        s6,
        0.88,
        2.44,
        5.4,
        4.1,
        "• 像微信聊天一样提问：\n  直接打字“今天哪台机器最危险”“帮我对比同款产品各机器”，无需懂复杂菜单。\n\n"
        "• 按问题自动出定制报告：\n  问单台出单机排查单，问整体出车间简报，带核心数字卡、对比表和排查清单。\n\n"
        "• 一键带走成果：\n  报告顶部支持「导出文档」「打印 / 存 PDF」「沉淀为长期记忆」。\n\n"
        "• 支持连续追问：\n  看完结论可以顺着追问“波及哪些批次”，长对话自动精简不卡顿。",
        size=12.5,
        color=INK,
    )

    # Right: Module 2
    _add_rect(s6, 6.83, 1.72, 5.85, 5.0, fill=WHITE, line=LINE)
    _add_rect(s6, 6.83, 1.72, 5.85, 0.54, fill=GREEN, rounded=False)
    _add_text(s6, 7.06, 1.82, 5.4, 0.34, "模块 02 · 预测预警工作台（核心主打）", size=15, bold=True, color=WHITE)
    _add_text(
        s6,
        7.06,
        2.44,
        5.4,
        4.1,
        "• 顶部「效果账本」（近 7 / 30 天）：\n  一眼看清核查了几次、真问题比例、自动巡检省了多少人工。\n\n"
        "• 实时机台红黄绿预警榜：\n  自动把快出次品的机器排到第一名；支持按机台号/型号秒搜筛选。\n\n"
        "• 每行 3 个一键快捷按钮：\n  ①「AI 排查」30 秒查原因  ②「现场核查」标真问题或误报\n  ③「生成异常报告初稿」真问题 5 分钟自动成稿。\n\n"
        "• 自动更新不老化：\n  点右上角可设每周凌晨自动学习最新产线数据，并保留历次准度记录。",
        size=12.5,
        color=INK,
    )
    _add_notes(s6, "这两个页面是员工每天打开最多的界面：进系统先看预测预警榜有没有红灯，有红灯就点「AI 排查」或「现场核查」，真有问题顺手点「生成异常报告初稿」。")

    # =========================================================================
    # Slide 7: Modules 3 & 4 — Scheduled Patrol & Risk Ledger
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, 7, "中篇 · 功能说明书（模块 03 & 04）", "无人值守与问题闭环：「自动巡检」与「风险事件台账」", "让异常主动找人，且每条异常都有头有尾、绝不漏跟")

    _add_rect(s7, 0.65, 1.72, 5.85, 5.0, fill=WHITE, line=LINE)
    _add_rect(s7, 0.65, 1.72, 5.85, 0.54, fill=GREEN, rounded=False)
    _add_text(s7, 0.88, 1.82, 5.4, 0.34, "模块 03 · 自动巡检（定时体检 + 群推送）", size=15, bold=True, color=WHITE)
    _add_text(
        s7,
        0.88,
        2.44,
        5.4,
        4.1,
        "• 自由设排班：\n  支持每天（如早 8 点）、每周或每隔几小时定时跑一遍全车间。\n\n"
        "• 智能不刷屏（高风险才喊人）：\n  开启「高风险雷达触发」后，产线平稳直接安静跳过；检出真隐患才启动 AI 深查。\n\n"
        "• 直推企业微信 / 钉钉 / 飞书群：\n  自动识别群机器人格式，把“哪台机 + 差多少 + 先查哪 3 步”发到值班群，支持一键测试推送。\n\n"
        "• 历次巡检全归档：\n  每次运行结果、完整报告可随时回看，支持手动立即执行。",
        size=12.5,
        color=INK,
    )

    _add_rect(s7, 6.83, 1.72, 5.85, 5.0, fill=WHITE, line=LINE)
    _add_rect(s7, 6.83, 1.72, 5.85, 0.54, fill=AMBER, rounded=False)
    _add_text(s7, 7.06, 1.82, 5.4, 0.34, "模块 04 · 风险事件（统一跟踪台账）", size=15, bold=True, color=WHITE)
    _add_text(
        s7,
        7.06,
        2.44,
        5.4,
        4.1,
        "• 自动汇集、绝不漏项：\n  自动把定时巡检与日常分析查出的异常归集到一张总表里。\n\n"
        "• 相同问题自动合并计数：\n  同一台机器连续 3 天异常，自动合并成 1 条并提示“反复出现 3 次 / 已恶化”，告别满屏重复告警。\n\n"
        "• 状态清晰流转：\n  支持「待确认 / 跟进中 / 已解决 / 已忽略」状态切换，责任清晰。\n\n"
        "• 一键接力深查：\n  点开任意一条风险记录，可一键带入首页让 AI 接着往下追查。",
        size=12.5,
        color=INK,
    )
    _add_notes(s7, "自动巡检解决“没人盯着看”，风险台账解决“报完警没人跟进”，两者配合形成完整的异常闭环。")

    # =========================================================================
    # Slide 8: Modules 5, 6, 7 — Knowledge Base, Skills, Long-Term Memory
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    _add_header(s8, 8, "中篇 · 功能说明书（模块 05、06、07）", "把公司资产装进系统：「知识库」「技能库」「长期记忆」", "解决“新人不会查、老员工离职带走经验、系统不懂本厂规矩”三大难题")

    tri = [
        ("模块 05 · 企业知识库", "按咱们厂自己的规范干活", BLUE, [
            "• 直接上传厂里现成的作业规范、检验标准、历史故障案例（支持 PDF 含表格/扫描件、Word、文本）",
            "• AI 排查异常时自动翻阅并引用，注明出处，不说空洞外行话",
            "• 不同车间文档彼此隔离，随时可搜、可替换、可删除",
        ]),
        ("模块 06 · 分析技能库", "固化好用的标准套路", NAVY_MID, [
            "• 内置常用分析模板（产线体检、良率排查、设备对比、交接班简报）",
            "• 业务主管说一句话，AI 自动生成可复用的新分析模板",
            "• 涉及定时建任务或敏感动作，强制弹出「人工审批」按钮确认才执行",
        ]),
        ("模块 07 · 长期记忆库", "越用越懂车间、48h 防骚扰", GREEN, [
            "• 预警榜点一下「误报/已修好」或聊天叮嘱背景，自动存进长期记忆",
            "• 误报/已修好的机器 48 小时内自动降噪，不再反复打扰工作群",
            "• 区分「个人私密偏好」与「团队共享经验」，每条随时可改可删",
        ]),
    ]
    for i, (tt, tsub, col, blts) in enumerate(tri):
        x = 0.65 + i * 4.12
        _add_rect(s8, x, 1.75, 3.82, 4.95, fill=WHITE, line=LINE)
        _add_rect(s8, x, 1.75, 3.82, 0.85, fill=col, rounded=False)
        _add_text(s8, x + 0.2, 1.84, 3.42, 0.32, tt, size=14.5, bold=True, color=WHITE)
        _add_text(s8, x + 0.2, 2.18, 3.42, 0.3, tsub, size=11.5, color=RGBColor(0xE0, 0xEC, 0xFA))
        _add_text(s8, x + 0.2, 2.8, 3.42, 3.7, "\n\n".join(blts), size=12, color=INK)
    _add_notes(s8, "这三个模块是让系统从“通用工具”变成“咱们公司专属专家”的关键：知识库放公司文档、技能库放标准写法、长期记忆放车间日常经验和老师傅诀窍。")

    # =========================================================================
    # Slide 9: Module 8 + Role Guide
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    _add_header(s9, 9, "中篇 · 功能说明书（模块 08 & 角色分工）", "「用户与审计」安全管控 + 不同岗位每天怎么用", "权限清清楚楚、操作全留痕，各岗位 10 分钟就能上手")

    # Top strip: Module 8
    _add_rect(s9, 0.65, 1.65, 12.03, 1.38, fill=WHITE, line=NAVY_MID, line_pt=1.2)
    _add_rect(s9, 0.65, 1.65, 0.16, 1.38, fill=NAVY, rounded=False)
    _add_text(s9, 0.98, 1.76, 11.4, 0.32, "模块 08 · 用户与审计（企业级安全管控）", size=14.5, bold=True, color=NAVY)
    _add_text(
        s9,
        0.98,
        2.14,
        11.4,
        0.76,
        "• 4 级岗位分权（只读查看 / 一线员工 / 主管 / 管理员）+ 车间隔离      • 首次登录强制改密 + 输错多次自动锁定 + 离职一键踢下线\n"
        "• 全量操作审计日志（登录、核查、改计划、更新模型全可追溯）           • 全栈部署在公司内网，敏感条码自动隐藏，对生产系统只看不改",
        size=11.8,
        color=INK,
    )

    # Bottom table: Role quick guide
    _add_text(s9, 0.65, 3.22, 11.0, 0.34, "不同岗位日常使用速查表", size=14.5, bold=True, color=NAVY)
    rtbl = s9.shapes.add_table(5, 4, Inches(0.65), Inches(3.62), Inches(12.03), Inches(3.15)).table
    rtbl.columns[0].width = Inches(1.9)
    rtbl.columns[1].width = Inches(2.5)
    rtbl.columns[2].width = Inches(4.53)
    rtbl.columns[3].width = Inches(3.1)
    for c, h in enumerate(["岗位角色", "最常用模块", "每天实际动作", "最直接的好处"]):
        _style_cell(rtbl.cell(0, c), h, size=11.5, bold=True, color=WHITE, bg=NAVY)
    rrows = [
        ["运营 / 管理层", "效果账本、巡检简报", "每天 2 分钟看群推送；每周看首页效果账本", "随时掌控风险与投入产出"],
        ["车间主管 / 班长", "预测预警榜、AI 排查", "看到红灯点「AI 排查」，照清单派人点检", "提前拦报废，少救火少加班"],
        ["一线质量同事", "智能分析、核查、8D 初稿", "点真问题/误报；真问题一键生成报告初稿", "每天省 1–2 小时做表写文档"],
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
        y = 1.75 + r * 2.55
        _add_rect(s10, x, y, 5.85, 2.3, fill=WHITE, line=LINE)
        _add_rect(s10, x, y, 0.12, 2.3, fill=col, rounded=False)
        _add_text(s10, x + 0.3, y + 0.28, 5.3, 0.4, st, size=17, bold=True, color=NAVY)
        _add_text(s10, x + 0.3, y + 0.82, 5.3, 1.25, sd, size=13, color=MUTED)
    _add_notes(s10, "把安全、成本、隐私、维护四大顾虑一次性讲透，扫清立项前的最后障碍。")

    # =========================================================================
    # Slide 11: Simple ROI Math
    # =========================================================================
    s11 = prs.slides.add_slide(blank)
    _add_header(s11, 11, "下篇 · 算清投入产出（2/3）", "1 个车间上线后，每天省下的人力与防住的风险", "按 1 个车间 4 位质量同事的日常工作保守测算")

    tbl = s11.shapes.add_table(6, 4, Inches(0.65), Inches(1.78), Inches(12.03), Inches(3.85)).table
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

    _add_rect(s11, 0.65, 5.9, 12.03, 0.88, fill=GREEN_SOFT, line=GREEN)
    _add_text(
        s11,
        0.92,
        6.06,
        11.5,
        0.56,
        "首页自带「效果账本」：近 7 天 / 30 天拦了几个真问题、省了多少次人工巡检，运营随时打开一看就清楚，绝不糊涂花钱。",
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
        ("第 12–14 天", "看账本决定推广", "打开首页「效果账本」\n看真拦截数和省下工时\n好用再推广，零试错成本"),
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
        "系统 8 大模块已全部就绪，现在即可花 5 分钟现场演示：\n"
        "① 看实时红黄绿预警榜与效果账本   →   ② 点一台机器 30 秒查清原因   →   ③ 一键生成异常报告初稿",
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
