"""生成 Quality AI Copilot 12 页高管汇报型 PPT（原生可编辑图形、表格、图表与演讲者备注）。"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# 配色体系（与官网彩页 HTML 保持一致）
NAVY = RGBColor(0x0F, 0x29, 0x42)
NAVY_MID = RGBColor(0x16, 0x3A, 0x5F)
BLUE = RGBColor(0x1D, 0x5B, 0x9B)
BLUE_SOFT = RGBColor(0xEE, 0xF4, 0xFB)
CYAN = RGBColor(0x7D, 0xD3, 0xFC)
EMERALD = RGBColor(0x14, 0x7A, 0x4B)
EMERALD_SOFT = RGBColor(0xE8, 0xF6, 0xEE)
AMBER = RGBColor(0xB9, 0x77, 0x0E)
AMBER_SOFT = RGBColor(0xFE, 0xF6, 0xE7)
RED = RGBColor(0xC0, 0x39, 0x2B)
RED_SOFT = RGBColor(0xFD, 0xEE, 0xEE)
INK = RGBColor(0x17, 0x20, 0x2E)
MUTED = RGBColor(0x5B, 0x67, 0x78)
LINE = RGBColor(0xDD, 0xE5, 0xEF)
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
        p.space_after = Pt(4)
        run = p.add_run()
        run.text = line
        run.font.name = FONT_ZH
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return tb


def _add_header(slide, page_no: int, tag: str, title: str, subtitle: str = "") -> None:
    _set_bg(slide, BG)
    # 顶部细饰条
    _add_rect(slide, 0, 0, 13.333, 0.08, fill=NAVY, rounded=False)
    _add_text(slide, 0.65, 0.28, 8.0, 0.3, tag.upper(), size=10.5, bold=True, color=BLUE)
    _add_text(slide, 0.65, 0.56, 11.4, 0.52, title, size=24, bold=True, color=NAVY)
    if subtitle:
        _add_text(slide, 0.65, 1.08, 11.8, 0.36, subtitle, size=12.5, color=MUTED)
    # 页脚
    _add_text(
        slide,
        0.65,
        7.08,
        9.0,
        0.28,
        "Quality AI Copilot · 制造业智能质量预测与根因排查助手（真实 MOM 只读 · 私有化部署）",
        size=9.5,
        color=MUTED,
    )
    _add_text(slide, 11.8, 7.08, 0.9, 0.28, f"{page_no:02d} / 12", size=9.5, bold=True, color=MUTED, align=PP_ALIGN.RIGHT)


def _add_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def _style_table_cell(cell, text: str, *, size: float = 11.5, bold: bool = False, color: RGBColor = INK, bg: RGBColor | None = None, align=PP_ALIGN.LEFT):
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    if bg is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = bg
    tf = cell.text_frame
    tf.word_wrap = True
    tf.margin_left = Pt(8)
    tf.margin_right = Pt(8)
    tf.margin_top = Pt(5)
    tf.margin_bottom = Pt(5)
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
    _add_rect(s1, 0.75, 0.75, 4.9, 0.38, fill=NAVY_MID, line=RGBColor(0x3B, 0x6E, 0xA5))
    _add_text(s1, 0.9, 0.81, 4.7, 0.3, "LED 封装 / 离散制造产线实战版 · 真实 MOM 只读对接", size=11, bold=True, color=CYAN)
    _add_text(s1, 0.75, 1.45, 11.5, 1.35, "Quality AI Copilot\n把“事后救火”变成“事前拦漂移”", size=38, bold=True, color=WHITE)
    _add_text(
        s1,
        0.75,
        3.0,
        10.6,
        0.95,
        "融合「确定性 ML 过程预测雷达」与「大模型智能体（Agent）」，直连真实 MOM 抽检数据，\n在合格率仍为 99.9% 时提前锁定下漂机台，30 秒输出同型号对比、SOP 排查步骤与标准 8D 初稿。",
        size=15.5,
        color=RGBColor(0xD8, 0xE6, 0xF5),
    )

    hero_kpis = [
        ("89.1%", "金线拉力 WP100g 盲测预警准确率\n排序区分度 AUC = 0.924", RGBColor(0x6E, 0xE7, 0xB7)),
        ("±7.0%", "金球推力 BS250G 下卡力值误差\n91.2% 样本误差落在 ±15% 内", CYAN),
        ("0.910", "固晶推力 BS5KG 高风险排序 AUC\n误差较 v1 腰斩（60.6%→29.3%）", RGBColor(0x6E, 0xE7, 0xB7)),
        ("0 元硬件", "零机台改造 · 对 MOM 严格只读\n现有抽检数据首周即可上线试点", CYAN),
    ]
    for i, (val, desc, col) in enumerate(hero_kpis):
        x = 0.75 + i * 3.0
        _add_rect(s1, x, 4.45, 2.82, 1.75, fill=NAVY_MID, line=RGBColor(0x2F, 0x5A, 0x88))
        _add_text(s1, x + 0.18, 4.65, 2.46, 0.55, val, size=28, bold=True, color=col)
        _add_text(s1, x + 0.18, 5.28, 2.46, 0.78, desc, size=11, color=RGBColor(0xD0, 0xDF, 0xEE))

    _add_text(s1, 0.75, 6.75, 11.8, 0.35, "汇报方案 · 支持现场 5 分钟真实 MOM 数据实操演示  |  私有化 Docker 部署", size=11, color=RGBColor(0x94, 0xB0, 0xCC))
    _add_notes(s1, "开场用 30 秒直奔主题：今天不是讲概念 AI，而是已经接通咱们真实 MOM、在 5500 条真实抽检数据上跑出盲测成绩的智能质量副驾，而且零硬件投入就能先试点。")

    # =========================================================================
    # Slide 2: Pain Points
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    _add_header(s2, 2, "01 · 产线痛点剖析", "为什么抽检合格率 99.89%，产线依然会爆批量异常？", "在焊线/固晶等精密封装工序，传统“人工翻表 + 事后看合格率”存在四大盲区")

    pains = [
        ("01", "合格率掩盖过程退化", "机台均值持续下漂、离散放大 2 倍，但只要还没跌破 LSL，报表仍显示 100% 合格；等真正爆出 Fail，往往已波及整批在制品。"),
        ("02", "QE 每天耗在导表拼数", "排查一次单机偏低，需要跨型号、跨机台、跨批次从 MOM 导出多张表做 Excel 透视对比，单次排查动辄 30–60 分钟。"),
        ("03", "异常复盘与 8D 起草慢", "现场确认异常后，仍要手工整理数据表、查波及工单、翻 SOP 写 D1–D5 报告，耗时 2–4 小时且口径因人而异。"),
        ("04", "现场经验难沉淀、误报烦人", "“刚换新瓷嘴前 3 卡磨合”“某料号易贴限”等经验停留在老师傅脑海里，换班后同类误报反复打扰。"),
    ]
    for i, (num, title, desc) in enumerate(pains):
        x = 0.65 + i * 3.05
        _add_rect(s2, x, 1.72, 2.86, 3.85, fill=WHITE, line=LINE)
        _add_rect(s2, x, 1.72, 2.86, 0.1, fill=RED, rounded=False)
        _add_text(s2, x + 0.2, 2.0, 1.0, 0.4, num, size=22, bold=True, color=RED)
        _add_text(s2, x + 0.2, 2.48, 2.46, 0.55, title, size=15.5, bold=True, color=NAVY)
        _add_text(s2, x + 0.2, 3.12, 2.46, 2.25, desc, size=12.5, color=MUTED)

    _add_rect(s2, 0.65, 5.88, 12.03, 0.9, fill=BLUE_SOFT, line=RGBColor(0xBF, 0xD7, 0xF0))
    _add_text(
        s2,
        0.9,
        6.04,
        11.5,
        0.6,
        "核心洞察：现场真正缺的不是“再多一张大屏报表”，而是一个能 24 小时盯过程漂移、自动替 QE 完成跨表核查并一键输出排查单的智能副驾。",
        size=13.5,
        bold=True,
        color=NAVY,
    )
    _add_notes(s2, "先引发质量总监和车间主管共鸣：最近我们拉真实 MOM 数据就看到，全厂合格率 99.89%，但 BS250G/WP100g 已有机台距离规格下限只差 1 克、离散放大 2.3 倍。")

    # =========================================================================
    # Slide 3: Solution Overview
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, 3, "02 · 方案总览", "「确定性 ML 雷达 × 智能体 Agent」三步闭环", "明确分工：ML 模型负责严谨定量算分与抓漂移，Agent 负责跨系统求证、翻 SOP 与闭环行动")

    pillars = [
        ("第一步 · 事前算风险", "确定性 ML 预测雷达", BLUE, BLUE_SOFT, [
            "• 分检验项（WP100g/BS250G/BS5KG）独立建模",
            "• 预测下一卡预期力值与保守下界（距离 LSL 安全裕量）",
            "• 融合过程均值下漂（CUSUM）、离散放大与触限天数",
            "• 100% 确定性数学计算，绝不靠大模型拍脑袋算力值",
        ]),
        ("第二步 · 事中查根因", "Agent 多轮调查与 8D 起草", EMERALD, EMERALD_SOFT, [
            "• 拿到高风险机台后自动拉同型号其他机台做横向对比",
            "• 关联线材批次、工单过站与历史风险台账",
            "• 自动检索厂内真实 SOP / OCAP / 历史 8D PDF",
            "• 30 秒输出单机专项排查报告或标准 D1–D5 8D 初稿",
        ]),
        ("第三步 · 事后沉经验", "人机反馈、降噪与 ROI 闭环", AMBER, AMBER_SOFT, [
            "• 异常自动经企微 / 钉钉 / 飞书 Webhook 推送值班群",
            "• 工程师点「确认真异常 / 误报 / 已处置」回流团队记忆",
            "• 48 小时内误报/已处置自动降噪，不再重复打扰",
            "• MLOps 定时滚动重训 + ROI 看板量化拦截成效",
        ]),
    ]
    for i, (step, name, acc, soft, bullets) in enumerate(pillars):
        x = 0.65 + i * 4.12
        _add_rect(s3, x, 1.75, 3.82, 4.95, fill=WHITE, line=LINE)
        _add_rect(s3, x, 1.75, 3.82, 0.85, fill=acc, rounded=False)
        _add_text(s3, x + 0.22, 1.84, 3.4, 0.3, step, size=11, bold=True, color=WHITE)
        _add_text(s3, x + 0.22, 2.13, 3.4, 0.38, name, size=16.5, bold=True, color=WHITE)
        _add_text(s3, x + 0.22, 2.82, 3.38, 3.6, "\n".join(bullets), size=12.5, color=INK)
        if i < 2:
            _add_text(s3, x + 3.84, 3.9, 0.28, 0.4, "→", size=22, bold=True, color=BLUE, align=PP_ALIGN.CENTER)

    _add_notes(s3, "重点强调分工：工业界共识是绝不让大模型直接算工艺数值；底层是严谨的统计与机器学习雷达，中层是会查数翻 SOP 的质量 Agent，顶层是人工确认和持续重训闭环。")

    # =========================================================================
    # Slide 4: Real Data Benchmark (with Native Bar Chart!)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    _add_header(s4, 4, "03 · 真实产线盲测成绩单", "5,500 条真实 LED MOM 样本 · 严格未来 20% 留出集验证", "前 80% 历史训练，严格预测未来 20% 未发生抽检，零数据泄漏")

    # Left: Native PowerPoint Clustered Bar Chart
    _add_rect(s4, 0.65, 1.65, 6.75, 4.35, fill=WHITE, line=LINE)
    chart_data = CategoryChartData()
    chart_data.categories = ["金线拉力 WP100g", "金球推力 BS250G", "固晶推力 BS5KG"]
    chart_data.add_series("低裕量预警准确率 (%)", (89.1, 65.6, 86.2))
    chart_data.add_series("±15% 误差内命中率 (%)", (83.2, 91.2, 46.7))
    chart_data.add_series("排序区分度 AUC (×100)", (92.4, 73.9, 91.0))

    ch_shape = s4.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.82), Inches(1.8), Inches(6.4), Inches(4.05), chart_data
    )
    ch = ch_shape.chart
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    ch.legend.font.name = FONT_ZH
    ch.legend.font.size = Pt(10)
    ch.value_axis.maximum_scale = 100.0
    ch.value_axis.minimum_scale = 0.0
    ch.value_axis.tick_labels.font.size = Pt(9.5)
    ch.category_axis.tick_labels.font.name = FONT_ZH
    ch.category_axis.tick_labels.font.size = Pt(10.5)
    series_colors = (BLUE, EMERALD, AMBER)
    for idx, ser in enumerate(ch.series):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = series_colors[idx]
        ser.has_data_labels = True
        ser.data_labels.font.size = Pt(9)
        ser.data_labels.number_format = "0.0"

    # Right: 3 Item Positioning Cards
    items_info = [
        ("WP100g 金线拉力（n=2,347）", "主力预警", EMERALD, "预警准确率 89.1% · 召回 83.7% · 误差 ±9.1% · AUC 0.924\n综合最强，可直接作为产线日常巡检主力预警模型。"),
        ("BS250G 金球推力（n=2,322）", "精准估力值", AMBER, "下卡误差仅 ±7.0% · 91.2% 在 ±15% 内 · 兜底率 84.5%\n数值极准，贴线预警与无监督过程漂移（CUSUM）联合判定。"),
        ("BS5KG 固晶推力（n=831）", "高风险排序", BLUE, "排序 AUC 0.910（+0.207）· 误差腰斩（60.6%→29.3%）\n自动解析料号封装尺寸（4012/7020），36% 新料号仍能排准。"),
    ]
    for i, (t, badge, col, desc) in enumerate(items_info):
        y = 1.65 + i * 1.48
        _add_rect(s4, 7.6, y, 5.08, 1.36, fill=WHITE, line=LINE)
        _add_rect(s4, 7.6, y, 0.09, 1.36, fill=col, rounded=False)
        _add_text(s4, 7.82, y + 0.1, 3.6, 0.3, t, size=12.5, bold=True, color=NAVY)
        _add_rect(s4, 11.42, y + 0.1, 1.12, 0.28, fill=col)
        _add_text(s4, 11.42, y + 0.12, 1.12, 0.24, badge, size=9.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s4, 7.82, y + 0.45, 4.72, 0.82, desc, size=10.8, color=MUTED)

    _add_rect(s4, 0.65, 6.14, 12.03, 0.72, fill=BLUE_SOFT, line=RGBColor(0xBF, 0xD7, 0xF0))
    _add_text(
        s4,
        0.85,
        6.24,
        11.6,
        0.5,
        "诚实边界：以上仅靠现有 MOM 抽检数据（0 硬件投入）达成；后续如接入 EAP 机台实时参数/瓷嘴打点数，可平滑升级为虚拟量测（VM）。",
        size=11.5,
        bold=True,
        color=NAVY,
    )
    _add_notes(s4, "这一页是最有说服力的硬证据。坦诚讲清每个检验项的强项与边界，反而最能赢得质量专家信任：WP100g 主打预警，BS250G 估力值最准且配合 CUSUM 漂移，BS5KG 擅长高风险排序。")

    # =========================================================================
    # Slide 5: Scenario 1 — ML Radar Patrol
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, 5, "04 · 核心场景 1", "ML 雷达前置巡检：从“人工翻表”到“异常直达值班群”", "先用确定性 ML 雷达全厂扫描，平稳跳过省算力，仅在检出活跃高风险漂移时唤醒 AI 深查")

    # Flow boxes
    flow_steps = [
        ("定时触发", "每日早班 08:00\n或每 4 小时自动跑", NAVY),
        ("ML 雷达全厂扫描", "秒级扫全厂 125+ 台次\n自动过滤 48h 已消警", BLUE),
        ("智能分流决策", "无高风险 → 平稳跳过\n有高风险 → 唤醒 Agent", EMERALD),
        ("证据卡推送群聊", "企微 / 钉钉 / 飞书\n附对比数据与 SOP 清单", AMBER),
    ]
    for i, (ft, fd, fc) in enumerate(flow_steps):
        x = 0.65 + i * 3.08
        _add_rect(s5, x, 1.72, 2.76, 1.55, fill=WHITE, line=fc, line_pt=1.8)
        _add_rect(s5, x, 1.72, 2.76, 0.42, fill=fc, rounded=False)
        _add_text(s5, x + 0.12, 1.79, 2.52, 0.3, ft, size=12.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s5, x + 0.14, 2.26, 2.48, 0.85, fd, size=11.5, color=INK, align=PP_ALIGN.CENTER)
        if i < 3:
            _add_text(s5, x + 2.78, 2.3, 0.28, 0.4, "→", size=20, bold=True, color=BLUE, align=PP_ALIGN.CENTER)

    # Before vs After
    _add_rect(s5, 0.65, 3.6, 5.8, 3.1, fill=RED_SOFT, line=RGBColor(0xEE, 0xC6, 0xC6))
    _add_text(s5, 0.9, 3.8, 5.3, 0.38, "上线前 · 传统人工早巡", size=15, bold=True, color=RED)
    _add_text(
        s5,
        0.9,
        4.28,
        5.3,
        2.2,
        "• QE 每天早班登录 MOM 逐页翻看 3 个检验项，耗时 40 分钟+\n"
        "• 只能靠肉眼盯 Fail 记录，难以察觉“合格但连续下漂”的机台\n"
        "• 发现异常还要截图发群、口头通知，容易遗漏跟踪\n"
        "• 常规 AI 定时巡检每次无脑调大模型，算力浪费且噪音多",
        size=12.5,
        color=RGBColor(0x6B, 0x2B, 0x2B),
    )

    _add_rect(s5, 6.88, 3.6, 5.8, 3.1, fill=EMERALD_SOFT, line=RGBColor(0xBC, 0xE3, 0xCD))
    _add_text(s5, 7.13, 3.8, 5.3, 0.38, "上线后 · ML 雷达触发模式（业界标杆）", size=15, bold=True, color=EMERALD)
    _add_text(
        s5,
        7.13,
        4.28,
        5.3,
        2.2,
        "• 产线平稳时自动跳过大模型，零 Token 消耗、零群噪音\n"
        "• 一旦检出高风险机台，自动把预警清单注入 Agent 深度核查\n"
        "• 30 秒内向企微/钉钉/飞书推送带实测证据与排查动作的告警卡\n"
        "• 支持按风险阈值（默认 55 分）灵活调节灵敏度",
        size=12.5,
        color=RGBColor(0x15, 0x53, 0x36),
    )
    _add_notes(s5, "这就是半导体/封测大厂落地最多的模式 1：把工程师每天早上看报表的 40 分钟压到 3 分钟，而且真正做到“没问题不打扰，有问题带证据找人”。")

    # =========================================================================
    # Slide 6: Scenario 2 — Single Machine Deep Dive (Real Case G02022474)
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, 6, "05 · 核心场景 2（真实产线案例）", "一键「AI 排查」：30 秒定性“单机退化 vs 同型号共性”", "以真实预警机台 G02022474（BS250G）为例：不再输出千篇一律全厂模板，直给一页纸干货")

    # Left: Case KPI & Verdict
    _add_rect(s6, 0.65, 1.65, 5.65, 5.15, fill=WHITE, line=LINE)
    _add_text(s6, 0.88, 1.82, 5.2, 0.35, "G02022474 金球推力单机专项排查报告", size=15, bold=True, color=NAVY)
    mini_kpis = [("风险评分", "77.8 分", RED), ("最近最低", "39.02 g", INK), ("保守下界", "39.83 g", AMBER), ("规格下限", "≥ 38.0 g", BLUE)]
    for i, (kl, kv, kc) in enumerate(mini_kpis):
        kx = 0.88 + i * 1.32
        _add_rect(s6, kx, 2.28, 1.22, 0.82, fill=BG, line=LINE)
        _add_text(s6, kx + 0.08, 2.34, 1.06, 0.24, kl, size=9.5, color=MUTED)
        _add_text(s6, kx + 0.08, 2.6, 1.06, 0.38, kv, size=14, bold=True, color=kc)

    _add_rect(s6, 0.88, 3.28, 5.2, 1.45, fill=BLUE_SOFT, line=BLUE)
    _add_text(
        s6,
        1.05,
        3.38,
        4.88,
        1.28,
        "核心定性（AI 自动查证）：\n属于同型号共性下限压力背景下的「单机加剧退化」。\n本台下卡裕量 4.8% 与同型号另两台接近，但离散放大 2.3×、风险分 77.8 显著高于同型号正常机台（0.66× / 58.7）。",
        size=11.5,
        color=NAVY,
    )
    _add_text(
        s6,
        0.88,
        4.9,
        5.2,
        1.7,
        "自动关联核查结果：\n"
        "• 线材批号核查：三台共用 YF-G1-23(1500m)，已列为待验证共性线索\n"
        "• 历史风险联动：命中 BS250G「裕量偏紧」反复 5 次历史记录\n"
        "• 一键导出：支持直接导出标准 Markdown 或打印 A4 PDF 归档",
        size=11.5,
        color=MUTED,
    )

    # Right: Comparison Table + Action Checklist
    _add_rect(s6, 6.55, 1.65, 6.13, 2.52, fill=WHITE, line=LINE)
    _add_text(s6, 6.78, 1.8, 5.6, 0.32, "自动拉取的同型号机台实测对比表", size=14, bold=True, color=NAVY)
    tbl_shape = s6.shapes.add_table(4, 5, Inches(6.78), Inches(2.22), Inches(5.68), Inches(1.72))
    tbl = tbl_shape.table
    headers = ["机台", "最新最低(g)", "下卡裕量", "离散倍数", "风险分"]
    rows = [
        ["G02022474 ★", "39.02", "4.8%", "2.30×", "77.8"],
        ["G02024610", "39.01", "5.2%", "0.66×", "58.7"],
        ["G02024611", "46.18", "5.3%", "0.71×", "58.5"],
    ]
    for c, h in enumerate(headers):
        _style_table_cell(tbl.cell(0, c), h, size=10.5, bold=True, color=NAVY, bg=BLUE_SOFT)
    for r_i, r_data in enumerate(rows, 1):
        bg = RED_SOFT if r_i == 1 else WHITE
        for c, val in enumerate(r_data):
            _style_table_cell(tbl.cell(r_i, c), val, size=10.5, bold=(r_i == 1), color=RED if (r_i == 1 and c in (0, 3, 4)) else INK, bg=bg)

    _add_rect(s6, 6.55, 4.35, 6.13, 2.45, fill=WHITE, line=LINE)
    _add_text(s6, 6.78, 4.5, 5.6, 0.32, "结合知识库 SOP 生成的优先排查动作", size=14, bold=True, color=NAVY)
    _add_text(
        s6,
        6.78,
        4.92,
        5.68,
        1.75,
        "1. P1：对 G02022474 追加 BS250G 加密抽检，确认离散放大是否延续\n"
        "2. P2：按工单号核对过站与配粉记录，排查线材批号是否在多机台同时偏低\n"
        "3. P3：联动 G02024610 / G02024611 同步复核，转入重点跟踪\n"
        "4. 红线护栏：未接机台数采前，不瞎猜也不建议盲目改动机台设定参数",
        size=11.5,
        color=INK,
    )
    _add_notes(s6, "汇报时可在这里停顿 20 秒：这一整页全是咱们系统在真实 MOM 上自动跑出来的真案例，30 秒就帮 QE 回答了最关键的问题——到底是单机毛病还是同型号通病。")

    # =========================================================================
    # Slide 7: Scenario 3 — 1-Click 8D Draft
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, 7, "06 · 核心场景 3", "「确认真异常」一键生成标准 8D 初稿（D1–D5）", "把 QE 熬 2–4 小时手工整理异常单的工作，压缩为 5 分钟自动起草 + 人工复核")

    d_steps = [
        ("D1", "团队分工与问题描述", "明确 PQE / 设备 / 产线职责，用一句话定量界定异常机台、料号与偏移幅度。"),
        ("D2", "现象定量表征", "自动带入同型号机台实测对比表、最近最低值、保守下界与过程累计偏移。"),
        ("D3", "临时围堵措施（ICA）", "自动追溯受影响工单/批次范围，给出加严抽检频次与可疑批次隔离复判规则。"),
        ("D4", "潜在根因分析", "结合厂内真实 SOP / OCAP 列出人机料法 Top 3 待核实假设，绝不把猜测写成既定根因。"),
        ("D5", "纠正与验证计划", "为每项排查动作明确验证样本量、通过标准与放行条件，支持一键导出 PDF/Markdown。"),
    ]
    for i, (code, title, desc) in enumerate(d_steps):
        x = 0.65 + i * 2.44
        _add_rect(s7, x, 1.78, 2.28, 3.65, fill=WHITE, line=LINE)
        _add_rect(s7, x, 1.78, 2.28, 0.56, fill=NAVY_MID if i % 2 == 0 else BLUE, rounded=False)
        _add_text(s7, x + 0.14, 1.88, 2.0, 0.36, f"{code} · {title[:6]}", size=12, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s7, x + 0.15, 2.48, 1.98, 0.45, title, size=12.5, bold=True, color=NAVY)
        _add_text(s7, x + 0.15, 3.0, 1.98, 2.25, desc, size=11.2, color=MUTED)

    _add_rect(s7, 0.65, 5.72, 12.03, 1.05, fill=EMERALD_SOFT, line=RGBColor(0xBC, 0xE3, 0xCD))
    _add_text(
        s7,
        0.9,
        5.88,
        11.5,
        0.72,
        "极简两步操作：工程师在「ML 预测预警」点击「现场核查 → 确认真异常」→ 点击弹窗绿条「一键生成 8D 初稿 →」，\n系统自动调取真实数据与厂内 SOP 生成规范 D1–D5 草稿，导出后即可直接发单或归档。",
        size=13,
        bold=True,
        color=RGBColor(0x15, 0x53, 0x36),
    )
    _add_notes(s7, "QE 最头疼的文书工作就是写 8D。这个功能在试点时非常受一线欢迎：确认真异常后顺手一点，框架、数据表、批次范围和围堵措施直接生成好，QE 只需补充现场实测结论。")

    # =========================================================================
    # Slide 8: Scenario 4 — Feedback Loop, MLOps & ROI Dashboard
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    _add_header(s8, 8, "07 · 核心场景 4", "越用越准的自进化闭环：现场反馈 + MLOps + ROI 看板", "解决“误报打扰、模型随换型老化、上线成效难量化”三大落地难题")

    cards8 = [
        ("现场核查回流与 48h 自动降噪", BLUE, [
            "• 预警榜支持标记「确认真异常 / 标为误报 / 已处置」",
            "• 填写现场背景（如“刚换新瓷嘴前 3 卡磨合”）自动写入团队长期记忆",
            "• 48 小时内误报或已处置机台自动降噪，不再重复触发定时 ML 雷达告警",
            "• 后续 Agent 排查该机台时自动召回历史现场背景",
        ]),
        ("MLOps 定时滚动重训与精度追踪", EMERALD, [
            "• 支持每周 / 每天凌晨（默认周日 03:00）自动拉最新 MOM 滚动重训",
            "• 多实例由 Redis 分布式锁防重复训练，完全避开生产高峰",
            "• 自动记录历次重训的样本量与三项模型验证精度演变表",
            "• 产线切换新料号、新线材时模型自动跟上，不随时间老化",
        ]),
        ("管理层预警成效与 ROI 看板", AMBER, [
            "• 按近 7 天 / 近 30 天实时统计现场核查闭环总数",
            "• 直接量化「现场确认有效率」（真异常 + 已处置占比）",
            "• 透明统计 ML 雷达巡检总次数、平稳跳过省算力次数与唤醒深查次数",
            "• 给管理层和试点复盘提供可审计的量化成效依据",
        ]),
    ]
    for i, (ct, col, blts) in enumerate(cards8):
        x = 0.65 + i * 4.12
        _add_rect(s8, x, 1.72, 3.82, 5.0, fill=WHITE, line=LINE)
        _add_rect(s8, x, 1.72, 3.82, 0.12, fill=col, rounded=False)
        _add_text(s8, x + 0.22, 2.02, 3.38, 0.55, ct, size=15.5, bold=True, color=NAVY)
        _add_text(s8, x + 0.22, 2.75, 3.38, 3.75, "\n".join(blts), size=12, color=INK)

    _add_notes(s8, "很多 AI 项目上线三个月就荒废，原因就三个：误报太烦没人看、换料号后模型不准了、老板看不到价值。我们专门把这三个坑全部提前填平了。")

    # =========================================================================
    # Slide 9: 3-Layer Architecture
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    _add_header(s9, 9, "08 · 技术架构", "对齐半导体 / 封测大厂标准的三层分离架构", "底层算得准、中层查得深、顶层管得住，天然兼容未来 EAP 设备数采接入")

    layers = [
        ("L3 · 人机协同、MLOps 与企业安全底座", AMBER, AMBER_SOFT,
         "4 角色 RBAC 权限  |  HITL 人工审批  |  企微/钉钉/飞书 Webhook  |  定时滚动重训  |  审计日志  |  PostgreSQL + Redis + Docker"),
        ("L2 · Agent 编排与认知推理层（质量 Copilot）", EMERALD, EMERALD_SOFT,
         "原生 Tool-Calling 多轮调查  |  单机定点预测与横比  |  厂内 SOP / OCAP / 8D 知识库 RAG（含表格/OCR）  |  去死模板动态报告 & 8D 生成"),
        ("L1 · 确定性感知与预测层（ML 雷达）", BLUE, BLUE_SOFT,
         "真实 MOM 只读接口 + Redis 缓存  |  WP100g / BS250G / BS5KG 独立残差/分位数模型  |  封装尺寸物理特征  |  EWMA / CUSUM / 孤立森林漂移"),
        ("数据底座（零侵入接入 · 支持平滑演进）", NAVY, WHITE,
         "一期（已接通）：MOM 推拉力抽检、批次过站、配粉记录（只读）   →   二期（规划）：机台 EAP 工艺参数、瓷嘴寿命、烘箱曲线（升级虚拟量测 VM）"),
    ]
    for i, (lt, col, bg_c, detail) in enumerate(layers):
        y = 1.68 + i * 1.28
        _add_rect(s9, 0.65, y, 12.03, 1.1, fill=bg_c, line=col, line_pt=1.5)
        _add_rect(s9, 0.65, y, 0.16, 1.1, fill=col, rounded=False)
        _add_text(s9, 0.96, y + 0.12, 11.5, 0.34, lt, size=14, bold=True, color=col if col != NAVY else NAVY)
        _add_text(s9, 0.96, y + 0.52, 11.5, 0.46, detail, size=11.5, color=INK)

    _add_notes(s9, "这张图专门给 IT 负责人和总工看：架构清晰分层、完全私有化、支持 Docker + PostgreSQL + Redis 多进程高可用，并且天然预留了二期接 EAP 数据的升级口。")

    # =========================================================================
    # Slide 10: Security & Compliance
    # =========================================================================
    s10 = prs.slides.add_slide(blank)
    _add_header(s10, 10, "09 · 安全与合规保障", "为什么质量体系审核与 IT 安全团队都会放心放行？", "围绕生产零风险、数据不出厂、决策可追溯三大底线设计")

    sec_items = [
        ("对 MOM 绝对只读", "零写入接口，不修改任何工单、检验单或批次状态；绝不自动下发或改动机台工艺参数，生产零停线风险。", BLUE),
        ("数值 100% 确定性计算", "所有合格率、Cpk、下卡预测、保守下界全部由统计/ML 工具算得，大模型只做推理与撰写，杜绝编造数据。", EMERALD),
        ("全栈内网私有化部署", "代码、数据库、模型权重与脱敏缓存全留厂内；条码等敏感字段采集前自动剔除；支持对接内网大模型。", NAVY),
        ("4 角色 RBAC + 全量审计", "viewer / engineer / qa_lead / admin 分权与场景隔离；登录锁定、首次改密、操作全留审计日志与 HITL 审批。", AMBER),
    ]
    for i, (st, sd, col) in enumerate(sec_items):
        r, c = divmod(i, 2)
        x = 0.65 + c * 6.18
        y = 1.75 + r * 2.55
        _add_rect(s10, x, y, 5.85, 2.3, fill=WHITE, line=LINE)
        _add_rect(s10, x, y, 0.12, 2.3, fill=col, rounded=False)
        _add_text(s10, x + 0.3, y + 0.28, 5.3, 0.4, st, size=17, bold=True, color=NAVY)
        _add_text(s10, x + 0.3, y + 0.82, 5.3, 1.25, sd, size=13, color=MUTED)

    _add_notes(s10, "提前打消 IT 和质量体系（IATF 16949）的顾虑：不写 MOM、不控机台、数据不出内网、数值可复现、全流程留痕审计。")

    # =========================================================================
    # Slide 11: ROI & Evolution
    # =========================================================================
    s11 = prs.slides.add_slide(blank)
    _add_header(s11, 11, "10 · 投入产出与演进路线", "零硬件投入即可先见效，中长期平滑升级虚拟量测（VM）", "按单个 LED 封装车间（4 名 QE）试点测算的直接效率与质量收益")

    # Left ROI table
    _add_text(s11, 0.65, 1.62, 7.2, 0.34, "量化收益对照表（一期零硬件成本）", size=14.5, bold=True, color=NAVY)
    t_roi = s11.shapes.add_table(6, 3, Inches(0.65), Inches(2.02), Inches(7.35), Inches(4.55)).table
    t_roi.columns[0].width = Inches(2.05)
    t_roi.columns[1].width = Inches(2.45)
    t_roi.columns[2].width = Inches(2.85)
    roi_headers = ["核心维度", "上线前现状", "上线后预期目标"]
    roi_rows = [
        ["早班全线巡检", "40 分钟 / 天人工翻表", "3 分钟看群推送证据卡"],
        ["单机专项排查", "30–60 分钟手工导表对比", "30 秒一键输出报告 + SOP"],
        ["8D 初稿撰写", "2–4 小时手工整理 D1–D5", "5 分钟自动起草 + 人工复核"],
        ["过程异常拦截", "跌破 LSL 后事后补救", "提前 1–3 天捕捉下漂风险"],
        ["试点硬件投入", "—", "0 元（复用现有内网服务器）"],
    ]
    for c, h in enumerate(roi_headers):
        _style_table_cell(t_roi.cell(0, c), h, size=11.5, bold=True, color=WHITE, bg=NAVY)
    for r_i, row_vals in enumerate(roi_rows, 1):
        bg = WHITE if r_i % 2 == 1 else BG
        for c, val in enumerate(row_vals):
            _style_table_cell(t_roi.cell(r_i, c), val, size=11.5, bold=(c in (0, 2)), color=EMERALD if c == 2 else INK, bg=bg)

    # Right 2-Phase Roadmap
    _add_text(s11, 8.28, 1.62, 4.4, 0.34, "两阶段平滑演进路线", size=14.5, bold=True, color=NAVY)
    _add_rect(s11, 8.28, 2.02, 4.4, 2.15, fill=BLUE_SOFT, line=BLUE)
    _add_text(s11, 8.5, 2.16, 4.0, 0.34, "一期（现在就能上 · 0 硬件）", size=13.5, bold=True, color=BLUE)
    _add_text(
        s11,
        8.5,
        2.56,
        4.0,
        1.45,
        "• 复用现有 MOM 抽检数据 + 厂内 SOP PDF\n"
        "• 落地 ML 雷达巡检、单机 AI 排查、一键 8D 初稿与 ROI 看板\n"
        "• 先省下 60%+ 人工查数写报告工时",
        size=11.5,
        color=INK,
    )

    _add_rect(s11, 8.28, 4.42, 4.4, 2.15, fill=EMERALD_SOFT, line=EMERALD)
    _add_text(s11, 8.5, 4.56, 4.0, 0.34, "二期（接 EAP · 虚拟量测 VM）", size=13.5, bold=True, color=EMERALD)
    _add_text(
        s11,
        8.5,
        4.96,
        4.0,
        1.45,
        "• 接入瓷嘴/劈刀打点数与换线换型日志\n"
        "• 接入焊线超声功率/压力/时间与烘箱曲线\n"
        "• 实现“抽检前实时预测”，冲刺 95%+ 准确率",
        size=11.5,
        color=INK,
    )
    _add_notes(s11, "给老板算清两笔账：一期不买硬件、不改机台，光靠省 QE 巡检和写 8D 的工时、加提前拦截哪怕 1 次批量异常，投入产出比就极高；二期路径也完全清晰。")

    # =========================================================================
    # Slide 12: 2-Week Pilot Plan & Call to Action
    # =========================================================================
    s12 = prs.slides.add_slide(blank)
    _set_bg(s12, NAVY)
    _add_rect(s12, 0, 0, 0.22, 7.5, fill=EMERALD, rounded=False)
    _add_text(s12, 0.75, 0.55, 6.0, 0.32, "11 · NEXT STEP · 2 周零风险试点方案", size=11.5, bold=True, color=CYAN)
    _add_text(s12, 0.75, 0.92, 11.8, 0.65, "建议先选 1 个封装车间试跑 2 周，用真实 ROI 数据说话", size=28, bold=True, color=WHITE)

    pilot_steps = [
        ("Day 1–2", "内网部署与联调", "Docker 一键启动服务\n对接真实 MOM 只读账号\n配好企微/钉钉群机器人"),
        ("Day 3–4", "导入真实 SOP & 建模", "上传 3–5 份真实检验规范\n与 OCAP / 8D 案例 PDF\n完成三项模型首次训练"),
        ("Day 5–11", "早班 ML 雷达试跑", "2–3 名 QE 每日接收预警\n现场点「确认/误报」闭环\n试用单机排查与 8D 初稿"),
        ("Day 12–14", "ROI 复盘与推广决策", "导出「预警闭环成效看板」\n向管理层汇报拦截数据\n确定全厂推广与二期计划"),
    ]
    for i, (day, pt, pd) in enumerate(pilot_steps):
        x = 0.75 + i * 3.02
        _add_rect(s12, x, 1.95, 2.82, 2.65, fill=NAVY_MID, line=RGBColor(0x2F, 0x5A, 0x88))
        _add_rect(s12, x + 0.18, 2.15, 1.15, 0.34, fill=BLUE)
        _add_text(s12, x + 0.18, 2.19, 1.15, 0.28, day, size=11, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s12, x + 0.18, 2.65, 2.46, 0.4, pt, size=14.5, bold=True, color=WHITE)
        _add_text(s12, x + 0.18, 3.12, 2.46, 1.32, pd, size=11.5, color=RGBColor(0xCF, 0xDF, 0xEE))

    _add_rect(s12, 0.75, 4.95, 11.88, 1.65, fill=RGBColor(0x12, 0x3C, 0x4E), line=EMERALD, line_pt=1.5)
    _add_text(s12, 1.05, 5.15, 11.3, 0.38, "现场 5 分钟实操演示议程（系统已就绪，随时可演示）", size=16, bold=True, color=RGBColor(0x6E, 0xE7, 0xB7))
    _add_text(
        s12,
        1.05,
        5.62,
        11.3,
        0.82,
        "① 查看真实 MOM 125 台次实时预警榜与三项盲测验证卡   →   ② 对高风险机台点击「AI 排查」30 秒出单机对比报告\n"
        "③ 演示「现场核查 → 确认真异常 → 一键生成 8D 初稿」     →   ④ 演示「ML 雷达定时巡检 + 企微推送 + ROI 闭环看板」",
        size=12.5,
        color=WHITE,
    )
    _add_text(s12, 11.6, 7.05, 1.0, 0.28, "12 / 12", size=9.5, bold=True, color=RGBColor(0x94, 0xB0, 0xCC), align=PP_ALIGN.RIGHT)
    _add_notes(s12, "最后一页直接引导决策：不求一次铺全厂，只需批准 1 个车间试跑 2 周、2-3 位 QE 试用，现在可以直接切到真系统现场演示 5 分钟！")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "quality-ai-copilot-pitch.pptx"
    saved = build_deck(target)
    print(f"Generated: {saved} ({saved.stat().st_size:,} bytes)")
