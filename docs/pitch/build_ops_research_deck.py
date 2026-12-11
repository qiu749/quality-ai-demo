"""生成国星光电《质量 AI 助手 · 运营管理中心交流调研汇报》配套套件：
1. 13 页 16:9 商务汇报 PPT（docs/pitch/运营管理中心交流调研汇报.pptx）
   - 内嵌全部 9 张高清实景界面截图，同步将逐页口播词写入 PPT 演讲者备注栏（Speaker Notes）
   - 通篇通俗业务表达、零技术/算法黑话、不臆测未接入事业部现状
2. 配套演讲稿（docs/pitch/运营管理中心交流调研演讲稿.md）
   - 含时间节奏表、P01–P13 逐页口播词、切页过渡句、现场互动引导及 6 大高频追问 Q&A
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

HERE = Path(__file__).resolve().parent
SHOTS_DIR = HERE / "screenshots"
OUT_PPTX = HERE / "运营管理中心交流调研汇报.pptx"
OUT_SCRIPT = HERE / "运营管理中心交流调研演讲稿.md"

# Palette aligned with the HTML report
NAVY = RGBColor(0x0F, 0x29, 0x42)
NAVY_2 = RGBColor(0x1B, 0x3B, 0x5C)
BLUE = RGBColor(0x25, 0x63, 0xEB)
BLUE_SOFT = RGBColor(0xEF, 0xF6, 0xFF)
BLUE_LINE = RGBColor(0xBF, 0xDB, 0xFE)
GREEN = RGBColor(0x04, 0x78, 0x57)
GREEN_SOFT = RGBColor(0xEC, 0xFD, 0xF5)
GREEN_LINE = RGBColor(0xA7, 0xF3, 0xD0)
AMBER = RGBColor(0xB4, 0x53, 0x09)
AMBER_SOFT = RGBColor(0xFF, 0xFB, 0xEB)
AMBER_LINE = RGBColor(0xFD, 0xE6, 0x8A)
RED = RGBColor(0xB9, 0x1C, 0x1C)
RED_SOFT = RGBColor(0xFE, 0xF2, 0xF2)
RED_LINE = RGBColor(0xFE, 0xCA, 0xCA)
INK = RGBColor(0x0F, 0x17, 0x2A)
TEXT = RGBColor(0x33, 0x41, 0x55)
MUTED = RGBColor(0x64, 0x74, 0x8B)
LINE = RGBColor(0xE2, 0xE8, 0xF0)
BORDER = RGBColor(0xCB, 0xD5, 0xE1)
BG = RGBColor(0xF4, 0xF7, 0xFB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT_ZH = "Microsoft YaHei"
TOTAL_PAGES = 13


def _set_bg(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _set_notes(slide, notes: str) -> None:
    ns = slide.notes_slide
    ns.notes_text_frame.text = notes.strip()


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
    radius: float = 0.08,
):
    sh = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
        Inches(left),
        Inches(top),
        Inches(width),
        Inches(height),
    )
    if rounded:
        sh.adjustments[0] = radius
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    if line is not None:
        sh.line.color.rgb = line
        sh.line.width = Pt(line_pt)
    else:
        sh.line.fill.background()
    return sh


def _circle(slide, cx: float, cy: float, diameter: float, label: str, *, fill: RGBColor = BLUE, size: float = 11.0):
    r = diameter / 2.0
    sh = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - r), Inches(cy - r), Inches(diameter), Inches(diameter))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.fill.background()
    tf = sh.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = label
    run.font.name = FONT_ZH
    run.font.size = Pt(size)
    run.font.bold = True
    run.font.color.rgb = WHITE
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
    line_spacing: float = 1.22,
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
        p.line_spacing = line_spacing
        run = p.add_run()
        run.text = line
        run.font.name = FONT_ZH
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return tb


def _pill(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    *,
    fill: RGBColor = BLUE_SOFT,
    line: RGBColor = BLUE_LINE,
    color: RGBColor = BLUE,
    size: float = 10.0,
    bold: bool = True,
):
    _rect(slide, left, top, width, height, fill=fill, line=line, line_pt=0.9, rounded=True, radius=0.45)
    _text(
        slide,
        left + 0.04,
        top + 0.02,
        width - 0.08,
        height - 0.04,
        text,
        size=size,
        bold=bold,
        color=color,
        align=PP_ALIGN.CENTER,
        valign=MSO_ANCHOR.MIDDLE,
        space_after=0,
        line_spacing=1.0,
    )


def _header(slide, page_no: int, section_tag: str, title: str, right_tag: str | None = None, *, right_green: bool = False):
    _set_bg(slide, BG)
    _rect(slide, 0, 0, 13.333, 0.07, fill=NAVY, rounded=False)
    # Section pill
    _rect(slide, 0.55, 0.24, 1.38, 0.30, fill=NAVY, rounded=True, radius=0.22)
    _text(
        slide, 0.55, 0.25, 1.38, 0.28, section_tag,
        size=10, bold=True, color=WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, space_after=0, line_spacing=1.0,
    )
    # Main title
    _text(slide, 2.06, 0.19, 7.6, 0.42, title, size=19.5, bold=True, color=NAVY, space_after=0, line_spacing=1.05)
    # Optional right badge
    if right_tag:
        _pill(
            slide,
            9.75,
            0.24,
            3.03,
            0.30,
            right_tag,
            fill=GREEN_SOFT if right_green else BLUE_SOFT,
            line=GREEN_LINE if right_green else BLUE_LINE,
            color=GREEN if right_green else BLUE,
            size=9.8,
        )
    # Subtle divider
    _rect(slide, 0.55, 0.66, 12.23, 0.015, fill=LINE, rounded=False)
    # Footer
    _text(
        slide, 0.55, 7.16, 7.5, 0.24,
        "国星光电 · 质量 AI 助手运营交流与需求调研",
        size=8.8, color=MUTED, space_after=0, line_spacing=1.0,
    )
    _text(
        slide, 11.75, 7.16, 1.03, 0.24,
        f"{page_no:02d} / {TOTAL_PAGES:02d}",
        size=9, bold=True, color=MUTED, align=PP_ALIGN.RIGHT, space_after=0, line_spacing=1.0,
    )


def _add_shot(slide, filename: str, left: float, top: float, max_w: float, max_h: float, caption: str | None = None):
    src = SHOTS_DIR / filename
    cap_h = 0.28 if caption else 0.0
    avail_h = max_h - cap_h - 0.06
    with Image.open(src) as im:
        im = im.convert("RGB")
        aspect = im.width / im.height
        if max_w / avail_h > aspect:
            pic_h = avail_h
            pic_w = pic_h * aspect
        else:
            pic_w = max_w
            pic_h = pic_w / aspect
        if im.width > 1600:
            im = im.resize((1600, int(im.height * (1600 / im.width))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=90, optimize=True)
        buf.seek(0)

    img_l = left + (max_w - pic_w) / 2.0
    img_t = top + (avail_h - pic_h) / 2.0
    # Card frame
    _rect(
        slide, img_l - 0.04, img_t - 0.04, pic_w + 0.08, pic_h + 0.08 + cap_h,
        fill=WHITE, line=BORDER, line_pt=1.0, rounded=False,
    )
    slide.shapes.add_picture(buf, Inches(img_l), Inches(img_t), width=Inches(pic_w), height=Inches(pic_h))
    if caption:
        _rect(slide, img_l - 0.04, img_t + pic_h + 0.04, pic_w + 0.08, cap_h, fill=BG, line=LINE, line_pt=0.6, rounded=False)
        _text(
            slide, img_l + 0.04, img_t + pic_h + 0.06, pic_w - 0.08, cap_h - 0.04,
            caption, size=9.5, bold=True, color=MUTED, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, space_after=0, line_spacing=1.0,
        )


def _add_table(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    headers: list[str],
    rows: list[list[str]],
    col_ratios: list[float],
    *,
    highlight_col: int | None = None,
    font_size: float = 10.2,
):
    n_rows = 1 + len(rows)
    n_cols = len(headers)
    tbl_shape = slide.shapes.add_table(n_rows, n_cols, Inches(left), Inches(top), Inches(width), Inches(height))
    tbl = tbl_shape.table
    total_r = sum(col_ratios)
    for ci, r in enumerate(col_ratios):
        tbl.columns[ci].width = Inches(width * (r / total_r))

    for ci, h in enumerate(headers):
        cell = tbl.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = BLUE if highlight_col == ci else NAVY
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT if ci > 0 else PP_ALIGN.CENTER
        run = p.add_run()
        run.text = h
        run.font.name = FONT_ZH
        run.font.size = Pt(font_size + 0.3)
        run.font.bold = True
        run.font.color.rgb = WHITE

    for ri, row in enumerate(rows, start=1):
        bg_row = WHITE if ri % 2 == 1 else BG
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.fill.solid()
            cell.fill.fore_color.rgb = BLUE_SOFT if highlight_col == ci else bg_row
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.08)
            cell.margin_top = Inches(0.05)
            cell.margin_bottom = Inches(0.05)
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if ci == 0 else PP_ALIGN.LEFT
            p.line_spacing = 1.18
            run = p.add_run()
            run.text = val
            run.font.name = FONT_ZH
            run.font.size = Pt(font_size)
            run.font.bold = (ci == 0) or (highlight_col == ci)
            run.font.color.rgb = NAVY if (ci == 0 or highlight_col == ci) else TEXT
    return tbl


# Speaker scripts per slide (shared between PPT Speaker Notes and standalone .md)
SLIDE_SCRIPTS: list[dict[str, str]] = [
    {
        "num": "P01",
        "title": "封面：质量 AI 助手 · 运营管理中心交流与需求调研",
        "time": "1 分钟",
        "goal": "亮明来意——不是来推销定型软件，而是展示底座样板、听运营定方向。",
        "script": (
            "各位运营管理中心的领导、同事大家好！感谢大家抽时间一起交流。\n\n"
            "今天我带过来的这份资料，不是来推销一个已经定死的成品软件，而是想借 15 分钟左右的时间做两件事：\n"
            "第一，给大家直观展示一下我们目前搭出来的这套「质量 AI 助手」底座能干什么、已经在白光事业部跑通了哪些真实数据；\n"
            "第二，也是今天更重要的目的——想站在运营管理中心统筹五大事业部的视角，听听大家最想先解决什么痛点、优先切入哪个事业部，以及大概预估多大的使用规模。\n\n"
            "先给大家吃颗定心丸：整套系统部署在公司内网，对现有生产和质检系统严格「只看不改、绝不操控机台、不用买新硬件」，后续想试跑几乎是零风险的。那我们直接往下看。"
        ),
        "transition": "先花两分钟讲清楚，这套系统到底是什么，和咱们现有的看板、外面的通用 AI 有什么区别。",
    },
    {
        "num": "P02",
        "title": "系统定位：5 块通用能力与三方对比",
        "time": "1.5 分钟",
        "goal": "打消“我们已有看板/外面有 AI，为什么还要做它”的疑问。",
        "script": (
            "大家第一眼可能会问两个很实在的问题：我们厂里已经有生产系统和看板了，外面也有各种通用 AI 聊天工具，为什么还要做这套工作台？\n\n"
            "先看上面的 5 块核心能力，它本质上是一位 24 小时值班的数字质量助理：平时可以随时打字查数出报告、一键写 8D 初稿；早班能定时自动巡检推群；发现的问题自动进台账合并去重；把本厂的 SOP 和周报模板放进去就能按本厂规矩干活；还能盯着趋势提前预警。\n\n"
            "看下面的对比表就很清楚了：\n"
            "传统看板和系统，数据都在里面，但它是静态的，每天得靠人去翻表、导出、做对比、写 8D，查完也就结束了；\n"
            "外面的通用 AI 呢，连不上咱们内网生产数据，只能靠人复制表格往外贴，既不安全，它也不懂本厂规范，问完就忘。\n"
            "而我们这套系统最大的区别就是：内网只读直连真实数据，既能主动巡检防刷屏，又能 30 秒拉同款机台做对比、结合本厂 SOP 出 8D 初稿，还能把一线现场核查的结果记下来，越用越准。"
        ),
        "transition": "那具体到日常工作里，这几个功能是怎么串起来的？AI 会不会胡说八道？我们看下一页。",
    },
    {
        "num": "P03",
        "title": "运转机制：日常 4 步闭环与 4 层防编造护栏",
        "time": "1.5 分钟",
        "goal": "讲透端到端闭环逻辑，打消管理层最担心的“AI 瞎编数字”顾虑。",
        "script": (
            "这一页讲两件事：平时怎么用，以及为什么能放心信它的结论。\n\n"
            "上面是日常的 4 步闭环：第一步，每天早 8 点系统自动巡检，车间平稳就静默跳过不刷屏，只有发现明显风险才往企微或钉钉群推卡片；第二步，点进预警榜，高风险的机台或工单直接排在第一行；第三步，点一下「AI 排查」，30 秒自动拉出同款正常机台做对照，结合厂内规范给出排查步骤；第四步，一线去现场复测完，在系统里点一下「现场核查」——如果确认是误报或刚换耗材的正常磨合，系统自动记入长期记忆，48 小时内不再反复骚扰；如果确认是真异常，顺手一键就能生成标准 8D 初稿。\n\n"
            "下面这 4 条是我们专门做的「防编造护栏」：\n"
            "第一，报告里所有实测值和对比表都直接查内网真数据，没采到的数据直接写“暂无”，绝不瞎猜；\n"
            "第二，AI 不是随口回答，而是按模板库固化好的步骤去查，每一步查了什么数都可以展开核验；\n"
            "第三，厂内 SOP 和长期记忆只指导排查方向，严禁替代当前批次的真实实测数据；\n"
            "第四，涉及新建巡检任务等系统变更必须弹出人工确认按钮，所有操作按人全程留痕。"
        ),
        "transition": "光讲概念还不够直观，接下来用 4 页真实运行的系统截图，带大家看看界面到底长什么样、怎么操作。",
    },
    {
        "num": "P04",
        "title": "界面实景 ①：智能分析问答 & 一键生成 8D 初稿",
        "time": "1.5 分钟",
        "goal": "展示最核心的通用首页——打字提问、30 秒对比报告、一键出 8D 初稿。",
        "script": (
            "大家看左侧这张图，这是打开系统的默认首页「智能分析」。\n\n"
            "你可以像问资深质量工程师一样，直接在底部打字提问，或者从预警榜一键跳进来。系统大约 30 秒就能把这份结构化报告生成出来：最上面是关键数字卡片，接着是一句话定性——直接告诉你这是单台机台退化，还是同型号共性波动；再往下，它自动把同一款产品、用同一批线材的正常机台拉出来摆成对比表，让结论有理有据，而且看完还可以继续追问。\n\n"
            "右侧这张图是确认真异常后，一键生成的「标准 8D 异常报告初稿」，直接覆盖 D1 到 D5，把刚才的对比数据、现场复测备注和厂内规范都自动填好了。右上角可以一键导出文档或者打印成 PDF，工程师稍微微调就能走正式流转，原本写半天的初稿，现在一分钟就出来了。"
        ),
        "transition": "平时不可能总靠人主动去问，怎么让系统自己值班盯异常、并且把问题盯到关闭？看下一页。",
    },
    {
        "num": "P05",
        "title": "界面实景 ②：自动巡检推群 + 风险事件台账",
        "time": "1 分钟",
        "goal": "讲清主动值班防刷屏，以及自动合并去重替代手工 Excel 台账。",
        "script": (
            "左边是「自动巡检」界面。管理员可以按早班 8 点、每周一或者按小时建好定时任务，绑定企微、钉钉或飞书群。这里有个很实用的细节叫“免打扰门槛”：全车间平稳的时候系统自动跳过，不会每天发一堆无用消息刷屏；只有查出高风险时，才唤醒深度排查并把告警卡片推到群里。每次跑完的记录都会留档，随时可以回看或手动补跑。\n\n"
            "右边是「风险事件」台账。平时问答和巡检发现的所有风险都会自动汇到这里。如果同一台机台连续几天都偏低，系统不会傻傻建几十条重复记录，而是自动合并成一条，在右侧把“出现次数”往上累加。主管可以在这里把状态从「待确认」跟进到「跟踪中」「已关闭」，点一下「深入分析」还能带着历史证据跳回首页接力追查。"
        ),
        "transition": "那系统怎么才能懂咱们公司自己的规范、按运营习惯写报告、而且越用误报越少呢？靠下一页这 3 个模块。",
    },
    {
        "num": "P06",
        "title": "界面实景 ③：知识库 · 模板库 · 长期记忆",
        "time": "1.5 分钟",
        "goal": "展示“配一次、长期生效”的组织资产沉淀能力，呼应运营周报定制需求。",
        "script": (
            "这 3 个界面相当于系统的「大脑养护区」，平时只需要配一次，后面每次分析都会自动生效。\n\n"
            "第一张是「知识库」：把公司现行的 SOP、检验规范、历史客诉复盘直接上传进去，哪怕是带复杂表格的 PDF 或者扫描件，系统都能自动识字，而且按事业部分开存放。以后排查或写 8D 时，系统会自动按对应事业部的规矩给建议。\n\n"
            "第二张是「模板库」，界面里叫技能库：我们内置了 4 套常用分析套路，比如多机台横向对标、班次交接简报、良率下降五步排查。重点是它可以一键复制改造，或者用大白话一句话新建模板——比如运营可以把现行的早报、周报版式固化进去，以后系统就严格按各位领导习惯的格式出稿。\n\n"
            "第三张是「长期记忆」：分团队共享和个人私有两层。一线核查标过的“正常磨合/误报”会自动回流到这里，48 小时内不再重复告警；个人也可以记一条“汇报结论控制在 1 页纸内”，下次出报告自动照办。"
        ),
        "transition": "前面 3 页讲的都是全公司通用的底座能力，接下来看一页我们已经在白光事业部连上真数据跑通的实战样板。",
    },
    {
        "num": "P07",
        "title": "白光样板实景 ④：风险预警榜（推拉力 + 配粉）与现场核查",
        "time": "1.5 分钟",
        "goal": "扎实呈现白光推拉力 + 新增配粉核查两块真实成果，体现工程落地能力。",
        "script": (
            "这是我们目前以白光事业部为首批样板跑通的真实界面。\n\n"
            "左边是「风险预警榜」，顶部支持切换两个真实场景：第一个是白光推拉力机台风险，目前实时监控 125 台次机台。它不只是等抽检超规才报红字，而是同时盯着「离下限还剩多少余量」「均值是不是在连续往下漂」「波动是不是突然放大」，提前把高风险机台排到最前面。每行右侧就三个按钮：AI 排查、现场核查、生成 8D 初稿。最上面四张卡片还能让管理层随时看到近 7 天或 30 天的核查闭环次数和确认有效率。\n\n"
            "第二个是在同一页切换的「白光配粉核查与参考配比」，这是我们刚跑通的新能力：接入了配粉看板 2.6 万多笔真实历史工单、覆盖 3,100 多款产品，自动核查每笔工单的粉胶总比、AB 胶比和单项荧光粉有没有称偏、有没有中途反复调粉，同时还能给新单参考历史配比和最相似的 3 笔历史配方，点一下就能出点胶前的复核建议。\n\n"
            "右边就是点「现场核查」弹出的窗口，一线花 10 秒钟选个结论、填一句现场说明，整个闭环就打通了。"
        ),
        "transition": "大家肯定也关心多人用起来权限怎么管、不同岗位会不会觉得界面太复杂，我们看下一页。",
    },
    {
        "num": "P08",
        "title": "权限隔离、操作留痕与各岗位日常分工",
        "time": "1 分钟",
        "goal": "消除“权限串看”和“一线学不会”两大顾虑。",
        "script": (
            "在安全与权限方面，系统已经按企业级多用户做好了分权：分为只读查看、一线分析、主管、管理员 4 个角色；管理员可以按人员勾选允许访问的事业部和车间，保证不同事业部的数据和报告互不串看，运营管理中心按授权统筹查看。同时支持首次登录强制改密、离职一键停用下线，以及全量操作审计留痕。\n\n"
            "下面的分工表可以打消“太复杂用不起来”的担心——大家完全不需要学全部界面，每个岗位每天只要记住自己的 1 到 2 个入口就行：一线品质盯预警榜做核查、出 8D；主管在办公群和风险台账盯闭环；运营管理中心每天花 2 分钟看群摘要，随时提问查数、每周看成效看板；管理员配好账号和定时任务，日常几乎零维护。"
        ),
        "transition": "系统本身讲得差不多了，接下来看一页最关键的全景图：面向国星光电五大事业部，目前走到哪一步、未来可以怎么扩。",
    },
    {
        "num": "P09",
        "title": "五大事业部覆盖、延展方向与当前边界",
        "time": "1.5 分钟",
        "goal": "如实呈现现状边界，讲清五大事业部底座复用与运营统筹价值。",
        "script": (
            "国星光电有白光、车载、RGB、组件、光电子五大事业部。这一页我们把当前进展和边界摊开讲清楚：\n\n"
            "目前，我们只以白光事业部作为首批样板接通了推拉力和配粉两块真实数据；车载、RGB、组件、光电子四个事业部目前还没有接入真实数据，我们对这几个事业部内部最痛的工序也不做主观猜测，留待今天和运营一起对齐。\n\n"
            "但核心优势在于底座已经通用，不需要为每个事业部重做系统，未来主要沿 4 个方向按需延展：一是横向复制到运营指定的重点事业部，接上只读数据和规范就能立刻复用全套功能；二是单事业部纵深串联上下游环节；三是面向运营管理中心，汇聚多事业部指标和现行报表样式，自动产出早报、周报和月度经营页；四是按需联动来料、客诉和报废成本，把质量波动直接算成损失金额。\n\n"
            "右下角也列清了当前边界：除了其余四个事业部待接外，白光目前也还没采机台实时工艺参数、没接分光色温（所以配粉不做色温预测），正式的 SOP、8D 表单和运营周报模板也待导入本厂脱敏样本替换。"
        ),
        "transition": "前面 9 页是我们的汇报，接下来进入今天最核心的调研互动环节——想重点听听运营管理中心的真实需求。",
    },
    {
        "num": "P10",
        "title": "现场调研 ①：优先事业部、核心诉求与数据优先级",
        "time": "5 分钟（互动讨论）",
        "goal": "引导运营现场圈定优先事业部、Top 3 诉求、优先补接数据和推送/简报偏好。",
        "script": (
            "这一页请各位运营领导和同事帮我们拍板或指方向，主要想请教 4 个问题：\n\n"
            "第一，在五大事业部里，从经营视角看，大家建议优先从哪 1 到 2 个事业部切入试跑？是顺着已有数据样板的白光最快跑起来，还是有其他事业部痛点更迫切？\n\n"
            "第二，如果下一阶段只能先集中精力做好 3 件事，在左侧这 6 个方向里——比如自动出跨事业部经营质量简报、提前拦住批量报废、加快 8D 闭环、跨机型客户对标、随时打字查数、沉淀规范经验——大家最希望先把哪 3 个做透？\n\n"
            "第三，看右侧的数据清单，除了白光推拉力和配粉之外，大家最迫切想先补接哪些数据？比如各事业部总良率、分光色温等专项实测、来料批次、报废返工损失金额，还是客户投诉台账？\n\n"
            "第四，平时大家更习惯推企微还是钉钉？几点推最贴合早会或周会？报告更喜欢一页摘要、红黑榜，还是可直接贴进周报 PPT 的图文？\n\n"
            "（现场记录要点，可在配套离线 HTML 调研表里同步勾选）"
        ),
        "transition": "需求方向清晰之后，我们还想顺便请大家估算一下大概的使用规模，方便我们提前算清楚服务器和成本。",
    },
    {
        "num": "P11",
        "title": "现场调研 ②：使用规模预估与三档资源参考",
        "time": "3 分钟（互动讨论）",
        "goal": "请运营按大概量级估算人数与频次，对照三档资源快速对齐投入预期。",
        "script": (
            "这一页不需要精确到个位数，只要大家按大概量级帮我们估个范围就行。\n\n"
            "上面是我们用来测算容量的 6 个锚点：分别在「2 周小试点」「半年内推广」「五大事业部全覆盖」三个阶段，大概会覆盖几个事业部、开通多少账号、早会前高峰最多几个人同时查数、每天大概问多少次、配几个定时群推送任务、以及一般需要回查多久的历史数据。\n\n"
            "下面给大家准备了三档常见规模的参考，方便直接对比：\n"
            "如果是「档位 A 小规模试点」，5 到 15 个人试跑 2 周，1 台 4 核 8G 的普通内网虚机就完全够用，不用买任何新硬件，每天几十次调用费用极低；\n"
            "如果是「档位 B 重点推广」，运营加 1 到 2 个主力事业部、30 到 80 人，1 台 8 核 16 到 32G 的标准内网服务器就能稳稳撑住，系统自带多人排队和缓存保护，绝不会拖慢现有生产库；\n"
            "如果是「档位 C 五大事业部全覆盖」，100 到 300 人以上，就需要提前规划多机分担、统一账号登录以及年度大模型算力配额。\n\n"
            "各位可以先说说，咱们半年到一年内更接近哪一档？"
        ),
        "transition": "除了需求和规模，结合企业项目落地的常见卡点，我们还梳理了 6 件建议今天顺手对清的小事。",
    },
    {
        "num": "P12",
        "title": "落地核对项：推进前需同步确认的 6 件事",
        "time": "3 分钟（互动确认）",
        "goal": "补齐安全脱敏、系统对接、2 周验收、资料分工、运维责任和预算归口 6 大防卡壳事项。",
        "script": (
            "最后这 6 个核对项，都是从演示走向真正上线最容易卡壳的地方，今天可以先碰个初步口径：\n\n"
            "第一，安全与脱敏红线：五大事业部间是否严格隔离、客户名和报废金额等哪些字段必须脱敏、大模型路径有什么合规要求？\n"
            "第二，五大事业部系统现状：五个事业部目前是共用同一套生产质检系统，还是各自独立？想看的数据在系统里还是 Excel 里？只读权限找谁审批？\n"
            "第三，试点范围与 2 周验收标准：我们建议先圈 1 个事业部、找 2 到 3 位种子用户并行试跑 2 周，今天可以初步约定 2 周后看哪几个硬指标来判断好不好用。\n"
            "第四，首批资料分工：我们准备好了精简清单，A 类像 KPI 红线表、现行早周月报样本、报废损失汇总请运营直接提供；B 类像试点 SOP、正式 8D 模板、典型客诉复盘，请运营协助拉试点事业部品质和工艺接口人提供，全部可以脱敏。\n"
            "第五，轻维护分工：上线后一线谁随手点核查、规范改版谁更新知识库、账号谁管，提前落人头。\n"
            "第六，预算归口：后续服务器、大模型调用和接口配合由公司统一统筹还是按事业部分摊。"
        ),
        "transition": "如果大家对方向整体认可，最后一页是我们建议的 4 周低风险推进节奏。",
    },
    {
        "num": "P13",
        "title": "建议推进节奏 & 现场演示邀请",
        "time": "1 分钟",
        "goal": "给出清晰的 4 周落地路径，收口今天会上要敲定的 3 件事并邀请看真机演示。",
        "script": (
            "为了让大家试错成本最低、最快看到真实效果，我们建议按「4 周小步快跑」的节奏推进：\n"
            "第 1 周，收齐脱敏样本与规范，对齐运营周报和正式 8D 模板，开通试点账号；\n"
            "第 2 到第 3 周，在选定的 1 个事业部开展 2 周低风险并行试跑，边用边调优误报和报告口径；\n"
            "第 4 周，拿 2 周的真实闭环数据做一次量化复盘，达到大家认可的效果后，再有节奏地向其余事业部复制扩展。\n\n"
            "所以今天会后如果能先敲定 3 件事就非常圆满：第一，初步圈定首批试点事业部或车间；第二，指定运营和试点事业部的对接人；第三，约好 1 周内把脱敏报表样本和规范发过来对齐。\n\n"
            "我的汇报就到这里。如果大家有兴趣，我电脑上现在就开着系统，随时可以切屏做 5 分钟真实数据现场演示。接下来时间交给各位领导，请大家多提宝贵意见！"
        ),
        "transition": "（进入自由问答与现场真机演示环节）",
    },
]


def build_deck() -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # =========================================================================
    # P01: Cover
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    _set_bg(s1, WHITE)
    _rect(s1, 0, 0, 13.333, 0.14, fill=NAVY, rounded=False)
    _rect(s1, 0, 0.14, 4.2, 0.05, fill=BLUE, rounded=False)
    # Right decorative architectural accent panel
    _rect(s1, 9.25, 0.85, 3.55, 5.85, fill=BG, line=LINE, line_pt=1.0, rounded=True, radius=0.05)
    _text(s1, 9.55, 1.15, 2.95, 0.35, "本次交流核心议程", size=13, bold=True, color=NAVY)
    agenda = [
        ("01", "系统能力与现状", "通用工作台底座 · 白光样板实景"),
        ("02", "五大事业部延展", "一套底座覆盖五大事业部方向"),
        ("03", "运营需求调研", "优先事业部 · 核心诉求 · 补接数据"),
        ("04", "规模与落地核对", "三档资源参考 · 6 项落地条件"),
    ]
    for i, (n, h, sub) in enumerate(agenda):
        y = 1.68 + i * 1.15
        _rect(s1, 9.52, y, 3.00, 0.96, fill=WHITE, line=LINE, rounded=True, radius=0.10)
        _circle(s1, 9.84, y + 0.48, 0.34, n, fill=BLUE if i < 2 else NAVY, size=10.5)
        _text(s1, 10.12, y + 0.14, 2.28, 0.30, h, size=12, bold=True, color=NAVY, space_after=0)
        _text(s1, 10.12, y + 0.46, 2.28, 0.40, sub, size=9.8, color=MUTED, space_after=0)

    _pill(s1, 0.78, 1.18, 3.55, 0.34, "国星光电 · 运营管理中心交流调研", fill=BLUE_SOFT, line=BLUE_LINE, color=BLUE, size=10.5)
    _text(s1, 0.78, 1.78, 8.1, 1.30, "质量 AI 助手\n运营管理中心交流与需求调研", size=34, bold=True, color=NAVY, space_after=6, line_spacing=1.18)
    _text(
        s1, 0.78, 3.36, 8.0, 0.95,
        "面向白光、RGB、组件、车载、光电子五大事业部的可复用 AI 质量工作台底座\n—— 首批白光真实数据样板展示、需求方向对齐与使用规模预估",
        size=14.5, color=TEXT, line_spacing=1.42,
    )

    badges = ["内网只读部署", "绝不操控机台", "零硬件改造", "可单事业部试跑 2 周"]
    for i, b in enumerate(badges):
        _pill(
            s1, 0.78 + i * 2.02, 4.78, 1.90, 0.38, b,
            fill=GREEN_SOFT if i < 2 else BLUE_SOFT,
            line=GREEN_LINE if i < 2 else BLUE_LINE,
            color=GREEN if i < 2 else BLUE,
            size=10.2,
        )

    _rect(s1, 0.78, 5.78, 8.0, 0.015, fill=LINE, rounded=False)
    _text(s1, 0.78, 6.00, 8.0, 0.50, "汇报日期：2026 年 12 月　｜　参会部门：运营管理中心 / 品质 / IT", size=11.5, color=MUTED)
    _set_notes(s1, SLIDE_SCRIPTS[0]["script"])

    # =========================================================================
    # P02: Positioning + 5 Core Capabilities + 3-way Comparison
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    _header(s2, 2, "一、系统定位", "可复用的 AI 质量工作台底座与三方对比", "5 块通用能力 · 3 方对比")

    pillars = [
        ("01", "随问随答 · 自动出稿", "打字提问 30 秒拉同款对照\n一键生成标准 8D 初稿"),
        ("02", "定时巡检 · 静默防骚扰", "早班/每周自动体检\n平稳跳过，高风险才推群"),
        ("03", "风险台账 · 闭环追踪", "异常自动归集、同类合并\n告别手工维护 Excel 表"),
        ("04", "熟读厂规 · 越用越准", "传进 SOP 与周报模板即生效\n标误报 48 小时自动降噪"),
        ("05", "趋势预警 · 提前拦截", "抽检未超规前标红隐患\n现场核查闭环跟踪有效率"),
    ]
    pw = (12.23 - 0.14 * 4) / 5
    for i, (n, h, sub) in enumerate(pillars):
        x = 0.55 + i * (pw + 0.14)
        _rect(s2, x, 0.88, pw, 1.66, fill=WHITE, line=LINE, rounded=True, radius=0.08)
        _pill(s2, x + 0.14, 1.02, 0.48, 0.24, n, size=9.5)
        _text(s2, x + 0.14, 1.34, pw - 0.28, 0.34, h, size=11.5, bold=True, color=NAVY, space_after=0)
        _text(s2, x + 0.14, 1.72, pw - 0.28, 0.72, sub, size=9.8, color=MUTED, line_spacing=1.28)

    _text(s2, 0.55, 2.74, 12.23, 0.32, "为什么已有生产系统/看板、外面也有通用 AI，还需要这套工作台？", size=13, bold=True, color=NAVY)
    _add_table(
        s2,
        left=0.55,
        top=3.14,
        width=12.23,
        height=3.78,
        headers=["对比维度", "传统生产系统 / 静态看板", "外部通用 AI 聊天工具", "质量 AI 助手（本系统）"],
        rows=[
            ["数据与安全", "有内网数据，但需人工逐表翻查、导出拼接", "连不上内网，靠人工复制贴表，存在数据外泄风险", "内网只读直连真实生产数据，绝不改写系统、绝不控机台"],
            ["发现问题方式", "事后看超规红字，高度依赖人每天主动盯", "只能被动问答，不会按班次主动巡查", "定时自动巡检 + 趋势提前预警，平稳跳过、高风险才推群"],
            ["排查与写报告", "只提供原始数，对比、排因、写 8D 全靠人工", "不懂本厂 SOP，问完即忘、容易凭空编造数字", "30 秒自动拉同款对照 + 引用本厂规范 + 一键出 8D 初稿"],
            ["经验沉淀闭环", "查完即止，换班易断层、同类误报反复出现", "无现场核查回流机制，无法越用越准", "现场核查结论自动沉淀，标误报 48 小时自动免打扰"],
        ],
        col_ratios=[1.5, 2.7, 2.7, 3.3],
        highlight_col=3,
        font_size=10.4,
    )
    _set_notes(s2, SLIDE_SCRIPTS[1]["script"])

    # =========================================================================
    # P03: 4-Step Loop + 4 Anti-Hallucination Guardrails
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    _header(s3, 3, "一、运转机制", "日常 4 步自动化闭环 + 4 层“防编造”护栏", "查数可核验 · 绝不黑箱", right_green=True)

    # Top flow container
    _rect(s3, 0.55, 0.86, 12.23, 2.98, fill=BLUE_SOFT, line=BLUE_LINE, rounded=True, radius=0.05)
    _text(s3, 0.80, 0.98, 8.0, 0.30, "日常 4 步闭环：从早班自动发现到闭环归档", size=12.5, bold=True, color=NAVY)

    steps = [
        ("1", "早 8 点自动巡检", "自动体检盯波动\n平稳跳过，有风险才推群"),
        ("2", "看风险预警榜", "高风险机台/工单排第一\n一眼看清先盯哪一台"),
        ("3", "30 秒出对比报告", "自动拉同款正常机台对照\n按厂内规范给排查步骤"),
        ("4", "现场核查闭环", "一线复测标真异常/误报\n结论沉淀给下一班共享"),
    ]
    arrows = ["推办公群", "点 AI 排查", "复测后点"]
    node_w = 2.42
    arr_w = 0.68
    start_x = 0.80
    for i, (n, h, sub) in enumerate(steps):
        nx = start_x + i * (node_w + arr_w)
        _rect(s3, nx, 1.38, node_w, 1.46, fill=WHITE, line=BORDER, rounded=True, radius=0.10)
        _circle(s3, nx + node_w / 2, 1.66, 0.34, n, fill=BLUE, size=11)
        _text(s3, nx + 0.10, 1.90, node_w - 0.20, 0.30, h, size=12, bold=True, color=NAVY, align=PP_ALIGN.CENTER, space_after=0)
        _text(s3, nx + 0.10, 2.22, node_w - 0.20, 0.56, sub, size=9.8, color=MUTED, align=PP_ALIGN.CENTER, line_spacing=1.22)
        if i < 3:
            ax = nx + node_w + 0.04
            _text(s3, ax, 1.82, arr_w - 0.08, 0.26, arrows[i], size=8.8, bold=True, color=BLUE, align=PP_ALIGN.CENTER, space_after=0)
            _text(s3, ax, 2.04, arr_w - 0.08, 0.32, "→", size=18, bold=True, color=BLUE, align=PP_ALIGN.CENTER, space_after=0)

    # Dual branches
    _rect(s3, 0.80, 3.04, 5.75, 0.60, fill=GREEN_SOFT, line=GREEN_LINE, rounded=True, radius=0.18)
    _pill(s3, 0.94, 3.18, 1.45, 0.32, "标误报 / 已处理", fill=WHITE, line=GREEN_LINE, color=GREEN, size=9.5)
    _text(s3, 2.50, 3.16, 3.95, 0.36, "自动记入团队记忆 → 48 小时内自动静默不再重复告警", size=10.5, bold=True, color=GREEN, valign=MSO_ANCHOR.MIDDLE, space_after=0)

    _rect(s3, 6.78, 3.04, 5.75, 0.60, fill=RED_SOFT, line=RED_LINE, rounded=True, radius=0.18)
    _pill(s3, 6.92, 3.18, 1.25, 0.32, "确认真异常", fill=WHITE, line=RED_LINE, color=RED, size=9.5)
    _text(s3, 8.28, 3.16, 4.15, 0.36, "自动记入团队记忆 → 一键生成标准 8D 初稿（D1–D5）", size=10.5, bold=True, color=RED, valign=MSO_ANCHOR.MIDDLE, space_after=0)

    # Bottom 4 guardrails
    _text(s3, 0.55, 4.04, 12.23, 0.32, "为什么不用担心 AI 瞎编数字？（4 层防编造与安全护栏）", size=13, bold=True, color=NAVY)
    guards = [
        ("① 实测数据兜底，绝不凭空编数", "报告中的每一个实测值与对比表均直接来自内网只读查询；数据缺失或未采集时直接标明“暂无数据”，绝不猜测填补。"),
        ("② 按固定套路查数，过程透明可核验", "分析时按「模板库」固化步骤（趋势 → 同款对比 → 规范核对）逐步拉数，排查依据可随时展开核验，不做黑箱结论。"),
        ("③ 规范与记忆严守边界", "厂内 SOP、历史案例与长期记忆仅用于聚焦排查方向和统一报告样式，严禁替代当前批次的真实实测数据。"),
        ("④ 关键动作人工把关、全程留痕", "系统只读生产库、绝不控机台；新建定时巡检等变更必须弹出人工确认按钮；所有登录、核查、改配置操作按人全量留痕。"),
    ]
    for i, (h, desc) in enumerate(guards):
        col = i % 2
        row = i // 2
        gx = 0.55 + col * 6.22
        gy = 4.46 + row * 1.26
        _rect(s3, gx, gy, 6.01, 1.12, fill=WHITE, line=LINE, rounded=True, radius=0.08)
        _rect(s3, gx, gy, 0.08, 1.12, fill=NAVY, rounded=False)
        _text(s3, gx + 0.22, gy + 0.12, 5.65, 0.30, h, size=11.8, bold=True, color=NAVY, space_after=0)
        _text(s3, gx + 0.22, gy + 0.44, 5.65, 0.60, desc, size=10.0, color=TEXT, line_spacing=1.28)
    _set_notes(s3, SLIDE_SCRIPTS[2]["script"])

    # =========================================================================
    # P04: Screen 01 - Smart Analysis + 8D Draft
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    _header(s4, 4, "一、界面实景 ①", "智能分析问答 & 一键生成标准 8D 异常报告初稿", "入口：默认首页 · 各事业部通用")

    _add_shot(s4, "02_report.png", 0.55, 0.84, 5.98, 4.46, "图 1：30 秒生成单机对比排查报告（指标卡 + 同款正常机台对照）")
    _add_shot(s4, "09_8d_report.png", 6.80, 0.84, 5.98, 4.46, "图 2：确认真异常后一键生成标准 8D 初稿（覆盖 D1–D5）")

    cards4 = [
        ("自由提问 + 多轮追问", "底部打字提问或从预警榜一键带入，看完结论可继续追问细分型号、时间段或单机差异。"),
        ("30 秒证据化对比报告", "自动输出关键指标卡、核心定性（单机退化 vs 共性波动）、同款正常机台对比表与规范步骤。"),
        ("一键 8D 初稿与导出", "融合实测对比、核查备注与厂内规范生成 D1–D5 初稿，支持一键导出文档、打印 PDF 或沉淀记忆。"),
    ]
    cw3 = (12.23 - 0.18 * 2) / 3
    for i, (h, sub) in enumerate(cards4):
        cx = 0.55 + i * (cw3 + 0.18)
        _rect(s4, cx, 5.44, cw3, 1.18, fill=WHITE, line=LINE, rounded=True, radius=0.08)
        _text(s4, cx + 0.16, 5.56, cw3 - 0.32, 0.28, f"0{i+1}  {h}", size=11.5, bold=True, color=NAVY, space_after=0)
        _text(s4, cx + 0.16, 5.88, cw3 - 0.32, 0.66, sub, size=9.8, color=TEXT, line_spacing=1.25)

    _rect(s4, 0.55, 6.72, 12.23, 0.34, fill=BLUE_SOFT, line=BLUE_LINE, rounded=True, radius=0.25)
    _text(s4, 0.72, 6.76, 11.9, 0.26, "模块联动：查出的风险自动进入「风险事件」；结论可一键沉淀到「长期记忆」；分析时自动调用「知识库」与「模板库」。", size=10, bold=True, color=NAVY, valign=MSO_ANCHOR.MIDDLE, space_after=0)
    _set_notes(s4, SLIDE_SCRIPTS[3]["script"])

    # =========================================================================
    # P05: Screen 02 - Auto Patrol + Risk Ledger
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    _header(s5, 5, "一、界面实景 ②", "自动质量巡检（防刷屏推群） + 风险事件台账", "入口：左侧菜单 · 主动值班闭环")

    _add_shot(s5, "03_schedules.png", 0.55, 0.84, 5.98, 4.46, "图 3：自动巡检排班与免打扰门槛（平稳跳过，高风险才推办公群）")
    _add_shot(s5, "04_risks.png", 6.80, 0.84, 5.98, 4.46, "图 4：风险事件统一台账（同类自动合并计数 + 状态流转闭环）")

    cards5 = [
        ("定时体检 + 绑定办公群", "支持每天早 8 点、每周一或按小时执行，绑定企微/钉钉/飞书工作群，历次执行记录全留档可补跑。"),
        ("免打扰门槛防刷屏", "生产平稳时自动跳过不发消息、省算力；只有检出明显高风险时才唤醒深度排查并推送告警卡片。"),
        ("台账自动去重 + 接力追查", "同一机台连续偏低自动合并为 1 条并累加“出现次数”，按待确认→跟踪中→已关闭闭环，可一键回跳深查。"),
    ]
    for i, (h, sub) in enumerate(cards5):
        cx = 0.55 + i * (cw3 + 0.18)
        _rect(s5, cx, 5.44, cw3, 1.18, fill=WHITE, line=LINE, rounded=True, radius=0.08)
        _text(s5, cx + 0.16, 5.56, cw3 - 0.32, 0.28, f"0{i+1}  {h}", size=11.5, bold=True, color=NAVY, space_after=0)
        _text(s5, cx + 0.16, 5.88, cw3 - 0.32, 0.66, sub, size=9.8, color=TEXT, line_spacing=1.25)

    _rect(s5, 0.55, 6.72, 12.23, 0.34, fill=BLUE_SOFT, line=BLUE_LINE, rounded=True, radius=0.25)
    _text(s5, 0.72, 6.76, 11.9, 0.26, "模块联动：巡检命中自动写入「风险事件」并计入顶部成效看板；台账内任意历史风险可携带证据一键跳回「智能分析」。", size=10, bold=True, color=NAVY, valign=MSO_ANCHOR.MIDDLE, space_after=0)
    _set_notes(s5, SLIDE_SCRIPTS[4]["script"])

    # =========================================================================
    # P06: Screen 03 - Knowledge + Skills + Memories
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    _header(s6, 6, "一、界面实景 ③", "知识库 · 模板库 · 长期记忆：配一次，长期越用越准", "入口：左侧菜单 · 组织经验沉淀")

    tri = [
        ("05_knowledge.png", "知识库（厂内 SOP 与案例）", "直接传 PDF（含表格/扫描件自动识字）、Word；按事业部隔离存放，分析与写 8D 自动按本厂规矩引用。"),
        ("07_skills.png", "模板库（界面称「技能库」）", "内置 4 套标准排查与交接简报套路；支持复制改造或一句话新建，把运营周报版式固化复用。"),
        ("06_memories.png", "长期记忆（团队共享 + 48h 降噪）", "自动承接现场核查回流（标误报 48 小时不再重复提醒），也可记住个人汇报习惯，随时可编辑停用。"),
    ]
    tw = (12.23 - 0.18 * 2) / 3
    for i, (img, h, sub) in enumerate(tri):
        tx = 0.55 + i * (tw + 0.18)
        _add_shot(s6, img, tx, 0.88, tw, 3.82, None)
        _rect(s6, tx, 4.86, tw, 1.72, fill=WHITE, line=LINE, rounded=True, radius=0.08)
        _pill(s6, tx + 0.16, 5.00, 0.52, 0.24, f"0{i+1}", size=9.5)
        _text(s6, tx + 0.76, 4.98, tw - 0.90, 0.30, h, size=11.5, bold=True, color=NAVY, space_after=0)
        _text(s6, tx + 0.16, 5.38, tw - 0.32, 1.10, sub, size=10.2, color=TEXT, line_spacing=1.32)

    _rect(s6, 0.55, 6.72, 12.23, 0.34, fill=GREEN_SOFT, line=GREEN_LINE, rounded=True, radius=0.25)
    _text(s6, 0.72, 6.76, 11.9, 0.26, "核心价值：配置一次后，后续所有「智能分析」「自动巡检」「8D 初稿」均自动生效——规范不丢、版式统一、误报自动降噪。", size=10, bold=True, color=GREEN, valign=MSO_ANCHOR.MIDDLE, space_after=0)
    _set_notes(s6, SLIDE_SCRIPTS[5]["script"])

    # =========================================================================
    # P07: Screen 04 - White-LED Sample (Pull-Force + Powder + Feedback)
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _header(s7, 7, "一、白光样板 ④", "首批真实数据样板：风险预警榜（推拉力 + 配粉）与现场核查", "白光真数据跑通 · 可复制闭环", right_green=True)

    _add_shot(s7, "01_workbench.png", 0.55, 0.84, 5.98, 4.18, "图 5：白光风险预警榜（高风险置顶 + 顶部近 30 天核查闭环成效）")
    _add_shot(s7, "08_feedback_modal.png", 6.80, 0.84, 5.98, 4.18, "图 6：现场核查弹窗（确认真异常 / 标误报 48 小时自动免打扰）")

    # 2 side-by-side detail cards for Pull-force & Powder
    _rect(s7, 0.55, 5.16, 5.98, 1.82, fill=WHITE, line=LINE, rounded=True, radius=0.08)
    _pill(s7, 0.72, 5.28, 1.65, 0.26, "样板 1 · 白光推拉力", fill=GREEN_SOFT, line=GREEN_LINE, color=GREEN, size=9.5)
    _text(s7, 2.48, 5.28, 3.90, 0.28, "监控 125 台次 · 金线拉力 / 金球推力 / 固晶推力", size=10.2, bold=True, color=NAVY, space_after=0)
    _text(
        s7, 0.72, 5.62, 5.64, 1.24,
        "• 不只等超规才报红：同时监测“剩余安全余量”“均值连续下漂”“波动放大倍数”，把快踩线的机台自动置顶。\n"
        "• 历史数据盲测：金线拉力与固晶推力 10 次约认准 8–9 次，金球推力下批估算误差约 7%。\n"
        "• 三键走闭环：AI 排查 → 现场核查 → 生成 8D 初稿；顶部实时统计近 7/30 天确认有效率。",
        size=9.7, color=TEXT, line_spacing=1.28,
    )

    _rect(s7, 6.80, 5.16, 5.98, 1.82, fill=WHITE, line=LINE, rounded=True, radius=0.08)
    _pill(s7, 6.97, 5.28, 1.80, 0.26, "样板 2 · 白光配粉（新增）", fill=BLUE_SOFT, line=BLUE_LINE, color=BLUE, size=9.5)
    _text(s7, 8.88, 5.28, 3.76, 0.28, "同页切换 · 2.6 万+ 笔历史单 / 3,100+ 款产品", size=10.2, bold=True, color=NAVY, space_after=0)
    _text(
        s7, 6.97, 5.62, 5.64, 1.24,
        "• 实时配比防错：自动核查粉胶总比、A/B 胶比与单项荧光粉实称偏差，识别中途反复调粉与跨工单漂移。\n"
        "• 历史参考配比：基于全量真实配粉单，为新单提供参考配比与最相似 3 笔历史配方对照。\n"
        "• 点胶前拦截：点「AI 排查」一键给出点胶前复核建议（因分光色温暂未采，不做色温预测）。",
        size=9.7, color=TEXT, line_spacing=1.28,
    )
    _set_notes(s7, SLIDE_SCRIPTS[6]["script"])

    # =========================================================================
    # P08: Security Governance + Daily Role Division
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    _header(s8, 8, "一、权限与分工", "按事业部分权隔离、全程留痕与各岗位日常分工", "上手极简 · 每人只记 1–2 个入口")

    sec_cards = [
        ("4 级岗位分权", "只读查看 / 一线分析 / 主管 / 管理员，按岗位精确开放页面与操作按钮"),
        ("五大事业部隔离", "按人员勾选允许访问的事业部与车间，各部互不串看，运营统筹查看"),
        ("账号安全控制", "新账号首次登录强制改密、连续输错自动锁定、人员离职一键停用下线"),
        ("操作全量留痕", "登录、现场核查、修改巡检、上传规范等动作按人全量留痕可追溯"),
    ]
    sw4 = (12.23 - 0.16 * 3) / 4
    for i, (h, sub) in enumerate(sec_cards):
        sx = 0.55 + i * (sw4 + 0.16)
        _rect(s8, sx, 0.88, sw4, 1.48, fill=WHITE, line=LINE, rounded=True, radius=0.08)
        _rect(s8, sx, 0.88, sw4, 0.08, fill=NAVY, rounded=False)
        _text(s8, sx + 0.16, 1.08, sw4 - 0.32, 0.30, h, size=12, bold=True, color=NAVY, space_after=0)
        _text(s8, sx + 0.16, 1.44, sw4 - 0.32, 0.82, sub, size=9.8, color=TEXT, line_spacing=1.30)

    _text(s8, 0.55, 2.58, 12.23, 0.32, "各岗位日常怎么用？（无需学全部页面，10 分钟即可上手）", size=13, bold=True, color=NAVY)
    _add_table(
        s8,
        left=0.55,
        top=2.98,
        width=12.23,
        height=3.86,
        headers=["岗位角色", "日常主入口", "每天 / 每周做什么"],
        rows=[
            ["一线品质", "风险预警榜 + 智能分析", "早班看置顶红灯项 → 点「AI 排查」看对比 → 现场复测后点「现场核查」→ 真异常一键生成 8D 初稿"],
            ["车间 / 事业部主管", "办公群 + 风险事件台账", "早班看群里推送的重点风险卡片 → 在风险台账跟进处理状态到关闭 → 复杂异常点「深入分析」追查"],
            ["运营管理中心", "办公群 + 成效看板 + 智能分析", "每天 2 分钟看群摘要，随时打字查数或产出周报/月报素材；每周看成效看板掌握核查有效率与整体趋势"],
            ["系统管理员", "用户与审计 + 知识库/巡检", "开账号分事业部权限、维护定时巡检与数据重训计划，日常几乎零维护"],
        ],
        col_ratios=[1.8, 2.4, 5.8],
        highlight_col=None,
        font_size=10.6,
    )
    _set_notes(s8, SLIDE_SCRIPTS[7]["script"])

    # =========================================================================
    # P09: 5 Divisions Coverage + 4 Extension Directions + Current Boundaries
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    _header(s9, 9, "一、延展与边界", "国星光电五大事业部覆盖方向与当前进展边界", "通用底座 · 按需接入复制")

    divs = [
        ("白光事业部", "首批样板已跑通", True, "已只读接通推拉力（125 台次）与配粉（2.6 万+ 笔）真实数据，跑通闭环。"),
        ("车载事业部", "待调研对齐", False, "底座已预留独立视图与权限隔离，待结合实际痛点与数据条件评估接入。"),
        ("RGB 事业部", "待调研对齐", False, "底座已预留独立视图与权限隔离，待结合实际痛点与数据条件评估接入。"),
        ("组件事业部", "待调研对齐", False, "底座已预留独立视图与权限隔离，待结合实际痛点与数据条件评估接入。"),
        ("光电子事业部", "待调研对齐", False, "底座已预留独立视图与权限隔离，待结合实际痛点与数据条件评估接入。"),
    ]
    dw = (12.23 - 0.14 * 4) / 5
    for i, (name, st, is_done, desc) in enumerate(divs):
        dx = 0.55 + i * (dw + 0.14)
        _rect(s9, dx, 0.86, dw, 1.88, fill=GREEN_SOFT if is_done else WHITE, line=GREEN_LINE if is_done else LINE, rounded=True, radius=0.08)
        _pill(
            s9, dx + 0.14, 1.00, 1.38 if is_done else 1.06, 0.25, st,
            fill=WHITE if is_done else BLUE_SOFT,
            line=GREEN_LINE if is_done else BLUE_LINE,
            color=GREEN if is_done else BLUE,
            size=9.2,
        )
        _text(s9, dx + 0.14, 1.32, dw - 0.28, 0.30, name, size=12.5, bold=True, color=NAVY, space_after=0)
        _text(s9, dx + 0.14, 1.66, dw - 0.28, 0.96, desc, size=9.6, color=TEXT, line_spacing=1.28)

    # 4 universal extension directions
    _rect(s9, 0.55, 2.92, 12.23, 1.56, fill=BLUE_SOFT, line=BLUE_LINE, rounded=True, radius=0.08)
    _text(s9, 0.76, 3.04, 11.8, 0.28, "一套底座确定的 4 个通用延展方向（无需为每个事业部重做系统）", size=12, bold=True, color=NAVY)
    exts = [
        ("① 横向复制到更多事业部", "接入只读质检数据与本部门规范，立即复用问答、巡检、台账、8D、知识库全套能力"),
        ("② 单事业部纵深串联", "在已有数据上补接上下游环节（如良率、专项实测），从单点抽检升级为多环节联动"),
        ("③ 运营管理中心横向统筹", "汇聚多事业部关键指标 + 运营现行报表样式，自动生成早报/周报/月度经营页"),
        ("④ 联动来料、客诉与成本", "补接来料批次、客诉台账与报废损失汇总，把质量波动换算成损失金额对齐考核"),
    ]
    for i, (h, sub) in enumerate(exts):
        col = i % 2
        row = i // 2
        ex = 0.76 + col * 5.95
        ey = 3.38 + row * 0.52
        _text(s9, ex, ey, 5.75, 0.46, f"{h}：{sub}", size=9.8, color=TEXT, line_spacing=1.22)

    # Bottom 2-column honest status summary
    _rect(s9, 0.55, 4.66, 5.98, 2.28, fill=WHITE, line=GREEN_LINE, rounded=True, radius=0.08)
    _pill(s9, 0.74, 4.80, 1.58, 0.26, "已就绪 / 已跑通", fill=GREEN_SOFT, line=GREEN_LINE, color=GREEN, size=9.5)
    _text(
        s9, 0.74, 5.14, 5.60, 1.66,
        "• 白光事业部推拉力（125 台次）与配粉（2.6 万+ 笔）已连只读真数据跑通。\n"
        "• 8 大核心界面（问答、8D、巡检、台账、知识库、模板库、记忆、分权）全部开发完成。\n"
        "• 已具备多人同时在线的内网生产部署方案，自带并发排队与缓存保护。",
        size=10.2, color=TEXT, line_spacing=1.35,
    )

    _rect(s9, 6.80, 4.66, 5.98, 2.28, fill=WHITE, line=AMBER_LINE, rounded=True, radius=0.08)
    _pill(s9, 6.99, 4.80, 1.48, 0.26, "当前边界 / 待补齐", fill=AMBER_SOFT, line=AMBER_LINE, color=AMBER, size=9.5)
    _text(
        s9, 6.99, 5.14, 5.60, 1.66,
        "• 车载、RGB、组件、光电子四个事业部真实业务数据暂未接入，待本次调研定优先级。\n"
        "• 白光未采机台实时工艺参数，也暂未接分光色温（配粉模块不做色温预测）。\n"
        "• 公司级总良率、来料、客诉、报废成本暂未接入；正式 SOP/8D/周报模板待导入脱敏样本。",
        size=10.2, color=TEXT, line_spacing=1.35,
    )
    _set_notes(s9, SLIDE_SCRIPTS[8]["script"])

    # =========================================================================
    # P10: Survey Part 1 - What Does Operations Want?
    # =========================================================================
    s10 = prs.slides.add_slide(blank)
    _header(s10, 10, "二、运营调研 ①", "现场讨论：优先切入哪块？最希望先解决哪 3 件事？", "现场互动 · 请运营定方向")

    # Left column: Q1 (5 BUs) + Q2 (Top 3 pain points)
    _rect(s10, 0.55, 0.86, 6.02, 1.92, fill=WHITE, line=LINE, rounded=True, radius=0.08)
    _text(s10, 0.76, 0.98, 5.60, 0.30, "问题 1｜五大事业部里，建议优先从哪 1–2 个切入试跑？", size=12, bold=True, color=NAVY)
    bu_pills = ["☐ 白光事业部（已有样板）", "☐ 车载事业部", "☐ RGB 事业部", "☐ 组件事业部", "☐ 光电子事业部"]
    positions = [(0.76, 1.38, 2.48), (3.36, 1.38, 1.50), (4.98, 1.38, 1.42), (0.76, 1.82, 1.56), (2.44, 1.82, 1.72)]
    for (bx, by, bw), label in zip(positions, bu_pills):
        _pill(s10, bx, by, bw, 0.34, label, fill=BG, line=BORDER, color=NAVY, size=9.8, bold=True)
    _text(s10, 0.76, 2.28, 5.60, 0.40, "讨论关注：哪块报废损失最大、客户要求最严、人工报表最耗时，或数据基础最齐？", size=9.8, color=MUTED)

    _rect(s10, 0.55, 2.94, 6.02, 4.02, fill=WHITE, line=LINE, rounded=True, radius=0.08)
    _text(s10, 0.76, 3.06, 5.60, 0.30, "问题 2｜如果只先做好 3 件事，运营最希望先落地哪 3 个？", size=12, bold=True, color=NAVY)
    pains = [
        ("A", "自动出经营质量简报", "跨事业部/单事业部早报、周报、月度经营页自动汇总，少做拼表"),
        ("B", "提前拦住批量报废与客诉", "在抽检超规或关键工序流转前提醒，减少事后返工报废"),
        ("C", "加快异常排因与 8D 闭环", "自动拉同款对比、一键出 8D 初稿，紧盯超期未关闭项"),
        ("D", "跨事业部 / 机型 / 客户对标", "一眼看清哪条线、哪款大客户机型、哪批来料损失最集中"),
        ("E", "领导和专员随时打字查数", "想看什么直接提问拿带数据的结论，不用等层层汇总"),
        ("F", "把规范与老师傅经验留下来", "各事业部 SOP、历史复盘与磨合规律沉淀进系统"),
    ]
    for i, (code, h, sub) in enumerate(pains):
        py = 3.44 + i * 0.56
        _circle(s10, 0.94, py + 0.22, 0.28, code, fill=BLUE, size=9.5)
        _text(s10, 1.18, py + 0.02, 5.20, 0.24, h, size=10.8, bold=True, color=NAVY, space_after=0)
        _text(s10, 1.18, py + 0.24, 5.20, 0.26, sub, size=9.3, color=MUTED, space_after=0)

    # Right column: Q3 (Data priorities) + Q4 (Push & Report format)
    _rect(s10, 6.76, 0.86, 6.02, 4.00, fill=WHITE, line=LINE, rounded=True, radius=0.08)
    _text(s10, 6.97, 0.98, 5.60, 0.30, "问题 3｜下一阶段最迫切补接哪些数据？（请排 P0 / P1 / P2）", size=12, bold=True, color=NAVY)
    ds_list = [
        ("1. 各事业部工序 / 成品良率与一次合格率", "拉通总良率走势，掉良率自动往下查原因"),
        ("2. 专项检验 / 分光色温等过程实测数据", "串起上下游工序结果，辅助定位整批偏移"),
        ("3. 其他重点事业部核心工序质检数据", "将通用底座快速复制到指定优先事业部"),
        ("4. 来料检验与物料批次记录", "异常时辅助判断是否某批来料或供应商共性"),
        ("5. 质量损失 / 报废返工成本汇总", "把技术异常折算成金额损失，对齐运营考核"),
        ("6. 客户投诉 / 退货台账", "对照厂内波动与客户端流出，验证拦截价值"),
        ("7. 设备保养 / 换耗材记录", "自动识别保养或换件磨合期，进一步降误报"),
    ]
    for i, (h, sub) in enumerate(ds_list):
        dy = 1.36 + i * 0.48
        _text(s10, 6.97, dy, 5.60, 0.24, h, size=10.4, bold=True, color=NAVY, space_after=0)
        _text(s10, 7.15, dy + 0.21, 5.40, 0.24, sub, size=9.2, color=MUTED, space_after=0)

    _rect(s10, 6.76, 5.02, 6.02, 1.94, fill=BLUE_SOFT, line=BLUE_LINE, rounded=True, radius=0.08)
    _text(s10, 6.97, 5.14, 5.60, 0.30, "问题 4｜使用习惯、推送节奏与简报风格", size=12, bold=True, color=NAVY)
    _text(
        s10, 6.97, 5.48, 5.60, 1.38,
        "• 推送渠道与时点：企业微信 / 钉钉 / 飞书？早 8:00 还是周一 9:00？\n"
        "• 升级红线：普通异常推一线，达到什么红线才抄送运营管理中心负责人？\n"
        "• 报告样式：偏好一页摘要、红黑榜、正式 8D，还是可直接贴 PPT 的图文？\n"
        "• 人工把关底线：哪些正式报告必须人工复核后才能对外或跨部门流转？",
        size=10.0, color=TEXT, line_spacing=1.32,
    )
    _set_notes(s10, SLIDE_SCRIPTS[9]["script"])

    # =========================================================================
    # P11: Survey Part 2 - Usage Scale & 3-Tier Resource Reference
    # =========================================================================
    s11 = prs.slides.add_slide(blank)
    _header(s11, 11, "三、规模预估", "使用规模预估与三档内网资源参考", "按大概量级估算即可")

    _text(s11, 0.55, 0.84, 12.23, 0.30, "请运营协助按「2 周试点 / 半年推广 / 五大事业部全覆盖」估算以下 6 个核心量级：", size=12, bold=True, color=NAVY)
    anchors = [
        ("覆盖范围", "几个事业部 / 几个重点车间？"),
        ("账号规模", "运营、品质、车间共开多少账号？"),
        ("高峰并发", "每天约几人用？早会前最多几人同时问？"),
        ("使用频次", "日均主动提问几次？每周出几份 8D？"),
        ("巡检与文档", "几个定时推群任务？导入多少份规范？"),
        ("历史跨度", "通常回查多久数据（1 月 / 半年 / 1 年）？"),
    ]
    aw = (12.23 - 0.16 * 2) / 3
    for i, (h, sub) in enumerate(anchors):
        col = i % 3
        row = i // 3
        ax = 0.55 + col * (aw + 0.16)
        ay = 1.22 + row * 0.86
        _rect(s11, ax, ay, aw, 0.74, fill=WHITE, line=LINE, rounded=True, radius=0.08)
        _rect(s11, ax, ay, 0.08, 0.74, fill=BLUE, rounded=False)
        _text(s11, ax + 0.20, ay + 0.10, aw - 0.30, 0.26, h, size=11.2, bold=True, color=NAVY, space_after=0)
        _text(s11, ax + 0.20, ay + 0.38, aw - 0.30, 0.28, sub, size=9.6, color=MUTED, space_after=0)

    _text(s11, 0.55, 3.08, 12.23, 0.30, "三档规模与内网资源参考（自带多人排队与缓存保护，绝不拖慢现有生产系统）", size=12.5, bold=True, color=NAVY)
    tiers = [
        (
            "档位 A · 小规模试点",
            "1 个事业部 / 车间试跑 2 周",
            GREEN, GREEN_SOFT, GREEN_LINE,
            "• 账号与并发：5–15 人，同时 1–2 人\n• 日均频次：提问 10–30 次，巡检 2–4 次\n• 服务器：1 台普通内网虚机（4 核 8G）\n• 投入感觉：无需新购硬件，每天几十次调用，费用极低，几乎零试错成本。",
        ),
        (
            "档位 B · 重点推广",
            "运营管理中心 + 1–2 个主力事业部",
            BLUE, BLUE_SOFT, BLUE_LINE,
            "• 账号与并发：30–80 人，早高峰同时 5–8 人\n• 日均频次：提问 80–200 次，巡检 10–20 次\n• 服务器：1 台标准内网服务器（8 核 16–32G）\n• 投入感觉：启用已备好的多用户模式，建议开生产只读视图，属轻量办公消耗级。",
        ),
        (
            "档位 C · 全公司推广",
            "运营管理中心 + 五大事业部全覆盖",
            NAVY, BG, BORDER,
            "• 账号与并发：100–300+ 人，高峰同时 15–30 人\n• 日均频次：提问 300+ 次，文档千份级\n• 服务器：多机分担压力 + 按五大事业部隔离\n• 投入感觉：建议提前规划企业统一账号登录与年度大模型算力配额。",
        ),
    ]
    for i, (t_title, t_sub, col_c, bg_c, ln_c, body) in enumerate(tiers):
        tx = 0.55 + i * (cw3 + 0.18)
        _rect(s11, tx, 3.48, cw3, 3.46, fill=WHITE, line=ln_c, line_pt=1.3, rounded=True, radius=0.08)
        _rect(s11, tx, 3.48, cw3, 0.86, fill=bg_c, line=ln_c, line_pt=0.8, rounded=False)
        _text(s11, tx + 0.18, 3.58, cw3 - 0.36, 0.32, t_title, size=13, bold=True, color=col_c, space_after=0)
        _text(s11, tx + 0.18, 3.92, cw3 - 0.36, 0.30, t_sub, size=10.2, bold=True, color=NAVY, space_after=0)
        _text(s11, tx + 0.18, 4.50, cw3 - 0.36, 2.28, body, size=10.2, color=TEXT, line_spacing=1.38)
    _set_notes(s11, SLIDE_SCRIPTS[10]["script"])

    # =========================================================================
    # P12: 6 Landing Checklist Items
    # =========================================================================
    s12 = prs.slides.add_slide(blank)
    _header(s12, 12, "四、落地核对", "除需求与规模外，建议同步确认的 6 项落地条件", "提前排雷 · 避免返工")

    checks = [
        ("核对 01", "安全、脱敏与事业部隔离红线", "确认五大事业部间是否严格隔离、运营可统筹看哪些维度；客户名、料号、报废金额哪些需隐藏；大模型纯内网跑还是允许加密汇总通道。", "信息安全一票否决项，提前拍板避免返工"),
        ("核对 02", "五大事业部系统现状与单号对齐", "五大事业部是共用同一套生产质检系统，还是各自独立？想看的数据在系统里还是 Excel？只读权限找谁批、工单/批次号能否对齐？", "直接决定跨事业部复制速度与接口工作量"),
        ("核对 03", "2 周试点范围与量化验收标准", "圈定 1 个痛点集中且数据现成的优先事业部 + 2–3 位种子用户并行试跑 2 周，提前约定合格线（有效率、写报告省时、群跟进率）。", "先小范围验证实际效果，再决定是否扩面"),
        ("核对 04", "首批资料 A / B 分工清单", "A 类（运营提供）：KPI 红线表、现行早/周/月报样本、报废损失汇总、重点机型清单。\nB 类（拉试点事业部提供）：现行 SOP、正式 8D 模板与样例、典型客诉复盘。", "全部可脱敏提供，1 周内即可对齐本厂口径"),
        ("核对 05", "上线后轻维护责任分工", "明确谁每日随手点「真异常/误报」（试点一线品质）、谁在 SOP/周报改版时同步传新版（文控/运营）、谁管入离职权限（IT/项目组）。", "明确日常维护角色，确保闭环持续运转"),
        ("核对 06", "预算归口与费用统筹方式", "明确后续内网服务器资源、大模型调用费用、潜在系统接口配合工作量由公司统一统筹还是按事业部分摊。", "提前对齐资源归口，保障试点后顺利推广"),
    ]
    for i, (badge, h, body, why) in enumerate(checks):
        col = i % 3
        row = i // 3
        kx = 0.55 + col * (cw3 + 0.18)
        ky = 0.90 + row * 3.06
        _rect(s12, kx, ky, cw3, 2.86, fill=WHITE, line=LINE, rounded=True, radius=0.08)
        _pill(s12, kx + 0.16, ky + 0.16, 0.88, 0.26, badge, fill=AMBER_SOFT, line=AMBER_LINE, color=AMBER, size=9.2)
        _text(s12, kx + 0.16, ky + 0.50, cw3 - 0.32, 0.34, h, size=12, bold=True, color=NAVY, space_after=0)
        _text(s12, kx + 0.16, ky + 0.90, cw3 - 0.32, 1.38, body, size=9.8, color=TEXT, line_spacing=1.30)
        _rect(s12, kx + 0.14, ky + 2.34, cw3 - 0.28, 0.38, fill=BG, line=LINE, rounded=True, radius=0.18)
        _text(s12, kx + 0.22, ky + 2.37, cw3 - 0.44, 0.32, why, size=9.0, bold=True, color=MUTED, valign=MSO_ANCHOR.MIDDLE, space_after=0)
    _set_notes(s12, SLIDE_SCRIPTS[11]["script"])

    # =========================================================================
    # P13: 4-Week Roadmap & Next Steps
    # =========================================================================
    s13 = prs.slides.add_slide(blank)
    _header(s13, 13, "推进与收口", "建议 4 周低风险推进节奏 & 今日拟定事项", "随时支持 5 分钟现场真机演示", right_green=True)

    # 3-phase timeline
    phases = [
        ("第 1 周", "收资料 · 对齐模板", BLUE, BLUE_SOFT, BLUE_LINE,
         "• 收齐脱敏早/周/月报样本与试点 SOP\n• 对齐正式 8D 字段与预警红线口径\n• 开通试点事业部种子用户账号与群推送"),
        ("第 2–3 周", "单事业部 2 周并行试跑", GREEN, GREEN_SOFT, GREEN_LINE,
         "• 每天早班自动巡检推群，零停产风险\n• 种子用户实战使用问答、核查与 8D 初稿\n• 收集误报与口径反馈，快速微调降噪"),
        ("第 4 周", "量化复盘 · 决定扩面复制", NAVY, BG, BORDER,
         "• 用 2 周真实核查有效率与省时数据复盘\n• 达标后敲定下一批接入的数据源\n• 向国星光电其余事业部有节奏复制推广"),
    ]
    for i, (wk, title, col_c, bg_c, ln_c, body) in enumerate(phases):
        px = 0.55 + i * (cw3 + 0.18)
        _rect(s13, px, 0.96, cw3, 3.06, fill=WHITE, line=ln_c, line_pt=1.3, rounded=True, radius=0.08)
        _rect(s13, px, 0.96, cw3, 0.84, fill=bg_c, line=ln_c, line_pt=0.8, rounded=False)
        _pill(s13, px + 0.18, 1.12, 1.00, 0.28, wk, fill=col_c, line=col_c, color=WHITE, size=9.8)
        _text(s13, px + 1.28, 1.10, cw3 - 1.44, 0.34, title, size=13, bold=True, color=NAVY, space_after=0)
        _text(s13, px + 0.18, 1.98, cw3 - 0.36, 1.88, body, size=10.6, color=TEXT, line_spacing=1.45)

    # Bottom action banner
    _rect(s13, 0.55, 4.30, 12.23, 2.52, fill=NAVY, rounded=True, radius=0.06)
    _text(s13, 0.88, 4.54, 11.5, 0.40, "今天交流会拟优先敲定的 3 件事", size=16.5, bold=True, color=WHITE)

    actions = [
        ("01", "初定首批试点范围", "明确先从哪 1 个事业部 / 车间启动 2 周试跑"),
        ("02", "确认双向接口人", "确定运营管理中心、试点事业部品质与 IT 对接人"),
        ("03", "约定资料对齐时间", "计划 1 周内提供脱敏报表样本、KPI 红线与 SOP"),
    ]
    aw3 = (11.55 - 0.22 * 2) / 3
    for i, (n, h, sub) in enumerate(actions):
        ax = 0.88 + i * (aw3 + 0.22)
        _rect(s13, ax, 5.10, aw3, 1.38, fill=NAVY_2, line=RGBColor(0x33, 0x55, 0x7A), rounded=True, radius=0.10)
        _circle(s13, ax + 0.34, 5.44, 0.32, n, fill=BLUE, size=10)
        _text(s13, ax + 0.60, 5.29, aw3 - 0.74, 0.30, h, size=12.5, bold=True, color=WHITE, space_after=0)
        _text(s13, ax + 0.20, 5.74, aw3 - 0.40, 0.62, sub, size=10.2, color=RGBColor(0xCB, 0xD5, 0xE1), line_spacing=1.28)

    _set_notes(s13, SLIDE_SCRIPTS[12]["script"])

    prs.save(str(OUT_PPTX))
    return OUT_PPTX


def build_script_md() -> Path:
    lines: list[str] = [
        "# 质量 AI 助手 · 运营管理中心交流调研配套演讲稿",
        "",
        "> **配套 PPT**：`运营管理中心交流调研汇报.pptx`（共 13 页，每页口播词已同步写入 PPT 演讲者备注栏，放映时开「演讲者视图」即可直接看提词）。  ",
        "> **建议总时长**：**30 分钟**（前 **15 分钟**系统讲解与样板展示 + 后 **15 分钟**运营需求与规模互动讨论 + 可选 **5 分钟**真机演示）。  ",
        "> **整体基调**：不堆技术术语、不夸大现状、不替未接入的事业部做假设，以“展示通用底座 + 诚恳听取运营定方向”为主线。",
        "",
        "---",
        "",
        "## 一、整场节奏分配速查表",
        "",
        "| 环节 | 页码 | 核心目标 | 建议时长 |",
        "| :--- | :---: | :--- | :---: |",
        "| **开场破冰** | P01 | 亮明交流目的与内网只读零风险底线 | 1 分钟 |",
        "| **系统讲透** | P02–P03 | 讲清与看板/通用 AI 的本质区别、4 步闭环与 4 层防编造护栏 | 3 分钟 |",
        "| **界面实景** | P04–P08 | 带看 8 大功能界面、白光推拉力+配粉双样板、权限与岗位分工 | 6.5 分钟 |",
        "| **延展与边界** | P09 | 说明五大事业部覆盖方向与当前边界，自然切入调研 | 1.5 分钟 |",
        "| **调研互动** | P10–P12 | 围绕优先事业部、Top 3 诉求、规模预估与 6 项落地条件展开讨论 | 11 分钟 |",
        "| **收口与演示** | P13 | 对齐 4 周低风险试跑节奏，敲定会后 3 件事，邀请 5 分钟真机演示 | 2–5 分钟 |",
        "",
        "---",
        "",
        "## 二、逐页口播演讲稿（P01 – P13）",
        "",
    ]

    for item in SLIDE_SCRIPTS:
        lines.extend([
            f"### {item['num']}｜{item['title']}",
            f"- **建议时长**：{item['time']}　｜　**本页目标**：{item['goal']}",
            "",
            item["script"],
            "",
            f"> **切页过渡**：{item['transition']}",
            "",
            "---",
            "",
        ])

    lines.extend([
        "## 三、现场高频追问 Q&A 备忘（运营 / IT 领导最常问的 6 个问题）",
        "",
        "### Q1：AI 会不会胡说八道、给出错误的排查建议？",
        "- **应对口径**：“我们专门设了 4 层防编造护栏：所有实测值和对比表都直接查内网真数据，查不到的直接写‘暂无’绝不猜测；排查按固定步骤走，每一步查了什么数都可以展开核验；SOP 和记忆只做参考、绝不替代当期实测；而且关键结论（比如发给客户的 8D）定位为‘初稿’，由工程师复核把关后再流转。”",
        "",
        "### Q2：连上生产系统会不会把产线拖慢，或者造成数据泄露？",
        "- **应对口径**：“两点绝对保证：第一，全栈部署在公司内网，对现有生产库严格**只读不写、绝不操控机台**，同时自带多人并发排队和短时缓存保护，不会压垮生产系统；第二，权限按事业部和岗位严格隔离，客户名、报废金额等敏感字段可按公司要求脱敏；如果采用加密汇总大模型通道，也只发脱敏聚合指标，绝不发原始条码明细和账号密码。”",
        "",
        "### Q3：国星五大事业部的业务和系统不完全一样，真能一套框架覆盖吗？",
        "- **应对口径**：“能。因为不同事业部差异在于具体工序数据和 SOP，而‘查数对比、定时巡检、风险台账、8D 初稿、知识库、周报模板、权限隔离’这 8 块底座能力是完全通用的。接新事业部不需要重写系统，主要是对接它的只读数据视图、导入对应规范和模板，这也是为什么今天要先核对五大事业部的系统现状。”",
        "",
        "### Q4：先试跑 2 周要投多少钱？需要新买服务器吗？",
        "- **应对口径**：“2 周小范围试点（5–15 人）只需要 1 台普通 4 核 8G 的内网虚机就能流畅运行，**不需要新买任何硬件**，每天几十次调用成本极低。先用几乎零成本的 2 周试跑拿出真实效果数据，大家认可了再讨论正式推广的资源投入。”",
        "",
        "### Q5：一线品质同事平时已经很忙了，还要他们点「现场核查」会不会增加负担？",
        "- **应对口径**：“恰恰相反，这是帮他们减负的。点一次现场核查只要 10 秒钟（选个结论填一句话），换来两个直接省事的结果：标成误报后 48 小时不再反复骚扰，免得每天重复查同一台正常机台；标成真异常后一键生成 8D 初稿，原来写半天的报告 1 分钟就能出底稿。”",
        "",
        "### Q6：2 周试跑结束，怎么证明它真的有用而不是花架子？",
        "- **应对口径**：“系统预警页顶部自带近 7 天和 30 天的成效看板，所有数据都是实打实记下来的。我们建议试跑前就一起约定 3 个量化指标：第一，高风险预警的现场确认有效率达到多少；第二，单次异常排查和写 8D / 做周报实际省了多少时间；第三，早班群推送大家愿不愿意点开跟进。用真实数据说话，达标再扩面。”",
        "",
        "---",
        "",
        "*配套文档：`运营管理中心调研资料.html`（离线图文版，支持现场勾选并一键复制会议纪要）*",
    ])

    OUT_SCRIPT.write_text("\n".join(lines), encoding="utf-8")
    return OUT_SCRIPT


if __name__ == "__main__":
    p1 = build_deck()
    p2 = build_script_md()
    print(f"Generated PPTX:   {p1} ({p1.stat().st_size:,} bytes)")
    print(f"Generated Script: {p2} ({p2.stat().st_size:,} bytes)")
