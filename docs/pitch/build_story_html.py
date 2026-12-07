"""方案 A（完整闭环版）：生成有头、有主线、全功能讲到位、有尾的交互式产品导览 HTML
1. 【头】一屏看懂这是什么工具、接在哪、解决哪 3 件事
2. 【身·上】交互式 5 镜头剧场：跟着一条真实异常走完 08:00 -> 08:20（可点画面按钮 / 自动播放 / 体验双分叉）
3. 【身·下】6 大配套功能交互 Tab 展台：自动巡检 / 风险事件 / 知识库 / 技能库 / 长期记忆 / 用户与审计，逐个配真图讲透怎么用
4. 【尾】4 个岗位日常分工速查 + 接入边界收口
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "screenshots"
OUT_HTML = HERE / "quality-ai-copilot-story.html"


def crop_data_uri(
    filename: str,
    crop_box: tuple[float, float, float, float] | None = None,
    max_width: int = 1440,
    quality: int = 88,
) -> str:
    with Image.open(SHOTS / filename) as im:
        im = im.convert("RGB")
        if crop_box is not None:
            w, h = im.size
            box = (int(w * crop_box[0]), int(h * crop_box[1]), int(w * crop_box[2]), int(h * crop_box[3]))
            im = im.crop(box)
        if im.width > max_width:
            im = im.resize((max_width, int(im.height * (max_width / im.width))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def build_story_html() -> Path:
    # 5 Story Scene focused screenshots
    u_wb_focus = crop_data_uri("01_workbench.png", (0.172, 0.20, 0.992, 0.80), max_width=1440, quality=90)
    u_rep_focus = crop_data_uri("02_report.png", (0.185, 0.175, 0.985, 0.845), max_width=1440, quality=90)
    u_modal_focus = crop_data_uri("08_feedback_modal.png", (0.175, 0.18, 0.985, 0.84), max_width=1440, quality=90)
    u_8d_focus = crop_data_uri("09_8d_report.png", (0.185, 0.175, 0.985, 0.845), max_width=1440, quality=90)

    # 5 Backstage Module focused screenshots (clean crops, minimal empty whitespace)
    u_sch = crop_data_uri("03_schedules.png", (0.172, 0.06, 0.992, 0.62), max_width=1360, quality=88)
    u_rsk = crop_data_uri("04_risks.png", (0.172, 0.06, 0.992, 0.66), max_width=1360, quality=88)
    # Crop Knowledge Base to show the uploaded real factory SOP rows cleanly
    u_kb = crop_data_uri("05_knowledge.png", (0.172, 0.06, 0.992, 0.99), max_width=1360, quality=88)
    u_skl = crop_data_uri("07_skills.png", (0.172, 0.06, 0.992, 0.92), max_width=1360, quality=88)
    u_mem = crop_data_uri("06_memories.png", (0.172, 0.06, 0.992, 0.78), max_width=1360, quality=88)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Quality AI Copilot · 产品全景与交互演示</title>
  <style>
    :root {{
      --bg: #0b1320;
      --panel: #111c2e;
      --panel-2: #16243b;
      --border: rgba(148, 163, 184, 0.18);
      --blue: #3b82f6;
      --green: #10b981;
      --red: #ef4444;
      --amber: #f59e0b;
      --text: #f8fafc;
      --muted: #94a3b8;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; background: var(--bg); color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      -webkit-font-smoothing: antialiased;
      scroll-behavior: smooth;
    }}
    body {{
      background:
        radial-gradient(circle at 18% 4%, rgba(37, 99, 235, 0.2), transparent 34%),
        radial-gradient(circle at 86% 12%, rgba(16, 185, 129, 0.12), transparent 30%),
        var(--bg);
    }}

    /* Sticky mini nav */
    .topnav {{
      position: sticky; top: 0; z-index: 50;
      background: rgba(11, 19, 32, 0.9); backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--border);
    }}
    .topnav-in {{
      max-width: 1120px; margin: 0 auto; padding: 10px 22px;
      display: flex; justify-content: space-between; align-items: center; gap: 14px;
    }}
    .brand {{ font-weight: 800; font-size: 15px; display: flex; align-items: center; gap: 8px; white-space: nowrap; }}
    .brand-dot {{
      width: 24px; height: 24px; border-radius: 6px;
      background: linear-gradient(135deg, #3b82f6, #10b981);
      display: inline-flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 900;
    }}
    .nav-links {{ display: flex; gap: 6px; }}
    .nav-links a {{
      color: var(--muted); text-decoration: none; font-size: 12.5px; font-weight: 600;
      padding: 5px 11px; border-radius: 999px; transition: all 0.15s; white-space: nowrap;
    }}
    .nav-links a:hover {{ color: #fff; background: rgba(59, 130, 246, 0.18); }}

    .wrap {{ max-width: 1120px; margin: 0 auto; padding: 30px 22px 72px; }}

    /* ==================== ACT 1: CLEAR INTRO (HEAD) ==================== */
    .intro {{
      background: linear-gradient(135deg, rgba(17, 28, 46, 0.95), rgba(22, 36, 59, 0.9));
      border: 1px solid var(--border); border-radius: 20px;
      padding: 28px 30px; margin-bottom: 36px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.3);
    }}
    .intro-top {{
      display: flex; justify-content: space-between; align-items: flex-start;
      flex-wrap: wrap; gap: 16px; margin-bottom: 20px;
    }}
    .intro-pill {{
      display: inline-block; font-size: 12px; font-weight: 700; color: #6ee7b7;
      background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.35);
      padding: 3px 11px; border-radius: 999px; margin-bottom: 10px;
    }}
    .intro h1 {{ margin: 0 0 8px; font-size: 28px; font-weight: 800; line-height: 1.25; }}
    .intro-sub {{ margin: 0; font-size: 14.5px; color: #cbd5e1; max-width: 760px; line-height: 1.65; }}
    .intro-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }}
    .ig-card {{
      background: rgba(15, 23, 42, 0.65); border: 1px solid var(--border);
      border-radius: 14px; padding: 15px 17px;
    }}
    .ig-num {{ font-size: 11.5px; font-weight: 800; color: #60a5fa; margin-bottom: 4px; display: block; }}
    .ig-card strong {{ display: block; font-size: 15.5px; color: #fff; margin-bottom: 5px; }}
    .ig-card p {{ margin: 0; font-size: 12.8px; color: var(--muted); line-height: 1.55; }}

    /* Section Headings */
    .sec-head {{
      display: flex; justify-content: space-between; align-items: flex-end;
      flex-wrap: wrap; gap: 12px; margin-bottom: 16px;
    }}
    .sec-kicker {{ font-size: 11.5px; font-weight: 800; color: #60a5fa; letter-spacing: 0.04em; margin-bottom: 3px; }}
    .sec-head h2 {{ margin: 0; font-size: 21px; font-weight: 800; }}
    .sec-head p {{ margin: 4px 0 0; font-size: 13px; color: var(--muted); }}

    .btn {{
      border: 1px solid var(--border); background: var(--panel-2); color: var(--text);
      border-radius: 999px; padding: 7px 15px; font-size: 12.5px; font-weight: 600;
      cursor: pointer; transition: all 0.15s; white-space: nowrap;
    }}
    .btn:hover {{ border-color: var(--blue); color: #fff; }}
    .btn.primary {{ background: var(--blue); border-color: var(--blue); color: #fff; }}
    .btn.primary:hover {{ background: #2563eb; }}
    .btn.playing {{ background: #dc2626; border-color: #dc2626; }}

    /* ==================== ACT 2: INTERACTIVE STORY THEATER ==================== */
    .story-sec {{ margin-bottom: 42px; }}
    .timeline {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; margin-bottom: 14px; }}
    .t-step {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
      padding: 10px 12px; text-align: left; color: var(--muted); cursor: pointer;
      transition: all 0.18s ease;
    }}
    .t-step:hover {{ border-color: rgba(59, 130, 246, 0.5); color: var(--text); }}
    .t-step.active {{
      background: linear-gradient(135deg, rgba(37, 99, 235, 0.24), rgba(16, 185, 129, 0.12));
      border-color: var(--blue); color: #fff;
      box-shadow: 0 0 0 1px rgba(59, 130, 246, 0.4);
    }}
    .t-time {{ font-size: 11px; font-weight: 800; color: #60a5fa; display: block; margin-bottom: 2px; }}
    .t-step.active .t-time {{ color: #6ee7b7; }}
    .t-name {{ font-size: 13px; font-weight: 700; display: block; }}

    .stage-shell {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 18px;
      overflow: hidden; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.38);
    }}
    .stage-bar {{
      background: rgba(15, 23, 42, 0.85); border-bottom: 1px solid var(--border);
      padding: 10px 18px; display: flex; justify-content: space-between; align-items: center; gap: 12px;
    }}
    .dots {{ display: flex; gap: 6px; }}
    .dots i {{ width: 10px; height: 10px; border-radius: 50%; display: block; }}
    .dots i:nth-child(1) {{ background: #f87171; }}
    .dots i:nth-child(2) {{ background: #fbbf24; }}
    .dots i:nth-child(3) {{ background: #34d399; }}
    .stage-title {{ font-size: 12.5px; font-weight: 600; color: #cbd5e1; }}
    .stage-hint {{
      font-size: 11.5px; font-weight: 700; color: #93c5fd;
      background: rgba(59, 130, 246, 0.16); padding: 3px 10px; border-radius: 999px;
    }}

    .stage-body {{
      position: relative; background: #0f172a; min-height: 500px;
      display: flex; align-items: center; justify-content: center; padding: 18px;
    }}
    .scene {{ display: none; width: 100%; }}
    .scene.active {{ display: block; }}
    .scene.anim {{ animation: fadeIn 0.24s ease; }}
    @keyframes fadeIn {{
      from {{ opacity: 0; transform: translateY(5px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}

    .wecom-stage {{
      display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 24px;
      align-items: center; padding: 14px 20px; min-height: 460px;
    }}
    .wecom-phone {{
      background: #ededed; color: #111827; border-radius: 18px; overflow: hidden;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45); border: 4px solid #1e293b;
      max-width: 470px; margin: 0 auto; width: 100%;
    }}
    .wc-top {{
      background: #2f7cf6; color: #fff; padding: 12px 16px;
      display: flex; justify-content: space-between; font-size: 13px; font-weight: 700;
    }}
    .wc-chat {{ padding: 16px; }}
    .wc-time {{ text-align: center; font-size: 11px; color: #6b7280; margin-bottom: 12px; }}
    .wc-msg {{ display: flex; gap: 10px; align-items: flex-start; }}
    .wc-av {{
      width: 34px; height: 34px; border-radius: 8px; flex-shrink: 0;
      background: linear-gradient(135deg, #1d4ed8, #10b981); color: #fff;
      display: grid; place-items: center; font-weight: 800; font-size: 12px;
    }}
    .wc-card {{
      background: #fff; border-radius: 10px; padding: 14px 15px; flex: 1;
      border-left: 4px solid #ef4444; box-shadow: 0 2px 8px rgba(0,0,0,0.06);
    }}
    .wc-card h4 {{ margin: 0 0 8px; font-size: 14px; color: #111827; }}
    .wc-kv {{ font-size: 12.5px; color: #374151; line-height: 1.75; }}
    .wc-kv b {{ color: #dc2626; }}
    .wc-cta {{
      margin-top: 12px; width: 100%; border: none; border-radius: 8px;
      background: #2563eb; color: #fff; padding: 10px 14px; font-size: 13px; font-weight: 700;
      cursor: pointer; animation: pulseBtn 1.8s infinite;
    }}
    .wc-cta:hover {{ background: #1d4ed8; }}
    .wecom-note h3 {{ margin: 0 0 12px; font-size: 24px; line-height: 1.3; }}
    .wecom-note p {{ margin: 0 0 16px; font-size: 14px; color: #cbd5e1; line-height: 1.7; }}
    .mini-stat {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .ms {{
      background: rgba(255,255,255,0.06); border: 1px solid var(--border);
      border-radius: 10px; padding: 8px 12px; font-size: 12.5px; color: #e2e8f0;
    }}
    .ms b {{ color: #60a5fa; }}

    .ui-stage {{
      position: relative; border-radius: 12px; overflow: hidden;
      border: 1px solid rgba(255,255,255,0.14); background: #fff; line-height: 0;
      max-width: 1040px; margin: 0 auto;
    }}
    .ui-stage img {{ width: 100%; height: auto; display: block; }}
    .hotspot {{
      position: absolute; transform: translate(-50%, -50%);
      border: 2px solid #fff; background: #2563eb; color: #fff;
      border-radius: 999px; padding: 7px 14px; font-size: 12.5px; font-weight: 800;
      cursor: pointer; white-space: nowrap; line-height: 1.2; z-index: 5;
      animation: pulseBtn 1.8s infinite; transition: transform 0.15s;
    }}
    .hotspot:hover {{ transform: translate(-50%, -50%) scale(1.06); }}
    .hotspot.green {{ background: #059669; animation: pulseGreen 1.8s infinite; }}
    .spot-ring {{
      position: absolute; border: 2.5px solid #ef4444; border-radius: 10px;
      background: rgba(239, 68, 68, 0.06); pointer-events: none;
      box-shadow: 0 0 0 9999px rgba(15, 23, 42, 0.26);
    }}
    .spot-ring.blue {{
      border-color: #3b82f6; background: rgba(59, 130, 246, 0.05);
      box-shadow: 0 0 0 9999px rgba(15, 23, 42, 0.22);
    }}
    @keyframes pulseBtn {{
      0% {{ box-shadow: 0 0 0 0 rgba(59, 130, 246, 0.7); }}
      70% {{ box-shadow: 0 0 0 13px rgba(59, 130, 246, 0); }}
      100% {{ box-shadow: 0 0 0 0 rgba(59, 130, 246, 0); }}
    }}
    @keyframes pulseGreen {{
      0% {{ box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }}
      70% {{ box-shadow: 0 0 0 13px rgba(16, 185, 129, 0); }}
      100% {{ box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }}
    }}

    .fp-banner {{
      display: none; margin-top: 12px; padding: 11px 16px; border-radius: 12px;
      background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.4);
      color: #a7f3d0; font-size: 13.5px; align-items: center; justify-content: space-between; gap: 12px;
    }}
    .fp-banner.show {{ display: flex; }}

    .stage-foot {{
      background: var(--panel-2); border-top: 1px solid var(--border);
      padding: 13px 20px; display: flex; justify-content: space-between; align-items: center;
      flex-wrap: wrap; gap: 12px;
    }}
    .caption {{ font-size: 14px; font-weight: 600; color: #f1f5f9; }}
    .caption b {{ color: #6ee7b7; }}
    .foot-nav {{ display: flex; gap: 8px; }}

    /* ==================== ACT 3: 6-TAB MODULE EXPLORER ==================== */
    .mods-sec {{ margin-bottom: 42px; }}
    .mod-tabs {{
      display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; margin-bottom: 14px;
    }}
    .m-tab {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
      padding: 11px 10px; text-align: center; cursor: pointer; color: var(--muted);
      transition: all 0.16s;
    }}
    .m-tab:hover {{ border-color: rgba(59, 130, 246, 0.5); color: #fff; }}
    .m-tab.active {{
      background: var(--blue); border-color: var(--blue); color: #fff;
      box-shadow: 0 8px 20px rgba(37, 99, 235, 0.35);
    }}
    .m-tab strong {{ display: block; font-size: 13.5px; }}
    .m-tab span {{ display: block; font-size: 11px; opacity: 0.82; margin-top: 2px; }}

    .mod-panel {{
      display: none; background: var(--panel); border: 1px solid var(--border);
      border-radius: 18px; padding: 22px; gap: 22px; align-items: center;
      box-shadow: 0 16px 40px rgba(0, 0, 0, 0.28);
    }}
    .mod-panel.active {{ display: grid; grid-template-columns: 1.35fr 0.85fr; }}
    .mod-panel.full {{ grid-template-columns: 1fr; }}
    .mp-img-box {{
      border-radius: 12px; overflow: hidden; border: 1px solid rgba(255,255,255,0.14);
      background: #fff; line-height: 0; position: relative;
    }}
    .mp-img-box img {{ width: 100%; height: auto; display: block; cursor: zoom-in; }}
    .mp-zoom {{
      position: absolute; right: 10px; bottom: 10px;
      background: rgba(15, 23, 42, 0.78); color: #fff; font-size: 11px;
      padding: 4px 10px; border-radius: 999px; line-height: 1.2; pointer-events: none;
    }}
    .mp-info {{ display: flex; flex-direction: column; gap: 12px; }}
    .mp-entry {{
      display: inline-block; align-self: flex-start; font-size: 11.5px; font-weight: 700;
      color: #93c5fd; background: rgba(59, 130, 246, 0.16); padding: 3px 10px; border-radius: 999px;
    }}
    .mp-info h3 {{ margin: 0; font-size: 20px; }}
    .mp-one {{ margin: 0; font-size: 13.5px; color: #cbd5e1; }}
    .mp-pts {{ display: flex; flex-direction: column; gap: 9px; }}
    .mp-pt {{
      background: rgba(15, 23, 42, 0.65); border: 1px solid var(--border);
      border-radius: 10px; padding: 10px 13px;
    }}
    .mp-pt strong {{ display: block; font-size: 13px; color: #6ee7b7; margin-bottom: 2px; }}
    .mp-pt span {{ display: block; font-size: 12.6px; color: #e2e8f0; line-height: 1.5; }}
    .mp-link {{
      font-size: 12px; font-weight: 700; color: #93c5fd;
      padding-top: 6px; border-top: 1px dashed var(--border);
    }}

    /* Admin 4-card layout inside Tab 6 */
    .admin-4 {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-top: 14px; }}
    .a-card {{
      background: rgba(15, 23, 42, 0.7); border: 1px solid var(--border);
      border-radius: 12px; padding: 15px;
    }}
    .a-card strong {{ display: block; font-size: 14.5px; color: #6ee7b7; margin-bottom: 6px; }}
    .a-card p {{ margin: 0; font-size: 12.8px; color: #cbd5e1; line-height: 1.6; }}

    /* ==================== ACT 4: CLEAR OUTRO (TAIL) ==================== */
    .tail-card {{
      background: linear-gradient(135deg, rgba(17, 28, 46, 0.96), rgba(15, 41, 66, 0.94));
      border: 1px solid rgba(59, 130, 246, 0.35); border-radius: 20px; padding: 26px 28px;
    }}
    .role-list {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; margin: 16px 0 20px; }}
    .r-row {{
      background: rgba(15, 23, 42, 0.65); border: 1px solid var(--border);
      border-radius: 12px; padding: 13px 15px; display: flex; gap: 12px; align-items: flex-start;
    }}
    .r-tag {{
      flex-shrink: 0; font-size: 12px; font-weight: 800; color: #fff;
      background: var(--blue); padding: 4px 10px; border-radius: 8px; min-width: 82px; text-align: center;
    }}
    .r-tag.g {{ background: #059669; }}
    .r-tag.a {{ background: #d97706; }}
    .r-tag.n {{ background: #334155; }}
    .r-row strong {{ display: block; font-size: 13.5px; color: #fff; margin-bottom: 3px; }}
    .r-row span {{ display: block; font-size: 12.5px; color: var(--muted); line-height: 1.5; }}

    .tail-foot {{
      display: flex; justify-content: space-between; align-items: center;
      flex-wrap: wrap; gap: 12px; padding-top: 16px; border-top: 1px solid var(--border);
    }}
    .tail-foot strong {{ font-size: 15px; color: #6ee7b7; }}
    .tail-badges {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .tb {{
      font-size: 12px; font-weight: 600; color: #cbd5e1;
      background: rgba(255,255,255,0.08); padding: 5px 12px; border-radius: 999px;
    }}

    /* Zoom Lightbox */
    .lb {{
      position: fixed; inset: 0; z-index: 100; background: rgba(2, 6, 23, 0.9);
      display: none; align-items: center; justify-content: center; padding: 20px; cursor: zoom-out;
    }}
    .lb.open {{ display: flex; }}
    .lb img {{ max-width: 95vw; max-height: 90vh; border-radius: 10px; background: #fff; }}

    @media (max-width: 900px) {{
      .intro-grid, .timeline, .wecom-stage, .mod-tabs, .mod-panel.active, .admin-4, .role-list {{
        grid-template-columns: 1fr;
      }}
      .nav-links {{ display: none; }}
    }}
  </style>
</head>
<body>
  <header class="topnav">
    <div class="topnav-in">
      <div class="brand"><span class="brand-dot">AI</span><span>Quality AI Copilot</span></div>
      <nav class="nav-links">
        <a href="#intro">① 这是什么</a>
        <a href="#story">② 20 分钟主线演练</a>
        <a href="#modules">③ 其余 6 大功能</a>
        <a href="#roles">④ 各岗位怎么上手</a>
      </nav>
    </div>
  </header>

  <main class="wrap">
    <!-- ==================== 【头】这是什么工具？ ==================== -->
    <section class="intro" id="intro">
      <div class="intro-top">
        <div>
          <span class="intro-pill">产线质量 AI 助手 · 内网只读部署 · 0 元硬件 · 不停产</span>
          <h1>Quality AI Copilot 是干什么的？</h1>
          <p class="intro-sub">
            它是接在公司现有质检数据（MOM）上的网页 AI 助手——<strong>只看不改，不影响正常生产</strong>。帮你把过去靠人工翻报表、导 Excel 查机台、熬夜写异常报告的工作，变成下面这 3 件自动运转的事：
          </p>
        </div>
      </div>
      <div class="intro-grid">
        <div class="ig-card">
          <span class="ig-num">01 · 事前拦隐患</span>
          <strong>提前 1–3 天标出变差机台</strong>
          <p>用真实历史抽检数据算过程趋势，哪怕报表还写着“合格”，也能把正在下漂、波动放大的机台排到第一。</p>
        </div>
        <div class="ig-card">
          <span class="ig-num">02 · 事中提效率</span>
          <strong>30 秒查原因 · 5 分钟出 8D 初稿</strong>
          <p>自动拉出同款产品的其他机台做对比，排除原材料问题、给出排查步骤；确认真异常后一键生成 D1–D5 初稿。</p>
        </div>
        <div class="ig-card">
          <span class="ig-num">03 · 事后留经验</span>
          <strong>自动推群 · 经验与规范留系统</strong>
          <p>定时巡检自动发企微/钉钉群；把厂内 SOP、分析模板、老师傅核查结论沉淀下来，误报 48 小时不再打扰。</p>
        </div>
      </div>
    </section>

    <!-- ==================== 【身·上】主线交互剧场 ==================== -->
    <section class="story-sec" id="story">
      <div class="sec-head">
        <div>
          <div class="sec-kicker">核心主线体验 · 亲手点一遍</div>
          <h2>跟着一条真实异常（G02022474）走完 20 分钟闭环</h2>
          <p>直接点击画面里发光的蓝色按钮，或点右侧「自动演一遍」，看核心功能怎么串起来运转</p>
        </div>
        <button class="btn primary" id="autoBtn" type="button" onclick="toggleAuto()">▶ 自动演一遍</button>
      </div>

      <nav class="timeline">
        <button class="t-step active" data-i="0" onclick="go(0)">
          <span class="t-time">08:00 · 自动巡检</span>
          <span class="t-name">① 企微群收到告警</span>
        </button>
        <button class="t-step" data-i="1" onclick="go(1)">
          <span class="t-time">08:02 · 预测预警</span>
          <span class="t-name">② 定位排第一的红灯</span>
        </button>
        <button class="t-step" data-i="2" onclick="go(2)">
          <span class="t-time">08:03 · 智能分析</span>
          <span class="t-name">③ 30 秒对比出原因</span>
        </button>
        <button class="t-step" data-i="3" onclick="go(3)">
          <span class="t-time">08:18 · 现场核查</span>
          <span class="t-name">④ 标真假（双分叉）</span>
        </button>
        <button class="t-step" data-i="4" onclick="go(4)">
          <span class="t-time">08:20 · 一键成稿</span>
          <span class="t-name">⑤ 自动出 8D 初稿</span>
        </button>
      </nav>

      <div class="stage-shell">
        <div class="stage-bar">
          <div class="dots"><i></i><i></i><i></i></div>
          <span class="stage-title" id="stageTitle">08:00 · 企微值班群收到早班巡检告警卡片</span>
          <span class="stage-hint" id="stageHint">请点击卡片里的按钮进入下一步</span>
        </div>

        <div class="stage-body">
          <!-- SCENE 0 -->
          <div class="scene active" data-s="0">
            <div class="wecom-stage">
              <div class="wecom-phone">
                <div class="wc-top"><span>早班质量预警值班群（18）</span><span>08:00</span></div>
                <div class="wc-chat">
                  <div class="wc-time">今天 08:00 · 自动质量巡检</div>
                  <div class="wc-msg">
                    <div class="wc-av">AI</div>
                    <div class="wc-card">
                      <h4>🚨 早班自动巡检 · 发现高风险机台</h4>
                      <div class="wc-kv">
                        机台号：<b>G02022474</b>（金球推力）<br />
                        风险评分：<b>77.8 分</b> · 安全余量仅剩 <b>4.8%</b><br />
                        异常信号：均值持续下漂，近期波动放大 <b>2.3 倍</b><br />
                        建议：优先点开「AI 排查」对比同款产品机台
                      </div>
                      <button class="wc-cta" type="button" onclick="go(1)">点此打开「预测预警榜」查看 →</button>
                    </div>
                  </div>
                </div>
              </div>
              <div class="wecom-note">
                <span class="intro-pill">起点 · 无人值守自动巡检</span>
                <h3>产线平稳不刷屏，<br />有苗头才往群里喊人</h3>
                <p>每天 08:00 自动扫描全车间 125 台次。今天这台 <strong>G02022474</strong> 抽检报表全写着“合格”，但波动已放大 2.3 倍，系统提前发红灯卡片到工作群。</p>
                <div class="mini-stat">
                  <div class="ms">平稳日：<b>安静跳过不发消息</b></div>
                  <div class="ms">风险日：<b>企微 / 钉钉 / 飞书直推</b></div>
                </div>
              </div>
            </div>
          </div>

          <!-- SCENE 1 -->
          <div class="scene" data-s="1">
            <div class="ui-stage">
              <img src="{u_wb_focus}" alt="预测预警工作台" />
              <div class="spot-ring" style="left:1.5%; top:46.5%; width:97%; height:22%;"></div>
              <button class="hotspot" style="left:90%; top:52%;" type="button" onclick="go(2)">点这里：AI 排查 →</button>
            </div>
          </div>

          <!-- SCENE 2 -->
          <div class="scene" data-s="2">
            <div class="ui-stage">
              <img src="{u_rep_focus}" alt="智能分析对比报告" />
              <div class="spot-ring blue" style="left:2.5%; top:50%; width:95%; height:48%;"></div>
              <button class="hotspot green" style="left:82%; top:90%;" type="button" onclick="go(3)">去现场复测完，点「现场核查」→</button>
            </div>
          </div>

          <!-- SCENE 3 -->
          <div class="scene" data-s="3">
            <div class="ui-stage">
              <img src="{u_modal_focus}" alt="现场核查弹窗" />
              <button class="hotspot green" style="left:41%; top:40%;" type="button" onclick="showFP()">分支 A：标为误报</button>
              <button class="hotspot" style="left:65%; top:76%;" type="button" onclick="go(4)">分支 B：确认真异常 → 生成 8D 初稿</button>
            </div>
            <div class="fp-banner" id="fpBanner">
              <span>✅ <strong>分支 A 效果：</strong>自动写入「长期记忆」团队共享，该机台 <strong>48 小时内不再重复告警</strong>！</span>
              <button class="btn" type="button" onclick="jumpToTab('mem')">去下方看「长期记忆」界面 ↓</button>
            </div>
          </div>

          <!-- SCENE 4 -->
          <div class="scene" data-s="4">
            <div class="ui-stage">
              <img src="{u_8d_focus}" alt="一键生成 8D 报告初稿" />
              <div class="spot-ring blue" style="left:2.5%; top:24%; width:95%; height:72%;"></div>
              <button class="hotspot green" style="left:82%; top:11%;" type="button" onclick="go(0)">闭环完成 · 重新演一遍 ↻</button>
            </div>
          </div>
        </div>

        <div class="stage-foot">
          <div class="caption" id="stageCaption"><b>08:00</b> 自动巡检发现 G02022474 波动放大 2.3 倍，主动推送告警卡片到企微群。</div>
          <div class="foot-nav">
            <button class="btn" type="button" onclick="step(-1)">← 上一步</button>
            <button class="btn primary" type="button" onclick="step(1)">下一步 →</button>
          </div>
        </div>
      </div>
    </section>

    <!-- ==================== 【身·下】其余 6 大功能模块 Tab 详解 ==================== -->
    <section class="mods-sec" id="modules">
      <div class="sec-head">
        <div>
          <div class="sec-kicker">系统全功能详解 · 点击标签切换查看</div>
          <h2>除了上面这条主线，系统里还有这 6 个配套模块怎么用？</h2>
          <p>每个模块各司其职，点击标签看真实界面 + 3 条具体用法（点击图片可放大）</p>
        </div>
      </div>

      <div class="mod-tabs" role="tablist">
        <button class="m-tab active" data-t="sch" onclick="switchTab('sch')"><strong>自动巡检</strong><span>定时扫 + 推群</span></button>
        <button class="m-tab" data-t="rsk" onclick="switchTab('rsk')"><strong>风险事件</strong><span>去重跟踪台账</span></button>
        <button class="m-tab" data-t="kb" onclick="switchTab('kb')"><strong>知识库</strong><span>传厂内 SOP</span></button>
        <button class="m-tab" data-t="skl" onclick="switchTab('skl')"><strong>技能库</strong><span>标准分析模板</span></button>
        <button class="m-tab" data-t="mem" onclick="switchTab('mem')"><strong>长期记忆</strong><span>共享 + 48h 降噪</span></button>
        <button class="m-tab" data-t="adm" onclick="switchTab('adm')"><strong>用户与审计</strong><span>分权 + 全留痕</span></button>
      </div>

      <!-- Tab 1: 自动巡检 -->
      <div class="mod-panel active" data-p="sch">
        <div class="mp-img-box">
          <img src="{u_sch}" alt="自动巡检界面" onclick="openLb(this.src)" />
          <span class="mp-zoom">点击放大</span>
        </div>
        <div class="mp-info">
          <span class="mp-entry">入口：左侧菜单「自动巡检」</span>
          <h3>定时自动体检 + 群消息推送</h3>
          <p class="mp-one">代替每天早班 40 分钟人工翻系统，让系统到点自己跑、有异常才喊人。</p>
          <div class="mp-pts">
            <div class="mp-pt"><strong>1. 自由设排班与群机器人</strong><span>点右上角「创建任务」，设每天早 8 点/每周/按小时执行，粘入企微/钉钉/飞书 Webhook 并测试发送。</span></div>
            <div class="mp-pt"><strong>2. 开「ML 雷达触发」防刷屏</strong><span>设风险分阈值（如 ≥55）：全车间平稳时直接跳过不发消息，检出高风险才运行深度分析并推告警卡。</span></div>
            <div class="mp-pt"><strong>3. 运行记录全留档</strong><span>随时回看历次执行结果与完整报告，支持手动点「立即运行」补跑或一键暂停。</span></div>
          </div>
          <div class="mp-link">联动：检出的异常自动进「风险事件」；跳过与命中次数同步计入「ML 预测预警」顶部看板。</div>
        </div>
      </div>

      <!-- Tab 2: 风险事件 -->
      <div class="mod-panel" data-p="rsk">
        <div class="mp-img-box">
          <img src="{u_rsk}" alt="风险事件界面" onclick="openLb(this.src)" />
          <span class="mp-zoom">点击放大</span>
        </div>
        <div class="mp-info">
          <span class="mp-entry">入口：左侧菜单「风险事件」</span>
          <h3>异常问题统一跟踪台账</h3>
          <p class="mp-one">不用手工登记 Excel 异常表，系统把分析与巡检发现的所有风险自动管起来。</p>
          <div class="mp-pts">
            <div class="mp-pt"><strong>1. 自动归集 + 合并去重</strong><span>同一台机台连续多天偏低不会重复建几十条，自动合并成 1 条并累加右侧「出现次数」。</span></div>
            <div class="mp-pt"><strong>2. 清晰的状态流转</strong><span>支持按状态、高/中/低等级或机台号筛选，点详情把进度改为「待确认 → 跟踪中 → 已关闭」。</span></div>
            <div class="mp-pt"><strong>3. 一键接力深入追查</strong><span>点开任意历史风险，点「深入分析」就能把历史证据自动带回「智能分析」接着查。</span></div>
          </div>
          <div class="mp-link">联动：由「智能分析」「自动巡检」自动写入，也可一键跳回「智能分析」继续追查。</div>
        </div>
      </div>

      <!-- Tab 3: 知识库 -->
      <div class="mod-panel" data-p="kb">
        <div class="mp-img-box">
          <img src="{u_kb}" alt="知识库界面" onclick="openLb(this.src)" />
          <span class="mp-zoom">点击放大</span>
        </div>
        <div class="mp-info">
          <span class="mp-entry">入口：左侧菜单「知识库」</span>
          <h3>公司专属规范与案例库</h3>
          <p class="mp-one">把厂里现成的作业规范、检验标准、历史故障复盘传进去，让 AI 按本厂规矩给建议。</p>
          <div class="mp-pts">
            <div class="mp-pt"><strong>1. 支持复杂文档直接传</strong><span>点右上角「上传文档」，支持 PDF（含表格、插图、扫描件中文 OCR 自动识字）、Word、文本文件。</span></div>
            <div class="mp-pt"><strong>2. 按车间场景隔离</strong><span>上传时选好所属场景（如 LED 封装 / SMT）与类型（SOP / 历史案例），不同车间互不串台。</span></div>
            <div class="mp-pt"><strong>3. 传完自动检索引用</strong><span>平时提问不用手动勾文件，系统排查异常或写 8D D4 根因时会自动匹配引用厂内规范。</span></div>
          </div>
          <div class="mp-link">联动：配置一次，后续所有「智能分析」「自动巡检」「8D 初稿」自动检索引用。</div>
        </div>
      </div>

      <!-- Tab 4: 技能库 -->
      <div class="mod-panel" data-p="skl">
        <div class="mp-img-box">
          <img src="{u_skl}" alt="技能库界面" onclick="openLb(this.src)" />
          <span class="mp-zoom">点击放大</span>
        </div>
        <div class="mp-info">
          <span class="mp-entry">入口：左侧菜单「技能库」</span>
          <h3>一键复用的标准分析模板</h3>
          <p class="mp-one">把好用的排查思路和交接班汇报格式固化成模板，保证全团队输出水准一致。</p>
          <div class="mp-pts">
            <div class="mp-pt"><strong>1. 开箱内置 4 套标准技能</strong><span>内置多机台横向对标、LED 推拉力专项审计、班次质量交接简报、良率突降五步排查法，生效即自动套用。</span></div>
            <div class="mp-pt"><strong>2. 复制改造 &amp; 一句话新建</strong><span>可点「复制改造」按本车间习惯微调，也可点「创建技能」用自然语言描述格式让 AI 生成新模板。</span></div>
            <div class="mp-pt"><strong>3. 严格安全边界</strong><span>技能只提供分析指令，涉及建定时任务等变更操作必须弹出人工确认按钮批准后才会执行。</span></div>
          </div>
          <div class="mp-link">联动：「智能分析」与「自动巡检」按提问意图自动加载匹配技能。</div>
        </div>
      </div>

      <!-- Tab 5: 长期记忆 -->
      <div class="mod-panel" data-p="mem">
        <div class="mp-img-box">
          <img src="{u_mem}" alt="长期记忆界面" onclick="openLb(this.src)" />
          <span class="mp-zoom">点击放大</span>
        </div>
        <div class="mp-info">
          <span class="mp-entry">入口：左侧菜单「长期记忆」</span>
          <h3>团队经验沉淀 + 48h 误报降噪</h3>
          <p class="mp-one">记住现场核查结论、产线特殊背景和汇报偏好，换班不丢经验、误报不再反复骚扰。</p>
          <div class="mp-pts">
            <div class="mp-pt"><strong>1. 现场核查自动回流</strong><span>在预测预警榜标完「真异常 / 误报」自动写入并打上「ML 现场核查回流」标签，下一班同事直接可见。</span></div>
            <div class="mp-pt"><strong>2. 48 小时智能降噪</strong><span>标为误报（如刚换新瓷嘴前 3 卡磨合）或已处置的机台，48 小时内不再重复触发雷达告警。</span></div>
            <div class="mp-pt"><strong>3. 团队与个人分开管控</strong><span>「团队共享」放产线核实结论，「个人私有」放个人看数习惯；每条随时可编辑、停用或删除。</span></div>
          </div>
          <div class="mp-link">联动：接收「ML 预测预警」核查回流与「智能分析」沉淀结论，反哺下次告警与分析。</div>
        </div>
      </div>

      <!-- Tab 6: 用户与审计 -->
      <div class="mod-panel full" data-p="adm">
        <div class="mp-info">
          <span class="mp-entry">入口：左侧菜单「用户与审计」（仅管理员可见）</span>
          <h3>岗位分权管控、内网安全边界与全量审计日志</h3>
          <p class="mp-one">全栈部署在公司内网，对现有生产/质检系统只看不改、绝不碰机台控制；谁看什么、点过什么全可追溯。</p>
          <div class="admin-4">
            <div class="a-card"><strong>4 级角色分权</strong><p>只读（viewer）仅看报告；分析员（analyst）可提问核查；主管（supervisor）可配巡检与重训；管理员（admin）管账号审计。</p></div>
            <div class="a-card"><strong>车间数据隔离</strong><p>管理员按人员勾选允许访问的车间场景，不同车间的数据与分析记录彼此隔离、互不串看。</p></div>
            <div class="a-card"><strong>账号密码保护</strong><p>新账号首次登录强制修改初始密码；连续输错自动锁定；人员离职管理员可一键停用并踢下线。</p></div>
            <div class="a-card"><strong>全量审计 &amp; 自动更新</strong><p>登录、核查、改巡检、传文档、重训全记审计日志；支持设每周凌晨自动用最新数据重训模型。</p></div>
          </div>
        </div>
      </div>
    </section>

    <!-- ==================== 【尾】各岗位怎么用 & 收口 ==================== -->
    <section class="tail-card" id="roles">
      <div class="sec-kicker">日常落地分工 · 各岗位每天怎么用</div>
      <h2 style="margin: 0; font-size: 20px">每人只需记住自己的 1–2 个入口，10 分钟上手</h2>

      <div class="role-list">
        <div class="r-row">
          <span class="r-tag">一线质量</span>
          <div><strong>入口：ML 预测预警</strong><span>看高风险机台 → 点「AI 排查」看对比 → 现场复测后点「现场核查」→ 真异常一键生成 8D 初稿。</span></div>
        </div>
        <div class="r-row">
          <span class="r-tag g">车间主管</span>
          <div><strong>入口：工作群 + 风险事件</strong><span>早班看群里推送的重点机台 → 进「风险事件」跟进处理状态 → 需深查点「深入分析」追查。</span></div>
        </div>
        <div class="r-row">
          <span class="r-tag a">运营管理</span>
          <div><strong>入口：工作群 + 成效看板</strong><span>每天 2 分钟看群摘要；每周看预测页顶部「预警闭环成效」掌握真异常拦截率与巡检次数。</span></div>
        </div>
        <div class="r-row">
          <span class="r-tag n">IT / 管理员</span>
          <div><strong>入口：用户审计 + 重训计划</strong><span>开账号分权限、导入厂内规范到「知识库」、配好早班巡检与每周凌晨自动更新，日常零维护。</span></div>
        </div>
      </div>

      <div class="tail-foot">
        <strong>全系统 8 大模块已开发就绪，随时支持 5 分钟真实数据现场演示</strong>
        <div class="tail-badges">
          <span class="tb">内网只读部署</span>
          <span class="tb">0 元硬件投入</span>
          <span class="tb">零停产风险</span>
          <span class="tb">可先单车间试跑 2 周</span>
        </div>
      </div>
    </section>
  </main>

  <div class="lb" id="lb" onclick="this.classList.remove('open')">
    <img id="lb-img" src="" alt="" />
  </div>

  <script>
    const META = [
      {{ title: '08:00 · 企微值班群收到早班巡检告警卡片', hint: '点卡片里的蓝色按钮进入系统', cap: '<b>08:00</b> 自动巡检发现 G02022474 波动放大 2.3 倍，主动推送告警卡片到企微群。' }},
      {{ title: '08:02 · ML 预测预警榜（顶部看成效，第一行红灯置顶）', hint: '点红灯行右侧的「AI 排查」按钮', cap: '<b>08:02</b> 红灯机台排第一，标出“余量 4.8% / 波动 2.3 倍”，点「AI 排查」查原因。' }},
      {{ title: '08:03 · 智能分析 30 秒生成单机对比报告', hint: '看完对比表，去现场复测后点「现场核查」', cap: '<b>08:03</b> 自动拉出同款 3 台机实测对比——另 2 台平稳，排除原材料，锁定单机检查。' }},
      {{ title: '08:18 · 现场核查弹窗（试试点击两个分支）', hint: '可分别点击「标为误报」或「确认真异常」', cap: '<b>08:18</b> 复测回来点一下：标误报 48h 免打扰；确认真异常，顺手一键出 8D 初稿。' }},
      {{ title: '08:20 · 自动生成标准 8D 异常报告初稿（D1–D5）', hint: '可直接导出 Markdown 或打印 PDF 流转', cap: '<b>08:20</b> 自动结合对比数据、核查备注与厂内 SOP 生成 D1–D5 规范初稿，闭环完成。' }}
    ];
    let cur = 0, timer = null;
    function go(idx) {{
      cur = (idx + META.length) % META.length;
      document.querySelectorAll('.t-step').forEach((el, i) => el.classList.toggle('active', i === cur));
      document.querySelectorAll('.scene').forEach((el, i) => {{
        el.classList.toggle('active', i === cur);
        el.classList.toggle('anim', i === cur);
      }});
      document.getElementById('stageTitle').textContent = META[cur].title;
      document.getElementById('stageHint').textContent = META[cur].hint;
      document.getElementById('stageCaption').innerHTML = META[cur].cap;
      if (cur !== 3) document.getElementById('fpBanner').classList.remove('show');
    }}
    function step(d) {{ go(cur + d); }}
    function showFP() {{ document.getElementById('fpBanner').classList.add('show'); }}
    function toggleAuto() {{
      const btn = document.getElementById('autoBtn');
      if (timer) {{ clearInterval(timer); timer = null; btn.textContent = '▶ 自动演一遍'; btn.classList.remove('playing'); return; }}
      btn.textContent = '■ 停止自动播放'; btn.classList.add('playing');
      go(0);
      timer = setInterval(() => {{ if (cur === META.length - 1) {{ toggleAuto(); return; }} go(cur + 1); }}, 3800);
    }}
    function switchTab(key) {{
      document.querySelectorAll('.m-tab').forEach(el => el.classList.toggle('active', el.dataset.t === key));
      document.querySelectorAll('.mod-panel').forEach(el => el.classList.toggle('active', el.dataset.p === key));
    }}
    function jumpToTab(key) {{
      switchTab(key);
      document.getElementById('modules').scrollIntoView({{ behavior: 'smooth', block: 'start' }});
    }}
    function openLb(src) {{
      document.getElementById('lb-img').src = src;
      document.getElementById('lb').classList.add('open');
    }}
    document.addEventListener('keydown', (e) => {{
      if (e.key === 'Escape') document.getElementById('lb').classList.remove('open');
      if (e.key === 'ArrowRight') step(1);
      if (e.key === 'ArrowLeft') step(-1);
    }});
  </script>
</body>
</html>
"""
    OUT_HTML.write_text(html, encoding="utf-8")
    return OUT_HTML


if __name__ == "__main__":
    p = build_story_html()
    print(f"Generated: {p} ({p.stat().st_size:,} bytes)")
