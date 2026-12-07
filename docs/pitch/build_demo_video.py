"""方案 B（完整闭环版）：生成 68 秒 1080p 30fps 演示视频《Quality AI Copilot · 完整功能与串联演示》
- 【头】0–6s：清晰交代这是什么工具、接在哪、解决哪 3 件事
- 【身·上】6–44s：08:00 -> 08:20 真实异常主线（企微告警 -> 预测预警 -> AI 排查 -> 现场核查 -> 一键 8D）
- 【身·下】44–62s：其余 6 大配套功能逐屏讲透（自动巡检 / 风险事件 / 知识库+技能库 / 长期记忆+权限审计）
- 【尾】62–68s：4 角色日常上手分工 + 接入边界收口
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "screenshots"
OUT_MP4 = HERE / "quality-ai-copilot-demo.mp4"

W, H = 1920, 1080
FPS = 30

FONT_BOLD = "/System/Library/Fonts/STHeiti Medium.ttc"
FONT_REG = "/System/Library/Fonts/Hiragino Sans GB.ttc"

BG_TOP = (11, 19, 32)
PANEL = (17, 28, 46)
BLUE = (59, 130, 246)
GREEN = (16, 185, 129)
RED = (239, 68, 68)
AMBER = (245, 158, 11)
WHITE = (248, 250, 252)
MUTED = (148, 163, 184)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def load_img(name: str) -> Image.Image:
    return Image.open(SHOTS / name).convert("RGB")


def crop_zoom(
    img: Image.Image,
    box0: tuple[float, float, float, float],
    box1: tuple[float, float, float, float],
    t: float,
    target_w: int,
    target_h: int,
) -> Image.Image:
    e = ease(t)
    x0 = lerp(box0[0], box1[0], e)
    y0 = lerp(box0[1], box1[1], e)
    x1 = lerp(box0[2], box1[2], e)
    y1 = lerp(box0[3], box1[3], e)
    iw, ih = img.size
    cx0, cy0, cx1, cy1 = int(iw * x0), int(ih * y0), int(iw * x1), int(ih * y1)
    cw, ch = max(1, cx1 - cx0), max(1, cy1 - cy0)
    target_ar = target_w / target_h
    cur_ar = cw / ch
    mid_x, mid_y = (cx0 + cx1) / 2.0, (cy0 + cy1) / 2.0
    if cur_ar > target_ar:
        new_h = cw / target_ar
        cy0 = int(max(0, mid_y - new_h / 2.0))
        cy1 = int(min(ih, cy0 + new_h))
        if cy1 - cy0 < new_h:
            cy0 = max(0, int(cy1 - new_h))
    else:
        new_w = ch * target_ar
        cx0 = int(max(0, mid_x - new_w / 2.0))
        cx1 = int(min(iw, cx0 + new_w))
        if cx1 - cx0 < new_w:
            cx0 = max(0, int(cx1 - new_w))
    cropped = img.crop((cx0, cy0, cx1, cy1))
    return cropped.resize((target_w, target_h), Image.Resampling.BILINEAR)


def draw_chrome(canvas: Image.Image, step_idx: int, subtitle: str, progress: float) -> None:
    draw = ImageDraw.Draw(canvas, "RGBA")
    steps = [
        ("01", "产品定位"),
        ("02", "08:00 告警"),
        ("03", "08:02 预警榜"),
        ("04", "08:03 查原因"),
        ("05", "08:18 核查"),
        ("06", "08:20 出 8D"),
        ("07", "6 大配套"),
        ("08", "岗位上手"),
    ]
    draw.rectangle([0, 0, W, 82], fill=(15, 23, 42, 244))
    draw.line([(0, 82), (W, 82)], fill=(51, 65, 85, 180), width=1)
    draw.text((40, 26), "Quality AI Copilot", font=font(23, True), fill=WHITE)

    pill_w, pill_h, gap = 166, 40, 10
    start_x = 340
    for idx, (tag, nm) in enumerate(steps):
        px = start_x + idx * (pill_w + gap)
        py = 21
        if idx == step_idx:
            draw.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=20, fill=(37, 99, 235, 255))
            nc = WHITE
        elif idx < step_idx:
            draw.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=20, fill=(16, 185, 129, 50), outline=(16, 185, 129, 145), width=1)
            nc = (209, 250, 229)
        else:
            draw.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=20, fill=(30, 41, 59, 200), outline=(51, 65, 85, 175), width=1)
            nc = MUTED
        draw.text((px + 14, py + 10), f"{tag} {nm}", font=font(16, idx == step_idx), fill=nc)

    draw.rectangle([0, 80, int(W * progress), 83], fill=(59, 130, 246, 255))

    if subtitle:
        bar_y0, bar_y1 = 988, 1058
        draw.rounded_rectangle([120, bar_y0, W - 120, bar_y1], radius=18, fill=(15, 23, 42, 238), outline=(59, 130, 246, 145), width=2)
        f_sub = font(27, True)
        bbox = draw.textbbox((0, 0), subtitle, font=f_sub)
        tw = bbox[2] - bbox[0]
        draw.text(((W - tw) // 2, bar_y0 + 18), subtitle, font=f_sub, fill=WHITE)


def draw_cursor(canvas: Image.Image, x: float, y: float, click_t: float = -1.0) -> None:
    draw = ImageDraw.Draw(canvas, "RGBA")
    if 0.0 <= click_t <= 1.0:
        r = int(14 + 52 * ease(click_t))
        alpha = int(220 * (1.0 - click_t))
        draw.ellipse([x - r, y - r, x + r, y + r], outline=(59, 130, 246, alpha), width=5)
        r2 = int(6 + 24 * ease(click_t))
        draw.ellipse([x - r2, y - r2, x + r2, y + r2], fill=(59, 130, 246, int(alpha * 0.45)))
    pts = [
        (x, y),
        (x, y + 34),
        (x + 9, y + 26),
        (x + 16, y + 39),
        (x + 22, y + 36),
        (x + 15, y + 23),
        (x + 26, y + 22),
    ]
    draw.polygon(pts, fill=(15, 23, 42, 255), outline=(255, 255, 255, 255))


def build_intro_stage() -> Image.Image:
    """【头】Clear product introduction card (1640 x 850)."""
    sw, sh = 1640, 850
    img = Image.new("RGB", (sw, sh), (15, 23, 42))
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rounded_rectangle([0, 0, sw, sh], radius=20, fill=(17, 28, 46), outline=(51, 65, 85), width=2)
    draw.ellipse([-140, -180, 620, 480], fill=(37, 99, 235, 36))
    draw.ellipse([1120, 380, 1820, 1020], fill=(16, 185, 129, 28))

    # Top badge
    draw.rounded_rectangle([90, 82, 650, 130], radius=24, fill=(16, 185, 129, 45), outline=(16, 185, 129, 165), width=1)
    draw.text((116, 94), "产线质量 AI 助手 · 内网只读部署 · 0 硬件 · 不停产", font=font(20, True), fill=(110, 231, 183))

    draw.text((90, 168), "Quality AI Copilot 是干什么的？", font=font(54, True), fill=WHITE)
    draw.text((90, 252), "接在公司现有质检数据（MOM）上的网页 AI 助手——只看不改，专注做好 3 件事：", font=font(26), fill=(203, 213, 225))

    cards = [
        ("01 · 事前拦隐患", "提前 1–3 天标出变差机台", "哪怕报表仍显示合格，也把下漂\n和波动放大的机台排到第一。", BLUE),
        ("02 · 事中提效率", "30 秒查原因 · 5 分钟出 8D", "自动对比同款产品机台排清原因，\n确认真异常一键生成 D1–D5 初稿。", GREEN),
        ("03 · 事后留经验", "自动推群 · 经验留系统", "定时巡检推企微/钉钉群；沉淀厂内\nSOP、分析模板与 48h 误报降噪。", AMBER),
    ]
    cw, ch, gap = 468, 330, 28
    for i, (tag, head, body, col) in enumerate(cards):
        x = 90 + i * (cw + gap)
        y = 350
        draw.rounded_rectangle([x, y, x + cw, y + ch], radius=18, fill=(15, 23, 42, 220), outline=(71, 85, 105), width=2)
        draw.rectangle([x, y + 18, x + 8, y + ch - 18], fill=col)
        draw.text((x + 32, y + 34), tag, font=font(20, True), fill=col)
        draw.text((x + 32, y + 82), head, font=font(28, True), fill=WHITE)
        for li, line in enumerate(body.split("\n")):
            draw.text((x + 32, y + 156 + li * 42), line, font=font(22), fill=(203, 213, 225))

    draw.text((90, 745), "接下来 60 秒：先看一条真实异常如何 20 分钟走完闭环，再逐屏看清其余 6 大配套功能。", font=font(22, True), fill=(147, 197, 253))
    return img


def build_wecom_card_img() -> Image.Image:
    sw, sh = 1640, 850
    img = Image.new("RGB", (sw, sh), (15, 23, 42))
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rounded_rectangle([0, 0, sw, sh], radius=20, fill=(17, 28, 46), outline=(51, 65, 85), width=2)

    px0, py0, px1, py1 = 110, 85, 760, 765
    draw.rounded_rectangle([px0, py0, px1, py1], radius=24, fill=(237, 237, 237), outline=(51, 65, 85), width=4)
    draw.rounded_rectangle([px0, py0, px1, py0 + 68], radius=20, fill=(47, 124, 246))
    draw.rectangle([px0, py0 + 44, px1, py0 + 68], fill=(47, 124, 246))
    draw.text((px0 + 28, py0 + 20), "早班质量预警值班群（18）", font=font(24, True), fill=(255, 255, 255))
    draw.text((px1 - 92, py0 + 22), "08:00", font=font(22), fill=(219, 234, 254))
    draw.text((px0 + 215, py0 + 92), "今天 08:00 · 自动质量巡检", font=font(18), fill=(107, 114, 128))
    draw.rounded_rectangle([px0 + 28, py0 + 138, px0 + 82, py0 + 192], radius=12, fill=(37, 99, 235))
    draw.text((px0 + 41, py0 + 150), "AI", font=font(24, True), fill=(255, 255, 255))

    cx0, cy0, cx1, cy1 = px0 + 98, py0 + 138, px1 - 28, py0 + 575
    draw.rounded_rectangle([cx0, cy0, cx1, cy1], radius=14, fill=(255, 255, 255))
    draw.rectangle([cx0, cy0 + 8, cx0 + 8, cy1 - 8], fill=RED)
    draw.text((cx0 + 26, cy0 + 24), "早班自动巡检 · 发现高风险机台", font=font(24, True), fill=(17, 24, 39))
    lines = [
        ("机台号：", "G02022474（金球推力）", RED),
        ("风险评分：", "77.8 分 · 安全余量仅剩 4.8%", RED),
        ("异常信号：", "均值持续下漂 · 波动放大 2.3 倍", (180, 83, 9)),
        ("排查建议：", "点击下方按钮对比同款产品机台", (55, 65, 81)),
    ]
    for i, (k, v, vc) in enumerate(lines):
        ly = cy0 + 86 + i * 56
        draw.text((cx0 + 26, ly), k, font=font(21), fill=(100, 116, 139))
        draw.text((cx0 + 138, ly), v, font=font(21, True), fill=vc)

    bx0, by0, bx1, by1 = cx0 + 26, cy1 - 84, cx1 - 26, cy1 - 22
    draw.rounded_rectangle([bx0, by0, bx1, by1], radius=12, fill=(37, 99, 235))
    draw.text((bx0 + 96, by0 + 16), "打开「预测预警榜」查看  →", font=font(22, True), fill=(255, 255, 255))

    rx = 850
    draw.rounded_rectangle([rx, 165, rx + 260, 210], radius=22, fill=(16, 185, 129, 45), outline=(16, 185, 129, 160), width=1)
    draw.text((rx + 22, 175), "起点 · 定时自动巡检", font=font(20, True), fill=(110, 231, 183))
    draw.text((rx, 245), "产线平稳不刷屏，", font=font(44, True), fill=WHITE)
    draw.text((rx, 310), "有苗头才往群里喊人", font=font(44, True), fill=(96, 165, 250))
    draw.text((rx, 405), "每天 08:00 自动扫描全车间 125 台次。", font=font(24), fill=(203, 213, 225))
    draw.text((rx, 452), "G02022474 报表全合格，但波动已放大 2.3 倍，", font=font(24), fill=(203, 213, 225))
    draw.text((rx, 499), "系统提前发红灯卡片到企微 / 钉钉群。", font=font(24), fill=(203, 213, 225))
    return img


def build_feature_spotlight(
    img_src: Image.Image,
    crop_box: tuple[float, float, float, float],
    tag: str,
    title: str,
    accent: tuple[int, int, int],
    points: list[tuple[str, str]],
) -> Image.Image:
    """Clean Left-Real-Screenshot + Right-3-Clear-Points stage (1640 x 850) for each supporting module."""
    sw, sh = 1640, 850
    stage = Image.new("RGB", (sw, sh), (17, 28, 46))
    draw = ImageDraw.Draw(stage, "RGBA")
    draw.rounded_rectangle([0, 0, sw, sh], radius=20, fill=(17, 28, 46), outline=(51, 65, 85), width=2)

    # Left screenshot card (1000 x 730)
    lx, ly, lw, lh = 44, 60, 1000, 730
    shot = crop_zoom(img_src, crop_box, crop_box, 0.0, lw, lh)
    draw.rounded_rectangle([lx - 3, ly - 3, lx + lw + 3, ly + lh + 3], radius=14, fill=(71, 85, 105))
    stage.paste(shot, (lx, ly))

    # Right explanation column
    rx = 1084
    rw = sw - rx - 44
    draw.rounded_rectangle([rx, 64, rx + 250, 106], radius=20, fill=(*accent, 50), outline=(*accent, 180), width=1)
    draw.text((rx + 20, 74), tag, font=font(19, True), fill=WHITE)
    draw.text((rx, 132), title, font=font(34, True), fill=WHITE)

    py = 212
    for head, desc in points:
        ph = 166
        draw.rounded_rectangle([rx, py, rx + rw, py + ph], radius=14, fill=(15, 23, 42, 220), outline=(51, 65, 85), width=1)
        draw.rectangle([rx, py + 16, rx + 7, py + ph - 16], fill=accent)
        draw.text((rx + 24, py + 22), head, font=font(23, True), fill=(110, 231, 183))
        for li, line in enumerate(desc.split("\n")):
            draw.text((rx + 24, py + 66 + li * 34), line, font=font(19), fill=(226, 232, 240))
        py += ph + 20

    return stage


def build_dual_feature_stage(
    img1: Image.Image,
    box1: tuple[float, float, float, float],
    t1: str,
    b1: str,
    img2: Image.Image,
    box2: tuple[float, float, float, float],
    t2: str,
    b2: str,
) -> Image.Image:
    """Two crisp side-by-side real UI modules with clear captions (for Knowledge + Skills)."""
    sw, sh = 1640, 850
    stage = Image.new("RGB", (sw, sh), (17, 28, 46))
    draw = ImageDraw.Draw(stage, "RGBA")
    draw.rounded_rectangle([0, 0, sw, sh], radius=20, fill=(17, 28, 46), outline=(51, 65, 85), width=2)

    cw = 760
    for idx, (im, box, title, desc, col) in enumerate([(img1, box1, t1, b1, BLUE), (img2, box2, t2, b2, (99, 102, 241))]):
        x = 44 + idx * (cw + 32)
        draw.rounded_rectangle([x, 42, x + cw, 808], radius=16, fill=(15, 23, 42), outline=(51, 65, 85), width=2)
        draw.rounded_rectangle([x, 42, x + cw, 98], radius=14, fill=col)
        draw.rectangle([x, 80, x + cw, 98], fill=col)
        draw.text((x + 24, 56), title, font=font(24, True), fill=WHITE)
        tile = crop_zoom(im, box, box, 0.0, cw - 24, 490)
        stage.paste(tile, (x + 12, 112))
        for li, line in enumerate(desc.split("\n")):
            draw.text((x + 24, 622 + li * 42), line, font=font(21), fill=(226, 232, 240))
    return stage


def build_outro_stage() -> Image.Image:
    """【尾】4-Role Daily Quick Guide + Clean Deployment Closing Card (1640 x 850)."""
    sw, sh = 1640, 850
    stage = Image.new("RGB", (sw, sh), (15, 23, 42))
    draw = ImageDraw.Draw(stage, "RGBA")
    draw.rounded_rectangle([0, 0, sw, sh], radius=20, fill=(17, 28, 46), outline=(59, 130, 246, 160), width=2)

    draw.text((84, 64), "不同岗位每天怎么用？每人只记 1–2 个入口", font=font(40, True), fill=WHITE)

    roles = [
        ("一线质量", BLUE, "入口：ML 预测预警", "看高风险 → 点「AI 排查」看对比 → 复测后点「现场核查」→ 真异常一键生成 8D 初稿"),
        ("车间主管", GREEN, "入口：工作群 + 风险事件", "早班看群提醒 → 进「风险事件」改跟进状态 → 需深查点「深入分析」回到聊天追查"),
        ("运营管理", AMBER, "入口：工作群 + 成效看板", "每天 2 分钟看群摘要；每周看预测页顶部「成效看板」掌握真异常拦截率与巡检数"),
        ("管理员 / IT", (71, 85, 105), "入口：用户审计 + 重训", "4 级角色分权 + 车间隔离 + 全量审计日志；传厂内 SOP 到知识库，设每周自动重训"),
    ]
    for i, (rn, col, ent, act) in enumerate(roles):
        y = 162 + i * 126
        draw.rounded_rectangle([84, y, sw - 84, y + 106], radius=14, fill=(15, 23, 42, 230), outline=(51, 65, 85), width=1)
        draw.rounded_rectangle([84, y, 272, y + 106], radius=14, fill=col)
        draw.text((112, y + 36), rn, font=font(26, True), fill=WHITE)
        draw.text((302, y + 18), ent, font=font(22, True), fill=(147, 197, 253))
        draw.text((302, y + 56), act, font=font(21), fill=(226, 232, 240))

    draw.rounded_rectangle([84, 692, sw - 84, 790], radius=16, fill=(16, 185, 129, 38), outline=(16, 185, 129, 180), width=2)
    draw.text((120, 724), "全系统 8 大模块已全部就绪 · 内网只读 · 0 硬件 · 随时 5 分钟现场演示", font=font(28, True), fill=(110, 231, 183))
    return stage


def build_video() -> Path:
    im_wb = load_img("01_workbench.png")
    im_rep = load_img("02_report.png")
    im_sch = load_img("03_schedules.png")
    im_rsk = load_img("04_risks.png")
    im_kb = load_img("05_knowledge.png")
    im_mem = load_img("06_memories.png")
    im_skl = load_img("07_skills.png")
    im_mod = load_img("08_feedback_modal.png")
    im_8d = load_img("09_8d_report.png")

    intro_stage = build_intro_stage()
    wecom_stage = build_wecom_card_img()
    sch_stage = build_feature_spotlight(
        im_sch, (0.17, 0.06, 0.99, 0.60), "配套功能 1 / 4", "自动巡检", GREEN,
        [
            ("1. 定时扫全车间", "可设每天 08:00、每周或按小时自动\n巡检，支持企微 / 钉钉 / 飞书推送。"),
            ("2. ML 雷达防刷屏", "全车间平稳自动跳过不发废话；\n只有检出高风险才运行深查并推群。"),
            ("3. 记录全留档", "每次巡检耗时、发现风险数可回看，\n随时可点手动立即补跑或暂停。"),
        ],
    )
    rsk_stage = build_feature_spotlight(
        im_rsk, (0.17, 0.06, 0.99, 0.65), "配套功能 2 / 4", "风险事件台账", AMBER,
        [
            ("1. 自动归集不漏项", "日常分析与定时巡检查出的风险\n自动汇总入账，告别手工填 Excel。"),
            ("2. 相同问题合并计数", "同机台连续多天异常自动合并为\n1 条并累加出现次数，拒绝刷屏。"),
            ("3. 状态流转接力查", "待确认 → 跟踪中 → 已关闭；点详情\n一键带历史证据回到智能分析深查。"),
        ],
    )
    kb_skl_stage = build_dual_feature_stage(
        im_kb, (0.172, 0.07, 0.99, 0.98),
        "配套功能 3 / 4 · 知识库（厂内 SOP）",
        "• 上传 PDF（含表格与扫描件 OCR）、Word\n• 按车间场景隔离，不串台\n• 传完自动生效，排查与 8D 自动引用",
        im_skl, (0.172, 0.07, 0.99, 0.92),
        "配套功能 3 / 4 · 技能库（标准模板）",
        "• 内置 4 套常用分析与交接班简报模板\n• 支持复制改造或一句话新建模板\n• 敏感变更动作强制人工点批准执行",
    )
    mem_adm_stage = build_feature_spotlight(
        im_mem, (0.17, 0.06, 0.99, 0.78), "配套功能 4 / 4", "长期记忆 & 权限审计", BLUE,
        [
            ("1. 核查结论团队共享", "现场标完真异常/误报自动写入记\n忆，换班交接不丢老师傅经验。"),
            ("2. 误报 48 小时降噪", "标为误报/已处置的机台两天内不再\n重复报警；每条随时可编辑删除。"),
            ("3. 4 级分权与全审计", "只读/分析员/主管/管理员分权 + 车\n间隔离；登录与操作全记审计日志。"),
        ],
    )
    outro_stage = build_outro_stage()

    SX, SY, SW, SH = 140, 108, 1640, 850

    # Timeline (Total = 68.0s):
    # 0.0  - 6.0  : Intro (Head)
    # 6.0  - 13.0 : 08:00 WeCom Alert
    # 13.0 - 21.0 : 08:02 Workbench zoom + click AI 排查
    # 21.0 - 29.0 : 08:03 Smart Analysis 30s comparison
    # 29.0 - 36.5 : 08:18 Feedback modal + click submit
    # 36.5 - 44.0 : 08:20 1-Click 8D D1-D5 report
    # 44.0 - 48.5 : Backstage 1: 自动巡检
    # 48.5 - 53.0 : Backstage 2: 风险事件台账
    # 53.0 - 57.5 : Backstage 3: 知识库 + 技能库
    # 57.5 - 62.0 : Backstage 4: 长期记忆 + 权限审计
    # 62.0 - 68.0 : Outro (Tail: 4 Roles & Closing)
    TOTAL_SEC = 68.0
    TOTAL_FRAMES = int(TOTAL_SEC * FPS)
    CUTS = [6.0, 13.0, 21.0, 29.0, 36.5, 44.0, 48.5, 53.0, 57.5, 62.0]
    XFADE = 0.40

    def make_frame(
        stage_img: Image.Image,
        step_idx: int,
        subtitle: str,
        gp: float,
        cursor: tuple[float, float, float] | None = None,
        hbox: tuple[int, int, int, int, tuple[int, int, int]] | None = None,
    ) -> Image.Image:
        canvas = Image.new("RGB", (W, H), BG_TOP)
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw.rounded_rectangle([SX - 3, SY - 3, SX + SW + 3, SY + SH + 3], radius=14, fill=(51, 65, 85))
        canvas.paste(stage_img, (SX, SY))
        if hbox is not None:
            hx0, hy0, hx1, hy1, hcol = hbox
            draw.rounded_rectangle([SX + hx0, SY + hy0, SX + hx1, SY + hy1], radius=10, outline=(*hcol, 235), width=5)
        if cursor is not None:
            draw_cursor(canvas, cursor[0], cursor[1], cursor[2])
        draw_chrome(canvas, step_idx, subtitle, gp)
        return canvas

    def render_at(sec: float) -> Image.Image:
        gp = min(1.0, sec / TOTAL_SEC)
        if sec < 6.0:
            return make_frame(intro_stage, 0, "定位：接在现有质检数据上的 AI 助手——提前预警 · 30 秒排查 · 自动推群", gp)
        if sec < 13.0:
            lt = (sec - 6.0) / 7.0
            cx = lerp(SX + 1100, SX + 460, ease(min(1.0, max(0.0, (lt - 0.35) / 0.35))))
            cy = lerp(SY + 700, SY + 605, ease(min(1.0, max(0.0, (lt - 0.35) / 0.35))))
            click_t = (lt - 0.74) / 0.14 if 0.74 <= lt <= 0.88 else -1.0
            return make_frame(wecom_stage, 1, "08:00 自动巡检发现 G02022474 波动放大 2.3 倍，主动发企微告警卡", gp, cursor=(cx, cy, click_t))
        if sec < 21.0:
            lt = (sec - 13.0) / 8.0
            st = crop_zoom(im_wb, (0.16, 0.12, 0.995, 0.88), (0.175, 0.22, 0.995, 0.74), min(1.0, lt / 0.55), SW, SH)
            hbox = (18, 430, SW - 18, 610, RED) if lt > 0.45 else None
            cx = lerp(SX + 620, SX + 1500, ease(min(1.0, max(0.0, (lt - 0.52) / 0.24))))
            cy = lerp(SY + 520, SY + 485, ease(min(1.0, max(0.0, (lt - 0.52) / 0.24))))
            click_t = (lt - 0.80) / 0.14 if 0.80 <= lt <= 0.94 else -1.0
            cur = (cx, cy, click_t) if lt > 0.48 else None
            return make_frame(st, 2, "08:02 红灯机台排第一，顶部自带效果看板，点击右侧「AI 排查」", gp, cursor=cur, hbox=hbox)
        if sec < 29.0:
            lt = (sec - 21.0) / 8.0
            st = crop_zoom(im_rep, (0.18, 0.16, 0.99, 0.76), (0.19, 0.28, 0.985, 0.84), min(1.0, lt / 0.75), SW, SH)
            hbox = (38, 420, SW - 38, 795, BLUE) if lt > 0.55 else None
            return make_frame(st, 3, "08:03 30 秒对比同款 3 台机：另 2 台平稳，排除原材料锁定单机问题", gp, hbox=hbox)
        if sec < 36.5:
            lt = (sec - 29.0) / 7.5
            st = crop_zoom(im_mod, (0.16, 0.14, 0.99, 0.88), (0.24, 0.22, 0.88, 0.80), min(1.0, lt / 0.50), SW, SH)
            cx = lerp(SX + 580, SX + 945, ease(min(1.0, max(0.0, (lt - 0.52) / 0.25))))
            cy = lerp(SY + 350, SY + 645, ease(min(1.0, max(0.0, (lt - 0.52) / 0.25))))
            click_t = (lt - 0.80) / 0.14 if 0.80 <= lt <= 0.94 else -1.0
            cur = (cx, cy, click_t) if lt > 0.48 else None
            return make_frame(st, 4, "08:18 现场复测后点「现场核查」：误报 48h 降噪，真异常同步记忆", gp, cursor=cur)
        if sec < 44.0:
            lt = (sec - 36.5) / 7.5
            st = crop_zoom(im_8d, (0.18, 0.16, 0.99, 0.78), (0.19, 0.24, 0.985, 0.85), min(1.0, lt / 0.70), SW, SH)
            hbox = (34, 150, SW - 34, 780, GREEN) if lt > 0.55 else None
            return make_frame(st, 5, "08:20 点「生成 8D 初稿」：结合厂内 SOP 自动输出 D1–D5 报告初稿", gp, hbox=hbox)
        if sec < 48.5:
            return make_frame(sch_stage, 6, "配套功能 ① 自动巡检：定时扫全车间，开启雷达触发不刷屏", gp)
        if sec < 53.0:
            return make_frame(rsk_stage, 6, "配套功能 ② 风险事件：异常自动合并计数，状态流转防漏跟", gp)
        if sec < 57.5:
            return make_frame(kb_skl_stage, 6, "配套功能 ③ 知识库 + 技能库：传厂内 SOP 自动引用 + 4 套标准模板", gp)
        if sec < 62.0:
            return make_frame(mem_adm_stage, 6, "配套功能 ④ 长期记忆 + 权限审计：核查共享 48h 降噪 + 4 级分权留痕", gp)
        return make_frame(outro_stage, 7, "收尾：4 个岗位各记 1–2 个入口，内网只读部署，随时支持现场演示", gp)

    cmd = [
        "/opt/homebrew/bin/ffmpeg",
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}",
        "-r", str(FPS),
        "-i", "-",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "21",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(OUT_MP4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    for f_idx in range(TOTAL_FRAMES):
        sec = f_idx / FPS
        frame = render_at(sec)
        for cut in CUTS:
            if cut - XFADE / 2.0 < sec < cut + XFADE / 2.0:
                alpha = ease((sec - (cut - XFADE / 2.0)) / XFADE)
                frame = Image.blend(render_at(cut - 0.02), render_at(cut + 0.02), alpha)
                break
        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg failed ({ret}): {err[-500:]}")
    print(f"Generated: {OUT_MP4} ({OUT_MP4.stat().st_size:,} bytes, {TOTAL_SEC:.1f}s @ {FPS}fps)")
    return OUT_MP4


if __name__ == "__main__":
    build_video()
