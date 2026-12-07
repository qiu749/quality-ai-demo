"""生成极简图解版 9 页《Quality AI Copilot 看图秒懂使用指南》PPT
（极少文字、大图居中、真实界面上直接叠加 ①②③ 定位圆点 + 底部一行极简短标签，无大段文字）。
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
BLUE = RGBColor(0x25, 0x63, 0xEB)
BLUE_SOFT = RGBColor(0xEF, 0xF6, 0xFF)
GREEN = RGBColor(0x05, 0x96, 0x69)
GREEN_SOFT = RGBColor(0xEC, 0xFD, 0xF5)
RED = RGBColor(0xDC, 0x26, 0x26)
RED_SOFT = RGBColor(0xFE, 0xF2, 0xF2)
INK = RGBColor(0x0F, 0x17, 0x2A)
MUTED = RGBColor(0x64, 0x74, 0x8B)
LINE = RGBColor(0xE2, 0xE8, 0xF0)
BORDER = RGBColor(0xCB, 0xD5, 0xE1)
BG = RGBColor(0xF1, 0xF5, 0xF9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT_ZH = "Microsoft YaHei"
SHOTS_DIR = Path(__file__).resolve().parent / "screenshots"
TOTAL_PAGES = 9


def _set_bg(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _rect(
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
    sh = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
        Inches(left),
        Inches(top),
        Inches(width),
        Inches(height),
    )
    if rounded:
        sh.adjustments[0] = 0.08
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    if line is not None:
        sh.line.color.rgb = line
        sh.line.width = Pt(line_pt)
    else:
        sh.line.fill.background()
    return sh


def _text(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    *,
    size: float = 12,
    bold: bool = False,
    color: RGBColor = INK,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    space_after: float = 2.0,
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = tf.margin_right = Pt(2)
    tf.margin_top = tf.margin_bottom = Pt(1)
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


def _pin_circle(slide, cx: float, cy: float, num: int, *, diameter: float = 0.30, fill: RGBColor = BLUE) -> None:
    r = diameter / 2.0
    sh = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - r), Inches(cy - r), Inches(diameter), Inches(diameter))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.color.rgb = WHITE
    sh.line.width = Pt(2.0)
    tf = sh.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = str(num)
    run.font.name = FONT_ZH
    run.font.size = Pt(11 if diameter >= 0.28 else 9.5)
    run.font.bold = True
    run.font.color.rgb = WHITE


def _add_pin_shot(
    slide,
    filename: str,
    area_left: float,
    area_top: float,
    area_w: float,
    area_h: float,
    pins: list[tuple[int, float, float]],
    *,
    center_x: bool = True,
    pin_size: float = 0.30,
) -> tuple[float, float, float, float]:
    """Place a centered aspect-preserving screenshot with a thin crisp frame and exact numbered pin overlays."""
    src = SHOTS_DIR / filename
    with Image.open(src) as im:
        im = im.convert("RGB")
        aspect = im.width / im.height
        if area_w / area_h > aspect:
            pic_h = area_h
            pic_w = pic_h * aspect
        else:
            pic_w = area_w
            pic_h = pic_w / aspect
        if im.width > 1600:
            im = im.resize((1600, int(im.height * (1600 / im.width))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        buf.seek(0)

    img_left = area_left + (area_w - pic_w) / 2.0 if center_x else area_left
    img_top = area_top + (area_h - pic_h) / 2.0

    _rect(
        slide,
        img_left - 0.03,
        img_top - 0.03,
        pic_w + 0.06,
        pic_h + 0.06,
        fill=WHITE,
        line=BORDER,
        line_pt=1.2,
        rounded=False,
    )
    slide.shapes.add_picture(buf, Inches(img_left), Inches(img_top), width=Inches(pic_w), height=Inches(pic_h))

    for num, xp, yp in pins:
        _pin_circle(slide, img_left + pic_w * (xp / 100.0), img_top + pic_h * (yp / 100.0), num, diameter=pin_size)

    return img_left, img_top, pic_w, pic_h


def _screen_header(slide, page_no: int, num_tag: str, title: str, entry: str, link_tag: str) -> None:
    _set_bg(slide, BG)
    _rect(slide, 0, 0, 13.333, 0.06, fill=NAVY, rounded=False)
    # Number pill
    _rect(slide, 0.6, 0.24, 0.52, 0.34, fill=NAVY)
    _text(slide, 0.6, 0.27, 0.52, 0.28, num_tag, size=11, bold=True, color=WHITE, align=PP_ALIGN.CENTER, space_after=0)
    # Title
    _text(slide, 1.24, 0.2, 4.6, 0.42, title, size=20, bold=True, color=NAVY, space_after=0)
    # Entry pill
    _rect(slide, 5.7, 0.26, 2.35, 0.3, fill=WHITE, line=LINE)
    _text(slide, 5.7, 0.29, 2.35, 0.24, entry, size=10, color=MUTED, align=PP_ALIGN.CENTER, space_after=0)
    # Link pill right
    _rect(slide, 8.95, 0.26, 3.78, 0.3, fill=GREEN_SOFT, line=RGBColor(0xA7, 0xF3, 0xD0))
    _text(slide, 9.0, 0.29, 3.68, 0.24, link_tag, size=10, bold=True, color=GREEN, align=PP_ALIGN.CENTER, space_after=0)
    # Footer page no
    _text(slide, 11.8, 7.18, 0.93, 0.22, f"{page_no:02d} / {TOTAL_PAGES:02d}", size=9, bold=True, color=MUTED, align=PP_ALIGN.RIGHT, space_after=0)


def _legend_strip(slide, items: list[tuple[int, str, str]], *, top: float = 6.18) -> None:
    n = len(items)
    gap = 0.16
    total_w = 12.13
    card_w = (total_w - gap * (n - 1)) / n
    for i, (num, head, sub) in enumerate(items):
        x = 0.6 + i * (card_w + gap)
        _rect(slide, x, top, card_w, 0.88, fill=WHITE, line=LINE)
        _pin_circle(slide, x + 0.3, top + 0.44, num, diameter=0.28)
        _text(slide, x + 0.56, top + 0.14, card_w - 0.68, 0.28, head, size=12, bold=True, color=NAVY, space_after=1)
        _text(slide, x + 0.56, top + 0.44, card_w - 0.68, 0.36, sub, size=10.3, color=MUTED, space_after=0)


def build_single_screen_slide(
    prs,
    blank,
    *,
    page_no: int,
    num_tag: str,
    title: str,
    entry: str,
    link_tag: str,
    shot_file: str,
    items: list[tuple[int, float, float, str, str]],
) -> None:
    s = prs.slides.add_slide(blank)
    _screen_header(s, page_no, num_tag, title, entry, link_tag)
    _add_pin_shot(
        s,
        shot_file,
        area_left=0.6,
        area_top=0.74,
        area_w=12.13,
        area_h=5.26,
        pins=[(i, x, y) for i, x, y, _, _ in items],
    )
    _legend_strip(s, [(i, h, sub) for i, _, _, h, sub in items])


def build_deck(out_path: Path) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # =========================================================================
    # P01: Ultra-clean Visual Cover
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    _set_bg(s1, WHITE)
    _rect(s1, 0, 0, 13.333, 0.12, fill=NAVY, rounded=False)
    _text(s1, 0.85, 1.35, 11.6, 0.85, "Quality AI Copilot", size=44, bold=True, color=NAVY)
    _text(s1, 0.85, 2.28, 11.6, 0.55, "功能界面与串联图解 · 看图 3 分钟上手", size=20, color=MUTED)

    pills = [
        ("01", "ML 预测预警"),
        ("02", "智能分析"),
        ("03", "自动巡检"),
        ("04", "风险事件"),
        ("05", "知识库"),
        ("06", "技能库"),
        ("07", "长期记忆"),
        ("08", "用户与审计"),
    ]
    for idx, (pn, pt) in enumerate(pills):
        r, c = divmod(idx, 4)
        x = 0.85 + c * 2.95
        y = 3.6 + r * 1.15
        _rect(s1, x, y, 2.7, 0.88, fill=BG, line=LINE)
        _rect(s1, x + 0.16, y + 0.24, 0.44, 0.4, fill=BLUE if idx < 4 else NAVY)
        _text(s1, x + 0.16, y + 0.28, 0.44, 0.3, pn, size=10.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER, space_after=0)
        _text(s1, x + 0.72, y + 0.28, 1.85, 0.34, pt, size=13.5, bold=True, color=NAVY, space_after=0)

    _text(s1, 0.85, 6.72, 11.6, 0.3, "P02 一张图看懂怎么串起来   ·   P03–P09 8 个界面标号图解", size=11.5, color=MUTED)

    # =========================================================================
    # P02: One-Page Visual Connection Map
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    _set_bg(s2, BG)
    _rect(s2, 0, 0, 13.333, 0.06, fill=NAVY, rounded=False)
    _text(s2, 0.6, 0.28, 12.1, 0.48, "一张图看懂：8 个界面怎么串起来用", size=24, bold=True, color=NAVY)
    _text(s2, 11.8, 7.18, 0.93, 0.22, f"02 / {TOTAL_PAGES:02d}", size=9, bold=True, color=MUTED, align=PP_ALIGN.RIGHT)

    # Main loop container
    _rect(s2, 0.6, 1.0, 12.13, 3.65, fill=WHITE, line=RGBColor(0xBF, 0xDB, 0xFE), line_pt=1.5)
    _text(s2, 0.85, 1.18, 8.0, 0.34, "日常主循环（每天都在走）", size=14, bold=True, color=BLUE)

    nodes = [
        ("1", "自动巡检", "早 8 点扫全车间", "推工作群"),
        ("2", "ML 预测预警", "红灯机台排第一", "点「AI 排查」"),
        ("3", "智能分析", "对比同款出步骤", "现场复测"),
        ("4", "点「现场核查」", "标真异常 / 误报", ""),
    ]
    for i, (sn, title, sub, arr_txt) in enumerate(nodes):
        x = 0.88 + i * 3.02
        _rect(s2, x, 1.68, 2.38, 1.56, fill=BLUE_SOFT, line=RGBColor(0x93, 0xC5, 0xFD))
        _pin_circle(s2, x + 1.19, 1.98, int(sn), diameter=0.34)
        _text(s2, x + 0.12, 2.24, 2.14, 0.34, title, size=14.5, bold=True, color=NAVY, align=PP_ALIGN.CENTER, space_after=2)
        _text(s2, x + 0.12, 2.66, 2.14, 0.34, sub, size=11.5, color=MUTED, align=PP_ALIGN.CENTER, space_after=0)
        if arr_txt:
            _text(s2, x + 2.38, 2.16, 0.64, 0.24, arr_txt, size=9.2, bold=True, color=BLUE, align=PP_ALIGN.CENTER, space_after=0)
            _text(s2, x + 2.38, 2.38, 0.64, 0.34, "→", size=18, bold=True, color=BLUE, align=PP_ALIGN.CENTER, space_after=0)

    # Branch split pills
    _rect(s2, 0.88, 3.55, 5.65, 0.82, fill=GREEN_SOFT, line=RGBColor(0xA7, 0xF3, 0xD0))
    _text(s2, 1.08, 3.68, 5.25, 0.56, "标「误报 / 已处置」  →  写入 长期记忆  →  48 小时不重复告警", size=12.5, bold=True, color=GREEN, valign=MSO_ANCHOR.MIDDLE, space_after=0)

    _rect(s2, 6.82, 3.55, 5.65, 0.82, fill=RED_SOFT, line=RGBColor(0xFE, 0xCA, 0xCA))
    _text(s2, 7.02, 3.68, 5.25, 0.56, "标「确认真异常」  →  写入 长期记忆  →  点「生成 8D 初稿」", size=12.5, bold=True, color=RED, valign=MSO_ANCHOR.MIDDLE, space_after=0)

    # 3 crisp auxiliary lanes
    sub_lanes = [
        ("临时提问与跟踪", "智能分析提问  →  风险事件去重  →  改状态 / 继续追查"),
        ("配一次 · 长期自动生效", "知识库传 SOP  +  技能库模板  +  长期记忆  →  自动注入分析"),
        ("管理员后台维护", "用户与审计（角色与日志）  +  预测页（每周自动重训）"),
    ]
    for i, (lt, lc) in enumerate(sub_lanes):
        x = 0.6 + i * 4.1
        _rect(s2, x, 4.92, 3.93, 1.88, fill=WHITE, line=LINE)
        _rect(s2, x, 4.92, 3.93, 0.08, fill=NAVY, rounded=False)
        _text(s2, x + 0.22, 5.16, 3.5, 0.34, lt, size=13, bold=True, color=MUTED)
        _text(s2, x + 0.22, 5.58, 3.5, 1.0, lc, size=13.5, bold=True, color=NAVY, space_after=4)

    # =========================================================================
    # P03–P06 & P08: Single Large Pin-Annotated Screens
    # =========================================================================
    build_single_screen_slide(
        prs, blank,
        page_no=3, num_tag="01", title="ML 预测预警", entry="入口：右上角",
        link_tag="联动 → 智能分析 / 长期记忆",
        shot_file="01_workbench.png",
        items=[
            (1, 19.2, 16.0, "定时重训", "设每周自动更新模型"),
            (2, 50.0, 25.0, "成效看板", "看 7/30 天核查与巡检"),
            (3, 19.5, 51.5, "风险置顶榜", "红灯排最前，搜机台秒查"),
            (4, 90.2, 52.0, "三键闭环", "排查 · 核查 · 8D 初稿"),
        ],
    )

    build_single_screen_slide(
        prs, blank,
        page_no=4, num_tag="02", title="智能分析", entry="入口：默认首页",
        link_tag="联动 → 风险事件 / 长期记忆",
        shot_file="02_report.png",
        items=[
            (1, 56.0, 88.0, "提问 / 追问", "打字问或预警页一键带入"),
            (2, 46.0, 44.0, "指标 + 对比表", "核心数字卡与同款机台对比"),
            (3, 84.0, 23.5, "一键带走", "导出文档 · 打印 PDF · 存记忆"),
        ],
    )

    build_single_screen_slide(
        prs, blank,
        page_no=5, num_tag="03", title="自动巡检", entry="入口：左侧菜单",
        link_tag="联动 → 企微/钉钉群 / 风险事件",
        shot_file="03_schedules.png",
        items=[
            (1, 94.0, 12.5, "创建任务", "定时间、绑企微/钉钉群"),
            (2, 34.0, 38.5, "雷达防刷屏", "平稳跳过，高风险才推群"),
            (3, 73.0, 38.5, "执行记录", "看结果日志，支持手动补跑"),
        ],
    )

    build_single_screen_slide(
        prs, blank,
        page_no=6, num_tag="04", title="风险事件", entry="入口：左侧菜单",
        link_tag="联动 ← 分析/巡检  → 继续追查",
        shot_file="04_risks.png",
        items=[
            (1, 46.0, 25.5, "多维筛选", "按状态、等级、机台号快搜"),
            (2, 88.5, 37.5, "合并去重", "同对象重复异常自动累加次数"),
            (3, 95.0, 37.5, "跟进闭环", "改处理状态或带回智能分析"),
        ],
    )

    # =========================================================================
    # P07: 05 知识库 & 06 技能库 (Clean Side-by-Side Pin Diagrams)
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _screen_header(s7, 7, "05·06", "知识库 & 技能库", "入口：左侧菜单", "配一次 → 自动注入每次分析")

    # Left: 05 Knowledge
    _rect(s7, 0.6, 0.78, 5.95, 6.26, fill=WHITE, line=LINE)
    _text(s7, 0.8, 0.9, 5.5, 0.34, "05 · 知识库（上传厂内 SOP / 案例）", size=14, bold=True, color=NAVY)
    _add_pin_shot(s7, "05_knowledge.png", 0.78, 1.32, 5.59, 3.6, [(1, 94.0, 12.5), (2, 60.5, 38.5)], pin_size=0.26)
    for idx, (num, h, sub) in enumerate([(1, "上传文档", "支持 PDF 表格/扫描件、Word"), (2, "按车间分类", "传完自动生效，分析自动引用")]):
        y = 5.14 + idx * 0.86
        _rect(s7, 0.78, y, 5.59, 0.74, fill=BG, line=LINE)
        _pin_circle(s7, 1.08, y + 0.37, num, diameter=0.26)
        _text(s7, 1.34, y + 0.1, 4.85, 0.26, h, size=11.5, bold=True, color=NAVY, space_after=1)
        _text(s7, 1.34, y + 0.38, 4.85, 0.28, sub, size=10.3, color=MUTED, space_after=0)

    # Right: 06 Skills
    _rect(s7, 6.78, 0.78, 5.95, 6.26, fill=WHITE, line=LINE)
    _text(s7, 6.98, 0.9, 5.5, 0.34, "06 · 技能库（标准分析模板）", size=14, bold=True, color=NAVY)
    _add_pin_shot(s7, "07_skills.png", 6.96, 1.32, 5.59, 3.6, [(1, 94.0, 12.5), (2, 32.0, 44.0), (3, 91.0, 44.0)], pin_size=0.26)
    for idx, (num, h, sub) in enumerate([
        (1, "创建 / 安装", "一句话造新模板或传技能包"),
        (2, "内置 4 套模板", "生效中自动匹配；右侧可复制改造或停用（③）"),
    ]):
        y = 5.14 + idx * 0.86
        _rect(s7, 6.96, y, 5.59, 0.74, fill=BG, line=LINE)
        _pin_circle(s7, 7.26, y + 0.37, num, diameter=0.26)
        _text(s7, 7.52, y + 0.1, 4.85, 0.26, h, size=11.5, bold=True, color=NAVY, space_after=1)
        _text(s7, 7.52, y + 0.38, 4.85, 0.28, sub, size=10.3, color=MUTED, space_after=0)

    # =========================================================================
    # P08: 07 长期记忆
    # =========================================================================
    build_single_screen_slide(
        prs, blank,
        page_no=8, num_tag="07", title="长期记忆", entry="入口：左侧菜单",
        link_tag="联动 ← 现场核查  → 48h 降噪",
        shot_file="06_memories.png",
        items=[
            (1, 94.0, 12.5, "手动新增", "记个人汇报偏好或产线背景"),
            (2, 29.0, 44.0, "核查自动回流", "标误报后 48h 不重复告警"),
            (3, 51.0, 44.0, "团队 / 个人", "随时编辑、停用或删除"),
        ],
    )

    # =========================================================================
    # P09: 08 用户与审计 + 角色第一步速查
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    _screen_header(s9, 9, "08", "用户与审计 + 角色速查", "入口：左侧菜单（管理员）", "只读生产数据 · 不控机台")

    tiles = [
        ("4 级角色分权", "只读 / 分析员 / 主管 / 管理员\n按角色开放按钮"),
        ("车间可见隔离", "按人员勾选可见车间\n数据互不串看"),
        ("账号安全控制", "首登改密 · 输错锁定\n离职一键踢下线"),
        ("全量审计日志", "登录 · 核查 · 巡检 · 重训\n全部按人可查"),
    ]
    for i, (tt, td) in enumerate(tiles):
        x = 0.6 + i * 3.07
        _rect(s9, x, 0.88, 2.91, 1.65, fill=WHITE, line=LINE)
        _rect(s9, x, 0.88, 2.91, 0.08, fill=BLUE, rounded=False)
        _text(s9, x + 0.2, 1.12, 2.51, 0.32, tt, size=14, bold=True, color=NAVY)
        _text(s9, x + 0.2, 1.54, 2.51, 0.8, td, size=11.5, color=MUTED, space_after=3)

    _text(s9, 0.6, 2.86, 12.0, 0.38, "不同角色登录后，第一步点哪里？", size=16, bold=True, color=NAVY)

    roles = [
        ("一线质量", "右上角「ML 预测预警」", "看高风险 → 点 AI 排查 → 现场核查 → 真异常生成 8D 初稿", BLUE),
        ("车间主管", "工作群 +「风险事件」", "看早班群提醒 → 进风险事件改状态 → 需深查点深入分析", GREEN),
        ("运营管理", "工作群 +「成效看板」", "看每日群摘要 → 进预测页顶部看 7/30 天核查与巡检数", NAVY),
        ("管理员 / IT", "「用户与审计」+「重训」", "开账号分角色 → 知识库传文档 → 配自动巡检与每周重训", MUTED),
    ]
    for i, (r_name, r_entry, r_flow, col) in enumerate(roles):
        y = 3.38 + i * 0.92
        _rect(s9, 0.6, y, 12.13, 0.78, fill=WHITE, line=LINE)
        _rect(s9, 0.6, y, 1.65, 0.78, fill=col, rounded=False)
        _text(s9, 0.6, y + 0.22, 1.65, 0.34, r_name, size=13, bold=True, color=WHITE, align=PP_ALIGN.CENTER, space_after=0)
        _rect(s9, 2.42, y + 0.18, 2.55, 0.42, fill=BG, line=LINE)
        _text(s9, 2.42, y + 0.23, 2.55, 0.3, r_entry, size=11.5, bold=True, color=NAVY, align=PP_ALIGN.CENTER, space_after=0)
        _text(s9, 5.18, y + 0.22, 7.35, 0.36, r_flow, size=12.5, color=INK, space_after=0)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "quality-ai-copilot-pitch.pptx"
    saved = build_deck(target)
    print(f"Generated: {saved} ({saved.stat().st_size:,} bytes)")
