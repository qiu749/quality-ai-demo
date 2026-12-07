"""方案 B：生成 51 秒 1080p 30fps 流畅演示视频《Quality AI Copilot · 50 秒看懂系统串联闭环》
- 纯真实系统高清截图 + 平滑局部放大/推镜 + 仿真光标移动点击波纹 + 顶部时间线 + 底部大字幕条
- 通过 FFmpeg 输出 H.264 (yuv420p +faststart) MP4，直接支持 macOS QuickTime、微信/企微群、PPT 嵌入播放
"""

from __future__ import annotations

import math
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


def crop_zoom(img: Image.Image, box0: tuple[float, float, float, float], box1: tuple[float, float, float, float], t: float, target_w: int, target_h: int) -> Image.Image:
    """Smoothly interpolate normalized crop box and resize to exact target dimensions preserving aspect via cover-crop."""
    e = ease(t)
    x0 = lerp(box0[0], box1[0], e)
    y0 = lerp(box0[1], box1[1], e)
    x1 = lerp(box0[2], box1[2], e)
    y1 = lerp(box0[3], box1[3], e)
    iw, ih = img.size
    cx0, cy0, cx1, cy1 = int(iw * x0), int(ih * y0), int(iw * x1), int(ih * y1)
    # Match target aspect ratio cleanly around the crop center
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
    """Draw top 6-step timeline header and bottom high-contrast subtitle pill."""
    draw = ImageDraw.Draw(canvas, "RGBA")
    steps = [
        ("08:00", "企微告警"),
        ("08:02", "预测预警"),
        ("08:03", "智能分析"),
        ("08:18", "现场核查"),
        ("08:20", "一键 8D"),
        ("背后", "4 模块协同"),
    ]
    # Top bar strip
    draw.rectangle([0, 0, W, 84], fill=(15, 23, 42, 240))
    draw.line([(0, 84), (W, 84)], fill=(51, 65, 85, 180), width=1)
    # Brand left
    draw.text((48, 26), "Quality AI Copilot", font=font(24, True), fill=WHITE)

    # Timeline pills
    pill_w, pill_h, gap = 198, 44, 14
    start_x = 420
    for idx, (tm, nm) in enumerate(steps):
        px = start_x + idx * (pill_w + gap)
        py = 20
        if idx == step_idx:
            draw.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=22, fill=(37, 99, 235, 255))
            tc, nc = (191, 219, 254), WHITE
        elif idx < step_idx:
            draw.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=22, fill=(16, 185, 129, 55), outline=(16, 185, 129, 150), width=1)
            tc, nc = (110, 231, 183), (226, 232, 240)
        else:
            draw.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=22, fill=(30, 41, 59, 200), outline=(51, 65, 85, 180), width=1)
            tc, nc = MUTED, (148, 163, 184)
        draw.text((px + 18, py + 11), f"{tm}  {nm}", font=font(18, idx == step_idx), fill=nc)

    # Thin overall progress line
    draw.rectangle([0, 82, int(W * progress), 85], fill=(59, 130, 246, 255))

    # Bottom subtitle bar
    if subtitle:
        bar_y0, bar_y1 = 986, 1058
        draw.rounded_rectangle([140, bar_y0, W - 140, bar_y1], radius=18, fill=(15, 23, 42, 235), outline=(59, 130, 246, 140), width=2)
        f_sub = font(28, True)
        bbox = draw.textbbox((0, 0), subtitle, font=f_sub)
        tw = bbox[2] - bbox[0]
        draw.text(((W - tw) // 2, bar_y0 + 18), subtitle, font=f_sub, fill=WHITE)


def draw_cursor(canvas: Image.Image, x: float, y: float, click_t: float = -1.0) -> None:
    """Draw a sleek macOS-style pointer cursor + animated ripple ring on click."""
    draw = ImageDraw.Draw(canvas, "RGBA")
    if 0.0 <= click_t <= 1.0:
        r = int(14 + 54 * ease(click_t))
        alpha = int(220 * (1.0 - click_t))
        draw.ellipse([x - r, y - r, x + r, y + r], outline=(59, 130, 246, alpha), width=5)
        r2 = int(6 + 26 * ease(click_t))
        draw.ellipse([x - r2, y - r2, x + r2, y + r2], fill=(59, 130, 246, int(alpha * 0.45)))

    # Crisp arrow cursor polygon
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


def build_wecom_card_img() -> Image.Image:
    """Pre-render the crisp 08:00 Enterprise WeChat alert scene stage (1640 x 850)."""
    sw, sh = 1640, 850
    img = Image.new("RGB", (sw, sh), (15, 23, 42))
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle accent panel background
    draw.rounded_rectangle([0, 0, sw, sh], radius=20, fill=(17, 28, 46), outline=(51, 65, 85), width=2)

    # Left: Realistic WeCom phone/desktop window
    px0, py0, px1, py1 = 110, 85, 760, 765
    draw.rounded_rectangle([px0, py0, px1, py1], radius=24, fill=(237, 237, 237), outline=(51, 65, 85), width=4)
    draw.rounded_rectangle([px0, py0, px1, py0 + 68], radius=20, fill=(47, 124, 246))
    draw.rectangle([px0, py0 + 44, px1, py0 + 68], fill=(47, 124, 246))
    draw.text((px0 + 28, py0 + 20), "早班质量预警值班群（18）", font=font(24, True), fill=(255, 255, 255))
    draw.text((px1 - 92, py0 + 22), "08:00", font=font(22), fill=(219, 234, 254))

    draw.text((px0 + 215, py0 + 92), "今天 08:00 · 自动质量巡检", font=font(18), fill=(107, 114, 128))
    # Bot avatar
    draw.rounded_rectangle([px0 + 28, py0 + 138, px0 + 82, py0 + 192], radius=12, fill=(37, 99, 235))
    draw.text((px0 + 41, py0 + 150), "AI", font=font(24, True), fill=(255, 255, 255))

    # Alert card inside chat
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

    # Blue CTA button inside WeCom card (click target!)
    bx0, by0, bx1, by1 = cx0 + 26, cy1 - 84, cx1 - 26, cy1 - 22
    draw.rounded_rectangle([bx0, by0, bx1, by1], radius=12, fill=(37, 99, 235))
    draw.text((bx0 + 96, by0 + 16), "打开「预测预警榜」查看  →", font=font(22, True), fill=(255, 255, 255))

    # Right side callout text
    rx = 850
    draw.rounded_rectangle([rx, 165, rx + 260, 210], radius=22, fill=(16, 185, 129, 45), outline=(16, 185, 129, 160), width=1)
    draw.text((rx + 22, 175), "起点 · 定时自动巡检", font=font(20, True), fill=(110, 231, 183))
    draw.text((rx, 245), "产线平稳不刷屏，", font=font(44, True), fill=WHITE)
    draw.text((rx, 310), "有苗头才往群里喊人", font=font(44, True), fill=(96, 165, 250))
    draw.text((rx, 405), "每天 08:00 自动扫描全车间 125 台次。", font=font(24), fill=(203, 213, 225))
    draw.text((rx, 452), "G02022474 报表全合格，但波动已放大 2.3 倍，", font=font(24), fill=(203, 213, 225))
    draw.text((rx, 499), "系统提前发红灯卡片到企微 / 钉钉群。", font=font(24), fill=(203, 213, 225))

    draw.rounded_rectangle([rx, 585, rx + 320, 650], radius=14, fill=(30, 41, 59), outline=(51, 65, 85), width=1)
    draw.text((rx + 24, 603), "平稳日：安静跳过不打扰", font=font(21, True), fill=(110, 231, 183))
    draw.rounded_rectangle([rx + 345, 585, rx + 680, 650], radius=14, fill=(30, 41, 59), outline=(51, 65, 85), width=1)
    draw.text((rx + 369, 603), "风险日：直推值班工作群", font=font(21, True), fill=(96, 165, 250))

    return img


def build_backstage_mosaic(kb: Image.Image, skl: Image.Image, mem: Image.Image, rsk: Image.Image) -> Image.Image:
    """Pre-render crisp 2x2 mosaic of the 4 supporting backstage modules (1640 x 850)."""
    sw, sh = 1640, 850
    img = Image.new("RGB", (sw, sh), (15, 23, 42))
    draw = ImageDraw.Draw(img, "RGBA")
    items = [
        (kb, (0.175, 0.08, 0.99, 0.92), "知识库 · 厂内 SOP 自动引用", BLUE),
        (skl, (0.175, 0.08, 0.99, 0.90), "技能库 · 4 套标准分析模板", (99, 102, 241)),
        (mem, (0.175, 0.08, 0.99, 0.78), "长期记忆 · 核查回流 + 48h 降噪", GREEN),
        (rsk, (0.175, 0.08, 0.99, 0.68), "风险事件 · 自动去重闭环跟踪", (245, 158, 11)),
    ]
    cw, ch = 790, 405
    gap_x, gap_y = 60, 40
    for idx, (src, box, label, col) in enumerate(items):
        r, c = divmod(idx, 2)
        x = c * (cw + gap_x)
        y = r * (ch + gap_y)
        tile = crop_zoom(src, box, box, 0.0, cw, ch - 52)
        draw.rounded_rectangle([x, y, x + cw, y + ch], radius=16, fill=(255, 255, 255), outline=(71, 85, 105), width=2)
        draw.rounded_rectangle([x, y, x + cw, y + 52], radius=14, fill=col)
        draw.rectangle([x, y + 36, x + cw, y + 52], fill=col)
        draw.text((x + 22, y + 12), label, font=font(22, True), fill=(255, 255, 255))
        img.paste(tile, (x, y + 52))
    return img


def render_title_card(title: str, sub: str, badge: str) -> Image.Image:
    img = Image.new("RGB", (W, H), BG_TOP)
    draw = ImageDraw.Draw(img, "RGBA")
    draw.ellipse([-200, -250, 820, 620], fill=(37, 99, 235, 36))
    draw.ellipse([1180, 420, 2120, 1280], fill=(16, 185, 129, 28))
    # Badge
    f_b = font(24, True)
    bb = draw.textbbox((0, 0), badge, font=f_b)
    bw = bb[2] - bb[0] + 56
    draw.rounded_rectangle([(W - bw) // 2, 340, (W + bw) // 2, 396], radius=28, fill=(37, 99, 235, 55), outline=(59, 130, 246, 200), width=2)
    draw.text(((W - (bb[2] - bb[0])) // 2, 353), badge, font=f_b, fill=(147, 197, 253))
    # Main title
    f_t = font(66, True)
    tb = draw.textbbox((0, 0), title, font=f_t)
    draw.text(((W - (tb[2] - tb[0])) // 2, 438), title, font=f_t, fill=WHITE)
    # Subtitle
    f_s = font(30)
    sb = draw.textbbox((0, 0), sub, font=f_s)
    draw.text(((W - (sb[2] - sb[0])) // 2, 545), sub, font=f_s, fill=(203, 213, 225))
    return img


def build_video() -> Path:
    im_wb = load_img("01_workbench.png")
    im_rep = load_img("02_report.png")
    im_mod = load_img("08_feedback_modal.png")
    im_8d = load_img("09_8d_report.png")
    im_kb = load_img("05_knowledge.png")
    im_skl = load_img("07_skills.png")
    im_mem = load_img("06_memories.png")
    im_rsk = load_img("04_risks.png")

    wecom_stage = build_wecom_card_img()
    mosaic_stage = build_backstage_mosaic(im_kb, im_skl, im_mem, im_rsk)
    intro_card = render_title_card("Quality AI Copilot", "50 秒看懂：跟着一条真实异常走完闭环", "真实系统界面实录演示")
    outro_card = render_title_card("8 大模块全流程闭环就绪", "随时支持 5 分钟真实数据现场演示", "只读接入 · 内网部署 · 零停产风险")

    # Stage rect inside 1920x1080
    SX, SY, SW, SH = 140, 110, 1640, 850

    # Define timeline segments: (duration_sec, generator_fn)
    # Total duration = 3.2 + 7.5 + 8.5 + 8.5 + 8.0 + 8.0 + 5.5 + 3.2 = 52.4s
    TOTAL_SEC = 52.4
    TOTAL_FRAMES = int(TOTAL_SEC * FPS)

    def make_stage_frame(stage_img: Image.Image, step_idx: int, subtitle: str, global_p: float, cursor: tuple[float, float, float] | None = None, highlight_box: tuple[int, int, int, int, tuple[int, int, int]] | None = None) -> Image.Image:
        canvas = Image.new("RGB", (W, H), BG_TOP)
        draw = ImageDraw.Draw(canvas, "RGBA")
        # Outer border around stage
        draw.rounded_rectangle([SX - 3, SY - 3, SX + SW + 3, SY + SH + 3], radius=14, fill=(51, 65, 85))
        canvas.paste(stage_img, (SX, SY))
        if highlight_box is not None:
            hx0, hy0, hx1, hy1, hcol = highlight_box
            draw.rounded_rectangle([SX + hx0, SY + hy0, SX + hx1, SY + hy1], radius=10, outline=(*hcol, 235), width=5)
        if cursor is not None:
            draw_cursor(canvas, cursor[0], cursor[1], cursor[2])
        draw_chrome(canvas, step_idx, subtitle, global_p)
        return canvas

    def render_at(sec: float) -> Image.Image:
        gp = min(1.0, sec / TOTAL_SEC)

        # 0.0 - 3.2: Intro title
        if sec < 3.2:
            return intro_card.copy()

        # 3.2 - 10.7: Scene 1 (WeCom Alert Card + cursor clicks CTA)
        if sec < 10.7:
            lt = (sec - 3.2) / 7.5
            cx = lerp(SX + 1100, SX + 460, ease(min(1.0, max(0.0, (lt - 0.35) / 0.35))))
            cy = lerp(SY + 700, SY + 605, ease(min(1.0, max(0.0, (lt - 0.35) / 0.35))))
            click_t = (lt - 0.74) / 0.14 if 0.74 <= lt <= 0.88 else -1.0
            return make_stage_frame(
                wecom_stage, 0, "08:00 定时巡检发现 G02022474 波动放大 2.3 倍，主动推企微群", gp, cursor=(cx, cy, click_t)
            )

        # 10.7 - 19.2: Scene 2 (Workbench smooth zoom onto Row 1 + click AI 排查)
        if sec < 19.2:
            lt = (sec - 10.7) / 8.5
            zt = min(1.0, lt / 0.55)
            st = crop_zoom(im_wb, (0.16, 0.12, 0.995, 0.88), (0.175, 0.22, 0.995, 0.74), zt, SW, SH)
            # Highlight red row once zoomed in
            hbox = (18, 430, SW - 18, 610, RED) if lt > 0.45 else None
            cx = lerp(SX + 620, SX + 1500, ease(min(1.0, max(0.0, (lt - 0.52) / 0.24))))
            cy = lerp(SY + 520, SY + 485, ease(min(1.0, max(0.0, (lt - 0.52) / 0.24))))
            click_t = (lt - 0.80) / 0.14 if 0.80 <= lt <= 0.94 else -1.0
            cur = (cx, cy, click_t) if lt > 0.48 else None
            return make_stage_frame(
                st, 1, "08:02 红灯机台自动排第一，顶部自带效果看板，点击「AI 排查」", gp, cursor=cur, highlight_box=hbox
            )

        # 19.2 - 27.7: Scene 3 (Smart Analysis 30s comparison report pan/zoom)
        if sec < 27.7:
            lt = (sec - 19.2) / 8.5
            st = crop_zoom(im_rep, (0.18, 0.16, 0.99, 0.76), (0.19, 0.28, 0.985, 0.84), min(1.0, lt / 0.75), SW, SH)
            hbox = (38, 420, SW - 38, 795, BLUE) if lt > 0.55 else None
            return make_stage_frame(
                st, 2, "08:03 30 秒拉出同款 3 台机对比：另 2 台平稳，排除原材料锁定单机", gp, highlight_box=hbox
            )

        # 27.7 - 35.7: Scene 4 (Real Feedback Modal + cursor clicks submit)
        if sec < 35.7:
            lt = (sec - 27.7) / 8.0
            st = crop_zoom(im_mod, (0.16, 0.14, 0.99, 0.88), (0.24, 0.22, 0.88, 0.80), min(1.0, lt / 0.50), SW, SH)
            cx = lerp(SX + 580, SX + 945, ease(min(1.0, max(0.0, (lt - 0.52) / 0.25))))
            cy = lerp(SY + 350, SY + 645, ease(min(1.0, max(0.0, (lt - 0.52) / 0.25))))
            click_t = (lt - 0.80) / 0.14 if 0.80 <= lt <= 0.94 else -1.0
            cur = (cx, cy, click_t) if lt > 0.48 else None
            return make_stage_frame(
                st, 3, "08:18 现场复测后点「现场核查」：误报 48h 降噪，真异常同步记忆", gp, cursor=cur
            )

        # 35.7 - 43.7: Scene 5 (1-Click 8D D1-D5 Report)
        if sec < 43.7:
            lt = (sec - 35.7) / 8.0
            st = crop_zoom(im_8d, (0.18, 0.16, 0.99, 0.78), (0.19, 0.24, 0.985, 0.85), min(1.0, lt / 0.70), SW, SH)
            hbox = (34, 150, SW - 34, 780, GREEN) if lt > 0.55 else None
            return make_stage_frame(
                st, 4, "08:20 点「生成 8D 初稿」：自动结合厂内 SOP 生成 D1–D5 报告初稿", gp, highlight_box=hbox
            )

        # 43.7 - 49.2: Scene 6 (4 Supporting Backstage Modules 2x2 Mosaic)
        if sec < 49.2:
            return make_stage_frame(
                mosaic_stage, 5, "背后 4 大模块自动配合：知识库 · 技能库 · 长期记忆 · 风险事件台账", gp
            )

        # 49.2 - 52.4: Outro
        return outro_card.copy()

    # Scene boundary timestamps for 0.4s smooth crossfade transitions
    CUTS = [3.2, 10.7, 19.2, 27.7, 35.7, 43.7, 49.2]
    XFADE = 0.40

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
        # Smooth crossfade across scene cuts
        for cut in CUTS:
            if cut - XFADE / 2.0 < sec < cut + XFADE / 2.0:
                alpha = ease((sec - (cut - XFADE / 2.0)) / XFADE)
                before = render_at(cut - 0.02)
                after = render_at(cut + 0.02)
                frame = Image.blend(before, after, alpha)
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
