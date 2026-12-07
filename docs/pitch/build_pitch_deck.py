"""生成纯操作指南版 9 页《Quality AI Copilot 功能界面与串联使用说明》PPT
（无推销话术，聚焦 4 条串联工作动线 + 8 个界面逐屏操作说明，内嵌 7 张真实界面截图）。
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

NAVY = RGBColor(0x0F, 0x29, 0x42)
NAVY_MID = RGBColor(0x18, 0x3E, 0x64)
BLUE = RGBColor(0x25, 0x63, 0xEB)
BLUE_BG = RGBColor(0xEF, 0xF6, 0xFF)
GREEN = RGBColor(0x0F, 0x76, 0x6E)
GREEN_BG = RGBColor(0xEC, 0xFD, 0xF5)
AMBER = RGBColor(0xB4, 0x53, 0x09)
INK = RGBColor(0x1E, 0x29, 0x3B)
MUTED = RGBColor(0x64, 0x74, 0x8B)
LINE = RGBColor(0xE2, 0xE8, 0xF0)
BORDER_UI = RGBColor(0xCB, 0xD5, 0xE1)
BG = RGBColor(0xF8, 0xFA, 0xFC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT_ZH = "Microsoft YaHei"
SHOTS_DIR = Path(__file__).resolve().parent / "screenshots"
TOTAL_PAGES = 9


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
    size: float = 12.5,
    bold: bool = False,
    color: RGBColor = INK,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    space_after: float = 3.5,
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
    bar_h = 0.26 if bar_label else 0.0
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
        _add_text(slide, left + 0.1, top + 0.03, box_w - 0.2, 0.2, bar_label, size=9.0, bold=True, color=NAVY, space_after=0)

    slide.shapes.add_picture(buf, Inches(left + pad), Inches(top + bar_h + pad), width=Inches(pic_w), height=Inches(pic_h))
    return box_w, box_h


def _add_header(slide, page_no: int, title: str, subtitle: str = "") -> None:
    _set_bg(slide, BG)
    _add_rect(slide, 0, 0, 13.333, 0.08, fill=NAVY, rounded=False)
    _add_text(slide, 0.6, 0.3, 12.1, 0.46, title, size=22, bold=True, color=NAVY)
    if subtitle:
        _add_text(slide, 0.6, 0.8, 12.1, 0.3, subtitle, size=11.6, color=MUTED)
    _add_text(slide, 0.6, 7.1, 8.0, 0.25, "Quality AI Copilot · 功能界面与串联使用说明", size=9.0, color=MUTED)
    _add_text(slide, 11.8, 7.1, 0.9, 0.25, f"{page_no:02d} / {TOTAL_PAGES:02d}", size=9.0, bold=True, color=MUTED, align=PP_ALIGN.RIGHT)


def _add_link_footer(slide, text: str) -> None:
    _add_rect(slide, 0.6, 6.56, 12.13, 0.42, fill=GREEN_BG, line=GREEN, line_pt=0.8)
    _add_text(slide, 0.78, 6.64, 11.8, 0.28, text, size=10.6, bold=True, color=GREEN, space_after=0)


def _style_cell(cell, text: str, *, size: float = 11.5, bold: bool = False, color: RGBColor = INK, bg: RGBColor | None = None):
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
    run = p.add_run()
    run.text = text
    run.font.name = FONT_ZH
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def _add_side_cards(slide, left: float, top: float, width: float, items: list[tuple[str, RGBColor, str]], heights: list[float]) -> None:
    y = top
    for (title, col, body), h in zip(items, heights):
        _add_rect(slide, left, y, width, h, fill=WHITE, line=LINE)
        _add_rect(slide, left, y, 0.09, h, fill=col, rounded=False)
        _add_text(slide, left + 0.2, y + 0.09, width - 0.3, 0.28, title, size=12.0, bold=True, color=col, space_after=2)
        _add_text(slide, left + 0.2, y + 0.4, width - 0.3, h - 0.46, body, size=10.9, color=INK, space_after=2.5)
        y += h + 0.14


def build_deck(out_path: Path) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # =========================================================================
    # Slide 1: Cover / Index
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    _set_bg(s1, WHITE)
    _add_rect(s1, 0, 0, 13.333, 0.14, fill=NAVY, rounded=False)
    _add_text(s1, 0.8, 1.0, 11.5, 0.72, "Quality AI Copilot · 系统使用说明", size=34, bold=True, color=NAVY)
    _add_text(s1, 0.8, 1.82, 11.5, 0.42, "讲清两件事：8 个界面怎么串起来用 + 每个界面具体怎么点", size=15.5, color=MUTED)

    toc = [
        ("P02", "串联用法总图", "4 条日常工作动线：预警处置闭环 / 临时查数跟踪 / 前期配置 / 管理员维护"),
        ("P03", "界面 01 · ML 预测预警", "看风险榜与成效卡、点 AI 排查、现场核查、生成 8D 初稿、配置重训"),
        ("P04", "界面 02 · 智能分析", "直接提问或带入机台分析、看指标卡与对比表、导出报告与追问"),
        ("P05", "界面 03 · 自动巡检", "建定时任务、开 ML 雷达触发防刷屏、连企微/钉钉群机器人"),
        ("P06", "界面 04 · 风险事件", "自动归集去重、筛选与状态流转、一键带回智能分析继续追查"),
        ("P07", "界面 05 & 06 · 知识库 + 技能库", "上传厂内 SOP/案例（含 PDF 扫描件）、启用与新建分析模板"),
        ("P08", "界面 07 · 长期记忆", "核查自动回流、手动记偏好、团队/个人区分、48 小时误报降噪"),
        ("P09", "界面 08 · 用户与审计 + 上手速查", "开账号分角色、车间隔离、查审计日志 + 不同岗位第一步点哪里"),
    ]
    for idx, (pg, name, desc) in enumerate(toc):
        r, c = divmod(idx, 2)
        x = 0.8 + c * 6.0
        y = 2.58 + r * 1.04
        _add_rect(s1, x, y, 5.7, 0.86, fill=BG, line=LINE)
        _add_rect(s1, x + 0.14, y + 0.22, 0.62, 0.4, fill=NAVY)
        _add_text(s1, x + 0.14, y + 0.26, 0.62, 0.3, pg, size=10.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER, space_after=0)
        _add_text(s1, x + 0.9, y + 0.12, 4.65, 0.28, name, size=12.5, bold=True, color=NAVY, space_after=1)
        _add_text(s1, x + 0.9, y + 0.44, 4.65, 0.34, desc, size=10.3, color=MUTED, space_after=0)

    # =========================================================================
    # Slide 2: How All Screens Connect (4 End-to-End Flows)
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    _add_header(s2, 2, "一、几个界面串起来怎么用？（4 条日常工作动线）", "日常工作按这 4 条路径流转，界面之间通过按钮和数据自动衔接")

    # Flow 1 (Main loop, bigger box)
    _add_rect(s2, 0.6, 1.3, 12.13, 2.22, fill=WHITE, line=BLUE, line_pt=1.2)
    _add_text(s2, 0.8, 1.4, 11.7, 0.28, "动线 1（日常主线）：自动巡检发群 → 预警榜查机台 → AI 排查原因 → 现场核查 → 分叉联动", size=12.5, bold=True, color=BLUE)
    f1_nodes = [
        ("① 自动巡检", "早 8 点自动扫全车间\n高风险推企微/钉钉群"),
        ("② ML 预测预警", "看排第一的高风险机台\n点行末「AI 排查」"),
        ("③ 智能分析", "自动对比同款其他机台\n出结论与排查步骤"),
        ("④ 回预测预警核查", "点「现场核查」标：\n真异常 / 误报 / 已处置"),
    ]
    for i, (nt, nd) in enumerate(f1_nodes):
        nx = 0.8 + i * 3.0
        _add_rect(s2, nx, 1.78, 2.66, 0.98, fill=BLUE_BG, line=LINE)
        _add_text(s2, nx + 0.12, 1.84, 2.42, 0.26, nt, size=11.2, bold=True, color=NAVY, space_after=2)
        _add_text(s2, nx + 0.12, 2.12, 2.42, 0.58, nd, size=10.4, color=INK, space_after=1)
        if i < 3:
            _add_text(s2, nx + 2.68, 2.1, 0.3, 0.3, "→", size=14, bold=True, color=BLUE, align=PP_ALIGN.CENTER, space_after=0)
    _add_rect(s2, 0.8, 2.9, 11.73, 0.48, fill=GREEN_BG, line=GREEN, line_pt=0.7)
    _add_text(
        s2, 0.95, 2.97, 11.45, 0.34,
        "核查后自动联动：标「误报 / 已处置」→ 记入「长期记忆」且 48h 内不重复告警  ｜  标「真异常」→ 记入「长期记忆」并点「生成 8D 初稿」跳回智能分析出 D1–D5 初稿",
        size=10.4, bold=True, color=GREEN, space_after=0,
    )

    # Flow 2
    _add_rect(s2, 0.6, 3.7, 12.13, 1.02, fill=WHITE, line=LINE)
    _add_text(s2, 0.8, 3.78, 11.7, 0.26, "动线 2（临时查数与跟踪）：智能分析提问 → 风险事件自动归档去重 → 改状态或接力追查", size=12.0, bold=True, color=NAVY)
    _add_text(
        s2, 0.8, 4.1, 11.7, 0.52,
        "在「智能分析」打字提问  →  查出的异常自动进入「风险事件」（同对象合并累加次数）  →  点「查看详情」更新状态（待确认/跟踪中/已关闭），或点「深入分析」带历史证据回到智能分析。",
        size=10.9, color=INK,
    )

    # Flow 3
    _add_rect(s2, 0.6, 4.86, 12.13, 1.02, fill=WHITE, line=LINE)
    _add_text(s2, 0.8, 4.94, 11.7, 0.26, "动线 3（前期配置一次，后续自动生效）：知识库 + 技能库 + 长期记忆 → 自动注入每次分析", size=12.0, bold=True, color=NAVY)
    _add_text(
        s2, 0.8, 5.26, 11.7, 0.52,
        "上传厂内 SOP/历史案例到「知识库」 + 在「技能库」启用/新建模板 + 在「长期记忆」写偏好与背景  →  以后每次在「智能分析」和「自动巡检」跑报告时自动检索、套用和参考。",
        size=10.9, color=INK,
    )

    # Flow 4
    _add_rect(s2, 0.6, 6.02, 12.13, 0.9, fill=WHITE, line=LINE)
    _add_text(s2, 0.8, 6.1, 11.7, 0.26, "动线 4（管理员维护）：用户与审计开账号分权 + 预测预警配每周自动重训", size=12.0, bold=True, color=NAVY)
    _add_text(
        s2, 0.8, 6.4, 11.7, 0.42,
        "在「用户与审计」建账号、分 4 级权限与可见车间、查审计日志  ｜  在「ML 预测预警」点顶部「重训计划与历史」开启每周凌晨自动更新模型。",
        size=10.9, color=INK,
    )

    # =========================================================================
    # Slide 3: Screen 01 — ML Forecast Workbench
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, 3, "界面 01｜ML 预测预警（入口：页面右上角）", "看全车间机台风险排序，做排查、核查、出 8D 初稿和重训配置")

    _add_ui_shot(s3, "01_workbench.png", left=0.6, top=1.28, max_w=7.65, max_h=5.12, bar_label="界面 01 · ML 预测预警工作台")
    _add_side_cards(
        s3, 8.42, 1.28, 4.31,
        [
            ("界面看什么", NAVY, "• 顶部 4 卡（可切近 7/30 天）：核查次数、有效率、雷达巡检次数、定时重训状态。\n• 列表按风险分置顶，展示实测最低值、下卡预测/下界、规格下限和趋势标签。"),
            ("怎么筛 & 每行按钮怎么点", BLUE, "• 可搜机台号/料号，按检验项与等级过滤。\n• 点「AI 排查」：带参数跳转做单机对比。\n• 点「现场核查」：标真异常/误报/已处置。\n• 标真异常后点「生成 8D 初稿」出 D1–D5。"),
            ("顶部按钮怎么用", GREEN, "• 「重训计划与历史」：设每周凌晨自动重训并看历史精度。\n• 「拉取最新 MOM 重训」：手动立即更新。"),
        ],
        [1.56, 2.02, 1.26],
    )
    _add_link_footer(s3, "联动：点「AI 排查 / 生成 8D 初稿」→ 跳转「智能分析」；点「现场核查」→ 自动写入「长期记忆」并更新顶部成效卡。")

    # =========================================================================
    # Slide 4: Screen 02 — Smart Analysis
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    _add_header(s4, 4, "界面 02｜智能分析（入口：默认首页 / 左侧「+ 新建分析」）", "直接打字提问，或接收预警榜/风险台账带入的问题自动出报告")

    _add_side_cards(
        s4, 0.6, 1.28, 4.35,
        [
            ("怎么发起分析", BLUE, "• 底部输入框直接打字问（如“排查 G02022474 近期波动”“分析早班异常”）。\n• 或从预测预警/风险事件点按钮自动带入。\n• 左侧下方保存历史会话，可随时点开回看。"),
            ("怎么看报告内容", NAVY, "• 顶部 6 张核心指标卡：风险分、实测值、下卡预测、规格下限一目了然。\n• 正文先给核心定性，再给同款产品机台对比表、批次核查和排查步骤。"),
            ("看完后怎么操作", GREEN, "• 右上角可导出 Markdown、打印/存 PDF、或把关键结论存入「长期记忆」。\n• 底部可直接继续追问（如“波及哪些工单”）。"),
        ],
        [1.62, 1.66, 1.56],
    )
    _add_ui_shot(s4, "02_report.png", left=5.12, top=1.28, max_w=7.61, max_h=5.12, bar_label="界面 02 · 智能分析报告（示例：G02022474 单机排查）")
    _add_link_footer(s4, "联动：分析时自动查「知识库」「技能库」「长期记忆」；识别出的异常自动汇总写入「风险事件」。")

    # =========================================================================
    # Slide 5: Screen 03 — Scheduled Patrol
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, 5, "界面 03｜自动巡检（入口：左侧菜单「自动巡检」）", "配置定时自动分析任务，异常结果自动推到企微 / 钉钉 / 飞书群")

    _add_ui_shot(s5, "03_schedules.png", left=0.6, top=1.28, max_w=7.85, max_h=5.12, bar_label="界面 03 · 自动质量巡检")
    _add_side_cards(
        s5, 8.62, 1.28, 4.11,
        [
            ("怎么新建任务", BLUE, "• 点右上角「创建任务」，填任务名、场景与巡检内容。\n• 设执行计划（每天/每周/按小时）与分析时间窗（如最近 24h / 7 天）。\n• 填群机器人 Webhook，点「测试推送」验证连通。"),
            ("怎么开防刷屏（雷达触发）", GREEN, "• 勾选「ML 雷达触发」并设风险分阈值（如 ≥55）。\n• 到点先快扫：产线平稳安静跳过不发群；只有检出高风险才运行深查并推告警卡。"),
            ("日常怎么管理", NAVY, "• 点任务进详情看历次运行日志与完整报告。\n• 右侧菜单支持手动「立即运行」、编辑、暂停。"),
        ],
        [1.82, 1.68, 1.34],
    )
    _add_link_footer(s5, "联动：巡检检出的新风险自动写入「风险事件」；雷达扫描与跳过次数同步汇总到「ML 预测预警」顶部成效卡。")

    # =========================================================================
    # Slide 6: Screen 04 — Risk Events Ledger
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, 6, "界面 04｜风险事件（入口：左侧菜单「风险事件」）", "自动归集分析与巡检发现的所有异常，同对象合并去重、跟踪状态")

    _add_side_cards(
        s6, 0.6, 1.28, 4.11,
        [
            ("数据怎么来的", NAVY, "• 不需要手工录入，由「智能分析」和「自动巡检」自动写入。\n• 同一机台/检验项反复出现时，自动合并到同一条并累加「出现次数」。"),
            ("怎么筛选与跟进", AMBER, "• 顶部可按状态、严重程度、场景或机台号筛选。\n• 点行末「查看详情」核对证据，按处理进度把状态改为「待确认 / 跟踪中 / 已关闭 / 已忽略」。"),
            ("怎么接力深查", BLUE, "• 在风险详情页点「深入分析」，系统自动把这条风险的历史证据带回「智能分析」继续追查。"),
        ],
        [1.68, 1.82, 1.34],
    )
    _add_ui_shot(s6, "04_risks.png", left=4.88, top=1.28, max_w=7.85, max_h=5.12, bar_label="界面 04 · 风险事件台账")
    _add_link_footer(s6, "联动：接收「智能分析」与「自动巡检」产出的风险；详情页点「深入分析」可一键跳回「智能分析」。")

    # =========================================================================
    # Slide 7: Screen 05 & 06 — Knowledge Base + Skills
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, 7, "界面 05 & 06｜知识库 与 技能库（左侧菜单）", "前期配置一次：知识库放厂内文档，技能库放标准分析模板")

    # Left: Knowledge
    _add_rect(s7, 0.6, 1.26, 5.92, 5.14, fill=WHITE, line=LINE)
    _add_rect(s7, 0.6, 1.26, 5.92, 0.38, fill=BLUE, rounded=False)
    _add_text(s7, 0.78, 1.31, 5.56, 0.26, "界面 05 · 知识库（上传 SOP 与历史案例）", size=12.0, bold=True, color=WHITE)
    _add_ui_shot(s7, "05_knowledge.png", left=0.76, top=1.74, max_w=5.6, max_h=3.22, bar_label="知识库列表与上传入口")
    _add_text(
        s7, 0.78, 5.06, 5.56, 1.24,
        "• 点右上角「上传文档」，支持 PDF（含表格和扫描件 OCR）、Word、文本。\n"
        "• 按场景（LED 封装/SMT）和类型（SOP/案例）分类，可搜索、查看或删除。\n"
        "• 传完自动生效，分析对应场景时自动检索引用，无需手动勾选。",
        size=10.6, color=INK, space_after=3,
    )

    # Right: Skills
    _add_rect(s7, 6.81, 1.26, 5.92, 5.14, fill=WHITE, line=LINE)
    _add_rect(s7, 6.81, 1.26, 5.92, 0.38, fill=NAVY_MID, rounded=False)
    _add_text(s7, 6.99, 1.31, 5.56, 0.26, "界面 06 · 技能库（标准排查套路与模板）", size=12.0, bold=True, color=WHITE)
    _add_ui_shot(s7, "07_skills.png", left=6.97, top=1.74, max_w=5.6, max_h=3.22, bar_label="内置 4 套技能与创建/安装入口")
    _add_text(
        s7, 6.99, 5.06, 5.56, 1.24,
        "• 内置 4 套常用技能（多机台对比、推拉力审计、交接班简报、良率排查）。\n"
        "• 可点「复制改造」「停用」「导出」；点「创建技能」可表单或对话新建。\n"
        "• 涉及建任务等变更操作强制弹出人工确认按钮，不会自动执行。",
        size=10.6, color=INK, space_after=3,
    )
    _add_link_footer(s7, "联动：配置完成后，「智能分析」与「自动巡检」在每次排查时自动检索知识库并套用匹配技能。")

    # =========================================================================
    # Slide 8: Screen 07 — Long-Term Memories
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    _add_header(s8, 8, "界面 07｜长期记忆（入口：左侧菜单「长期记忆」）", "沉淀现场核查结论、产线背景与个人输出偏好，并控制误报 48 小时降噪")

    _add_ui_shot(s8, "06_memories.png", left=0.6, top=1.28, max_w=7.85, max_h=5.12, bar_label="界面 07 · 长期记忆")
    _add_side_cards(
        s8, 8.62, 1.28, 4.11,
        [
            ("两条写入方式", BLUE, "• 自动回流：在「ML 预测预警」点现场核查并勾选同步记忆，自动带「ML 现场核查回流」标签写入。\n• 手动新增：点右上角「新增记忆」记录汇报风格偏好或产线背景。"),
            ("团队共享 vs 个人私有", GREEN, "• 「团队共享」：核实结论与产线背景，同组接班与后续分析均可参考。\n• 「个人私有」：只影响你自己的报告格式偏好。"),
            ("降噪与日常维护", NAVY, "• 标为误报/已处置的回流记忆会令该机台 48 小时内不再重复告警。\n• 每条记忆随时可点右侧「编辑」「停用」「删除」。"),
        ],
        [1.76, 1.52, 1.56],
    )
    _add_link_footer(s8, "联动：接收「ML 预测预警」核查回流与「智能分析」沉淀结论，反哺下次告警降噪与报告生成。")

    # =========================================================================
    # Slide 9: Screen 08 (Users & Audit) + Role Quick-Start Table
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    _add_header(s9, 9, "界面 08｜用户与审计 + 不同角色上手第一步", "管理员管账号权限与审计日志；普通用户按角色只需记住 1–2 个入口")

    _add_rect(s9, 0.6, 1.26, 12.13, 1.72, fill=WHITE, line=NAVY_MID, line_pt=1.1)
    _add_rect(s9, 0.6, 1.26, 0.14, 1.72, fill=NAVY, rounded=False)
    _add_text(s9, 0.92, 1.36, 11.5, 0.28, "界面 08 · 用户与审计（左侧菜单，仅管理员可见）", size=13.5, bold=True, color=NAVY)
    _add_text(
        s9, 0.92, 1.7, 11.5, 1.18,
        "• 开账号与分权：新建用户并分配 4 种角色——viewer（只读看报告）/ analyst（提问、核查）/ supervisor（配巡检、重训）/ admin（管用户审计），可勾选允许访问的车间。\n"
        "• 账号与密码控制：新用户首登强制改密；连续输错密码自动锁定；员工离职一键停用并强制下线。\n"
        "• 审计日志查询：切到「审计日志」页签，按用户、动作类型和时间查登录、核查、改巡检、传文档、重训全记录。",
        size=11.0, color=INK, space_after=4,
    )

    _add_text(s9, 0.6, 3.18, 11.0, 0.32, "不同岗位日常上手速查（登录后第一步点哪里）", size=13.8, bold=True, color=NAVY)
    rtbl = s9.shapes.add_table(5, 3, Inches(0.6), Inches(3.56), Inches(12.13), Inches(3.32)).table
    rtbl.columns[0].width = Inches(2.0)
    rtbl.columns[1].width = Inches(2.6)
    rtbl.columns[2].width = Inches(7.53)
    for c, h in enumerate(["角色", "先点哪个入口", "串联操作步骤"]):
        _style_cell(rtbl.cell(0, c), h, size=11.5, bold=True, color=WHITE, bg=NAVY)
    rrows = [
        ["一线质量同事", "右上角「ML 预测预警」", "看高风险机台 → 点「AI 排查」看对比 → 现场复测后点「现场核查」→ 真异常点「生成 8D 初稿」。"],
        ["车间主管 / 班长", "工作群 +「风险事件」", "早班看自动巡检群提醒 → 进「风险事件」改跟进状态 → 需深查点「深入分析」回到智能分析。"],
        ["运营 / 管理层", "工作群 +「成效卡片」", "看群里每日摘要 → 进「ML 预测预警」看顶部 7/30 天核查次数、有效率与巡检统计。"],
        ["管理员 / IT", "「用户与审计」+「重训」", "开账号分角色和车间 → 传厂内文档到「知识库」→ 配好「自动巡检」与每周凌晨自动重训。"],
    ]
    for r_i, rv in enumerate(rrows, 1):
        bg = WHITE if r_i % 2 == 1 else BG
        for c, val in enumerate(rv):
            _style_cell(rtbl.cell(r_i, c), val, size=11.2, bold=(c == 0), color=NAVY if c == 0 else INK, bg=bg)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "quality-ai-copilot-pitch.pptx"
    saved = build_deck(target)
    print(f"Generated: {saved} ({saved.stat().st_size:,} bytes)")
