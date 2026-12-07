"""生成面向市场/产品/业务运营的 8 页极简大白话立项 PPT（零工艺黑话、零技术术语，全生活类比 + 算账 + 两周试跑）。"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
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
    _add_text(slide, 0.65, 0.58, 12.0, 0.55, title, size=25, bold=True, color=NAVY)
    if subtitle:
        _add_text(slide, 0.65, 1.14, 12.0, 0.36, subtitle, size=13, color=MUTED)
    _add_text(slide, 0.65, 7.08, 9.0, 0.28, "产线 AI 质量助理 · 提前防次品、省人工的智能助手（业务立项版）", size=9.5, color=MUTED)
    _add_text(slide, 11.8, 7.08, 0.9, 0.28, f"{page_no:02d} / 08", size=9.5, bold=True, color=MUTED, align=PP_ALIGN.RIGHT)


def _add_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def _style_cell(cell, text: str, *, size: float = 12.5, bold: bool = False, color: RGBColor = INK, bg: RGBColor | None = None):
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    if bg is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = bg
    tf = cell.text_frame
    tf.word_wrap = True
    tf.margin_left = Pt(10)
    tf.margin_right = Pt(10)
    tf.margin_top = Pt(6)
    tf.margin_bottom = Pt(6)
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
    # Slide 1: Cover — One-Sentence Everyday Analogy
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    _set_bg(s1, NAVY)
    _add_rect(s1, 0, 0, 0.22, 7.5, fill=BLUE, rounded=False)
    _add_rect(s1, 0.78, 0.72, 5.4, 0.38, fill=NAVY_MID, line=RGBColor(0x3B, 0x82, 0xF6))
    _add_text(s1, 0.94, 0.78, 5.1, 0.28, "不买新硬件 · 不停产 · 不改流程 · 先试跑 2 周", size=11.5, bold=True, color=CYAN)

    _add_text(s1, 0.78, 1.38, 11.6, 1.35, "产线 AI 质量助理\n给工厂配一位 24 小时「智能体检医生」", size=38, bold=True, color=WHITE)

    _add_rect(s1, 0.78, 2.95, 11.7, 1.15, fill=NAVY_MID, line=RGBColor(0x6E, 0xE7, 0xB7), line_pt=1.5)
    _add_text(
        s1,
        1.02,
        3.12,
        11.2,
        0.85,
        "打个比方，一秒听懂：就像人的血压还没超标，但连着 3 天都在往高压线爬——普通体检单还写着“正常”，\n我们的 AI 医生却能提前 1–3 天拉响警报，告诉你哪台机器快出残次品、怎么修，还顺手把报告写好。",
        size=14.5,
        color=WHITE,
    )

    kpis = [
        ("提前 1–3 天", "在还没做出次品前\n先拦下变差的机器", RGBColor(0x6E, 0xE7, 0xB7)),
        ("省 70% 时间", "以前查 1 小时写半天\n现在几十秒自动搞定", CYAN),
        ("约 9 成准度", "真实历史数据盲测\n报 10 次约 9 次真偏低", RGBColor(0x6E, 0xE7, 0xB7)),
        ("0 元买硬件", "复用现有电脑与数据\n两周试跑就能看成效", CYAN),
    ]
    for i, (val, desc, col) in enumerate(kpis):
        x = 0.78 + i * 2.98
        _add_rect(s1, x, 4.48, 2.8, 1.72, fill=NAVY_MID, line=RGBColor(0x33, 0x5E, 0x8A))
        _add_text(s1, x + 0.18, 4.68, 2.44, 0.5, val, size=27, bold=True, color=col)
        _add_text(s1, x + 0.18, 5.28, 2.44, 0.75, desc, size=12, color=RGBColor(0xD8, 0xE6, 0xF5))

    _add_text(s1, 0.78, 6.75, 11.8, 0.3, "业务立项与车间试点建议  |  系统已就绪，随时支持 5 分钟现场演示", size=11, color=RGBColor(0x94, 0xB0, 0xCC))
    _add_notes(s1, "开场用“量血压”的比喻 15 秒让所有不懂产线工艺的人瞬间听懂：我们做的不是事后记账报表，而是提前 1-3 天防次品、顺手帮员工写报告的 AI 助理。")

    # =========================================================================
    # Slide 2: Why Now (4 Business Pains)
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    _add_header(s2, 2, "01 · 为什么要做这件事？", "现在最花钱、最耗人力的 4 个现实问题", "不用懂任何工艺细节，从公司算账的角度一眼就能看明白")

    pains = [
        ("发现太晚", "发烧 40 度才看病", "现在只有真正测出残次品才知道出事了。可那时一整批货往往已经做完，只能整批返工甚至赔客户，损失很大。"),
        ("太费人工", "天天埋头做 Excel", "员工每天早上翻报表 40 分钟、查一台异常机器导表 1 小时、写一份异常报告熬半天，大量精力耗在机械做表上。"),
        ("留不住人", "经验全在老员工脑里", "哪台机器爱出毛病、刚保养完容易虚惊一场，全靠老员工记。一换班或人员流动，新人又要从头踩坑。"),
        ("难看回报", "怕上个系统没人用", "传统软件又难学又爱瞎报警，一线嫌烦不点开，最后领导也说不清上了之后到底省了多少钱、多少人工。"),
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
    _add_text(s2, 0.9, 6.08, 11.5, 0.55, "我们想解决的很简单：帮公司少报废一批货、帮员工每天省下 2 小时做表时间、把老师傅的经验留下来。", size=14.5, bold=True, color=NAVY)
    _add_notes(s2, "站在运营视角讲清三件事：少赔钱（防批量报废）、省人工（少做表）、留资产（留经验）。")

    # =========================================================================
    # Slide 3: What It Does (4 Everyday App Analogies)
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, 3, "02 · 它具体能干什么？", "就像给车间装了 4 个超省心的智能小助手", "像用微信和手机 App 一样简单，员工 10 分钟就能上手")

    feats = [
        ("像智能手环健康预警", "① 每天自动盯梢，有苗头才喊人", BLUE,
         "每天定时把全车间上百台机器扫描一遍。\n一切正常绝不刷屏打扰；只有哪台机器开始变差，才发一条精简提醒到企微 / 钉钉群。"),
        ("像 24 小时在线专家", "② 点一下，30 秒查清“是谁的锅”", GREEN,
         "点一下报警机器，30 秒自动对比同款产品的其他机器，一眼分清是“这台机器坏了”还是“原材料有问题”，并翻出公司手册给排查步骤。"),
        ("像贴身 AI 秘书", "③ 确认真问题，5 分钟自动写好报告", AMBER,
         "现场确认真有问题后，点一下按钮，系统自动把对比表格、波及哪些货、怎么紧急隔离写成规范报告初稿，改两句就能发单。"),
        ("像智能防骚扰 + 账本", "④ 标一次就记住，首页自带成效账本", NAVY_MID,
         "刚保养完的正常波动，点一下“不算异常”，两天内不再乱报且全团队共享；首页实时统计拦了几个真问题、省了多少人工。"),
    ]
    for i, (analogy, title, col, desc) in enumerate(feats):
        r, c = divmod(i, 2)
        x = 0.65 + c * 6.18
        y = 1.72 + r * 2.58
        _add_rect(s3, x, y, 5.85, 2.36, fill=WHITE, line=LINE)
        _add_rect(s3, x, y, 0.12, 2.36, fill=col, rounded=False)
        _add_rect(s3, x + 0.3, y + 0.22, 2.25, 0.32, fill=BLUE_SOFT if col == BLUE else (GREEN_SOFT if col == GREEN else (AMBER_SOFT if col == AMBER else BG)))
        _add_text(s3, x + 0.3, y + 0.26, 2.25, 0.24, analogy, size=10.5, bold=True, color=col, align=PP_ALIGN.CENTER)
        _add_text(s3, x + 0.3, y + 0.66, 5.35, 0.42, title, size=16, bold=True, color=NAVY)
        _add_text(s3, x + 0.3, y + 1.15, 5.35, 1.05, desc, size=12.5, color=MUTED)

    _add_notes(s3, "用四个大家每天都在用的产品做类比：智能手环、在线专家、AI 秘书、防骚扰+账本。听完这页，运营立刻就能把产品卖点转述给任何人。")

    # =========================================================================
    # Slide 4: One Real Story (Zero Craft Jargon!)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    _add_header(s4, 4, "03 · 一个真实发生的小故事", "报表明明写着“100% 合格”，它怎么提前防住一次批量事故？", "用最近公司真实数据里的案例，看看它到底比人工厉害在哪")

    _add_rect(s4, 0.65, 1.75, 5.8, 4.9, fill=WHITE, line=LINE)
    _add_rect(s4, 0.65, 1.75, 5.8, 0.52, fill=NAVY, rounded=False)
    _add_text(s4, 0.88, 1.85, 5.3, 0.32, "发生了什么？", size=14.5, bold=True, color=WHITE)
    _add_text(
        s4,
        0.9,
        2.48,
        5.3,
        3.95,
        "1. 按老办法没人会管：\n   1 号机器当周抽检报表全部显示“合格”，完全看不出异常。\n\n"
        "2. AI 助手提前亮红灯：\n   系统发现它最近波动比平时大了 2 倍多，眼看就要跌破合格底线！\n\n"
        "3. 30 秒查明不是原材料问题：\n   点一下排查，自动对比做同款产品的 2 号、3 号机器——另两台都很稳，唯独 1 号机掉链子。\n\n"
        "结果：现场提前检查 1 号机，在做出残次品前就拦住了！",
        size=13,
        color=INK,
    )

    _add_rect(s4, 6.72, 1.75, 5.96, 4.9, fill=WHITE, line=LINE)
    _add_text(s4, 6.98, 1.95, 5.4, 0.36, "系统 30 秒自动拉出的「同款产品 3 台机器对比」", size=14.5, bold=True, color=NAVY)

    machines = [
        ("🚨 1 号机器（提前亮红灯）", "高风险 · 波动放大 2.3 倍", 4.6, RED, RED_SOFT, "虽然还没不合格，但已贴近底线，优先排查！"),
        ("✅ 2 号对照机器（同款产品）", "状态平稳 · 正常范围", 1.7, GREEN, GREEN_SOFT, "波动正常，说明不是原材料批次问题"),
        ("✅ 3 号对照机器（同款产品）", "状态平稳 · 正常范围", 1.5, GREEN, GREEN_SOFT, "一眼对比出差距，30 秒顶人工 1 小时做表"),
    ]
    for i, (mn, ms, bw, col, soft, mnote) in enumerate(machines):
        y = 2.52 + i * 1.32
        _add_rect(s4, 6.98, y, 5.42, 1.15, fill=soft, line=col if i == 0 else LINE)
        _add_text(s4, 7.16, y + 0.1, 3.1, 0.3, mn, size=12.5, bold=True, color=NAVY)
        _add_text(s4, 10.1, y + 0.1, 2.15, 0.3, ms, size=11, bold=True, color=col, align=PP_ALIGN.RIGHT)
        _add_rect(s4, 7.16, y + 0.48, 5.05, 0.18, fill=WHITE, rounded=True)
        _add_rect(s4, 7.16, y + 0.48, bw, 0.18, fill=col, rounded=True)
        _add_text(s4, 7.16, y + 0.74, 5.05, 0.3, mnote, size=11, color=MUTED)

    _add_notes(s4, "讲故事比讲一万句概念都管用！用 1 号、2 号、3 号机器对比，任何人 10 秒就明白“提前预警 + 自动对比”的价值有多大。")

    # =========================================================================
    # Slide 5: Is It Accurate? (Plain Blind Test + Chart)
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, 5, "04 · 实际到底准不准？", "已用公司 5,500 条真实历史记录做过“遮答案盲猜测试”", "挡住最后几天的真实结果让系统自己猜，不拿假数据充数")

    _add_rect(s5, 0.65, 1.72, 6.5, 4.85, fill=WHITE, line=LINE)
    chart_data = CategoryChartData()
    chart_data.categories = ["核心工序一\n(主力预警)", "核心工序二\n(数值预测)", "核心工序三\n(新款式排险)"]
    chart_data.add_series("实测表现分 / 准确率 (%)", (89.1, 91.2, 91.0))

    ch_shape = s5.shapes.add_chart(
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
        ("89.1% · 报 10 次约 9 次是真的", GREEN, "在最常出问题的核心工序上，系统发出的高风险警报约 9 成准确，已经可以直接拿来盯产线。"),
        ("91.2% · 10 次有 9 次估得很准", BLUE, "能提前算清下一批离不合格底线还有多少安全空间，配合下滑警报，及时抓出变差的机器。"),
        ("91 分 · 换了新产品也排得准", AMBER, "哪怕车间刚切换了 30% 以上没见过的新款式，系统照样能把最危险的机器排到最前面。"),
    ]
    for i, (pt, col, pd) in enumerate(proofs):
        y = 1.72 + i * 1.66
        _add_rect(s5, 7.42, y, 5.26, 1.5, fill=WHITE, line=LINE)
        _add_rect(s5, 7.42, y, 0.12, 1.5, fill=col, rounded=False)
        _add_text(s5, 7.72, y + 0.16, 4.8, 0.36, pt, size=15, bold=True, color=col)
        _add_text(s5, 7.72, y + 0.58, 4.8, 0.82, pd, size=12, color=MUTED)

    _add_notes(s5, "不提任何算法名词和工艺代号，只给运营看三个实打实的 90% 左右成绩，而且强调是用公司真实历史数据测出来的。")

    # =========================================================================
    # Slide 6: 4 Reassurances (Safety / Cost / Ease / Self-Updating)
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, 6, "05 · 拍板前最关心的 4 颗定心丸", "零停产风险、不花钱买设备、数据不出厂、10 分钟上手", "把管理层、IT 和一线最担心的问题全部提前解决")

    safe_cards = [
        ("🛡️ 绝不影响正常生产", "就像汽车的“预警提示灯”——只看现有数据、只给人发提醒，绝不修改任何业务单据，也绝不碰机器开关，零停产风险。", BLUE),
        ("💰 0 元买新硬件", "不用买任何传感器，也不用改造机器。直接装在公司现有内网电脑/服务器上，复用已有质检数据即可上线。", GREEN),
        ("🔒 数据全留公司内网", "整套系统部署在公司内部，敏感信息自动隐藏；按不同岗位分配查看权限，谁做过什么操作都有记录可查。", NAVY_MID),
        ("📱 10 分钟就能上手", "不用培训几天！打开网页像点手机 App 一样简单，支持直接打字提问；换新产品后系统每周凌晨自动学习更新。", AMBER),
    ]
    for i, (st, sd, col) in enumerate(safe_cards):
        r, c = divmod(i, 2)
        x = 0.65 + c * 6.18
        y = 1.75 + r * 2.55
        _add_rect(s6, x, y, 5.85, 2.3, fill=WHITE, line=LINE)
        _add_rect(s6, x, y, 0.12, 2.3, fill=col, rounded=False)
        _add_text(s6, x + 0.3, y + 0.28, 5.3, 0.4, st, size=17, bold=True, color=NAVY)
        _add_text(s6, x + 0.3, y + 0.82, 5.3, 1.25, sd, size=13, color=MUTED)

    _add_notes(s6, "汽车提示灯的比喻非常管用：只提醒、不抢方向盘，运营和生产主管一听就彻底放心了。")

    # =========================================================================
    # Slide 7: Simple ROI Math
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, 7, "06 · 算一笔明白账", "1 个车间上线后，每天省下的人力与防住的风险", "按 1 个车间 4 位质量同事的日常工作保守测算")

    tbl = s7.shapes.add_table(6, 4, Inches(0.65), Inches(1.78), Inches(12.03), Inches(3.85)).table
    tbl.columns[0].width = Inches(2.9)
    tbl.columns[1].width = Inches(2.8)
    tbl.columns[2].width = Inches(3.33)
    tbl.columns[3].width = Inches(3.0)
    for c, h in enumerate(["日常工作", "现在做法", "用了 AI 助理后", "带来的直接好处"]):
        _style_cell(tbl.cell(0, c), h, size=13, bold=True, color=WHITE, bg=NAVY)
    rows7 = [
        ["每天早班查全车间状态", "人工翻报表 40 分钟", "3 分钟看工作群提醒", "每天省下大半小时"],
        ["查一台异常机器原因", "导 Excel 对比 1 小时", "30 秒出对比和步骤", "排查快几十倍"],
        ["写一份异常改善报告", "手工拼数据写 2–4 小时", "5 分钟自动出初稿", "把人从做表里解放"],
        ["发现批量次品的时机", "爆出不合格后才发现", "提前 1–3 天拦截", "少报废、少返工、少客诉"],
        ["试点硬件采购成本", "—", "0 元（零硬件改造）", "几乎零成本启动"],
    ]
    for r_i, rv in enumerate(rows7, 1):
        bg = WHITE if r_i % 2 == 1 else BG
        for c, val in enumerate(rv):
            _style_cell(tbl.cell(r_i, c), val, size=12.5, bold=(c in (0, 2)), color=GREEN if c == 2 else INK, bg=bg)

    _add_rect(s7, 0.65, 5.9, 12.03, 0.88, fill=GREEN_SOFT, line=GREEN)
    _add_text(
        s7,
        0.92,
        6.06,
        11.5,
        0.56,
        "并且系统首页自带「效果账本」：近 7 天 / 30 天拦了几个真问题、省了多少次人工巡检，运营随时打开一看就清楚，绝不糊涂花钱。",
        size=13.5,
        bold=True,
        color=GREEN,
    )
    _add_notes(s7, "给领导算账一定要直观：不需要复杂的财务公式，只要看“省下每天几小时人工 + 哪怕一个月多拦住 1 次批量返工 + 0 元买硬件”，谁都看得出划算。")

    # =========================================================================
    # Slide 8: 2-Week Zero-Risk Pilot Call to Action
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    _set_bg(s8, NAVY)
    _add_rect(s8, 0, 0, 0.22, 7.5, fill=RGBColor(0x10, 0xB9, 0x81), rounded=False)
    _add_text(s8, 0.78, 0.56, 7.0, 0.32, "07 · 怎么低风险先试起来？", size=12, bold=True, color=CYAN)
    _add_text(s8, 0.78, 0.94, 11.8, 0.65, "不求一次铺全厂：建议先批 1 个车间试跑 2 周", size=29, bold=True, color=WHITE)

    pilots = [
        ("第 1–2 天", "装进内网连上数据", "装在公司现有服务器\n只读接通质检数据\n连上企微 / 钉钉工作群"),
        ("第 3–4 天", "喂进厂里的手册", "把现有 3–5 份处理规范\n直接传进系统知识库\n让 AI 按咱们规矩提建议"),
        ("第 5–11 天", "2–3 位同事试用", "每天看早班群提醒\n体验 30 秒查原因\n试用一键生成报告初稿"),
        ("第 12–14 天", "看账本决定推广", "打开首页「效果账本」\n看真拦截数和省下工时\n好用再推广，零试错成本"),
    ]
    for i, (day, pt, pd) in enumerate(pilots):
        x = 0.78 + i * 3.0
        _add_rect(s8, x, 1.98, 2.8, 2.65, fill=NAVY_MID, line=RGBColor(0x33, 0x5E, 0x8A))
        _add_rect(s8, x + 0.18, 2.18, 1.25, 0.34, fill=BLUE)
        _add_text(s8, x + 0.18, 2.22, 1.25, 0.26, day, size=11, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        _add_text(s8, x + 0.18, 2.68, 2.44, 0.4, pt, size=15, bold=True, color=WHITE)
        _add_text(s8, x + 0.18, 3.16, 2.44, 1.3, pd, size=12, color=RGBColor(0xCF, 0xDF, 0xEE))

    _add_rect(s8, 0.78, 4.98, 11.8, 1.62, fill=RGBColor(0x11, 0x3C, 0x4E), line=RGBColor(0x10, 0xB9, 0x81), line_pt=1.5)
    _add_text(s8, 1.08, 5.18, 11.2, 0.38, "今天会议只需拍板 1 件事：选定 1 个试跑车间 + 2–3 位试用同事", size=17, bold=True, color=RGBColor(0x6E, 0xE7, 0xB7))
    _add_text(
        s8,
        1.08,
        5.66,
        11.2,
        0.78,
        "现在就可以打开真系统，花 5 分钟现场演示：\n"
        "① 看实时红黄绿预警榜   →   ② 点一台机器 30 秒查清原因   →   ③ 一键生成异常报告初稿",
        size=13.5,
        color=WHITE,
    )
    _add_text(s8, 11.6, 7.05, 1.0, 0.28, "08 / 08", size=9.5, bold=True, color=RGBColor(0x94, 0xB0, 0xCC), align=PP_ALIGN.RIGHT)
    _add_notes(s8, "最后一页把决策门槛降到最低：今天不需要批预算买硬件，只要点个头选 1 个车间、2-3 位同事免费试跑两周，现在切屏幕演 5 分钟真系统。")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "quality-ai-copilot-pitch.pptx"
    saved = build_deck(target)
    print(f"Generated: {saved} ({saved.stat().st_size:,} bytes)")
