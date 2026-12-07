"""方案 A：生成交互式故事导览单页 HTML《Quality AI Copilot · 跟着一条真实异常走完 20 分钟》
- 不按 8 个菜单平铺，而是按 08:00 -> 08:20 的 5 个真实场景演一遍
- 可直接点击画面中发光的真实按钮（或自动播放 / 上下步）亲手走完闭环
- 支持现场核查「误报 48h 降噪」vs「真异常生成 8D」双分叉互动体验
- 底部 4 张精简卡片收口后台支撑模块（知识库 / 技能库 / 长期记忆 / 风险与审计），点开可看高清原图
- 100% 单文件离线可用（图片内嵌）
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
    """Load PNG, optionally crop by normalized (x0, y0, x1, y1), resize, and return JPEG data URI."""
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
    # Focused high-impact crops for the 5 story scenes (no distracting empty margins!)
    # Scene 2: Workbench cropped cleanly to main content (ROI cards + Top 3 high-risk rows including G02022474)
    u_wb_focus = crop_data_uri("01_workbench.png", (0.172, 0.20, 0.992, 0.80), max_width=1440, quality=90)
    # Scene 3: Report cropped cleanly to the report card (6 KPI cards + blue verdict + comparison table)
    u_rep_focus = crop_data_uri("02_report.png", (0.185, 0.175, 0.985, 0.845), max_width=1440, quality=90)
    # Scene 4: Feedback modal cropped nicely around the centered modal + subtle dimmed workbench context
    u_modal_focus = crop_data_uri("08_feedback_modal.png", (0.175, 0.18, 0.985, 0.84), max_width=1440, quality=90)
    # Scene 5: 8D Report cropped cleanly to the 8D D1-D5 report card
    u_8d_focus = crop_data_uri("09_8d_report.png", (0.185, 0.175, 0.985, 0.845), max_width=1440, quality=90)

    # Full crisp views for the 4 supporting backstage modules + false-positive memory preview
    u_kb = crop_data_uri("05_knowledge.png", (0.172, 0.06, 0.992, 0.99), max_width=1360, quality=86)
    u_skl = crop_data_uri("07_skills.png", (0.172, 0.06, 0.992, 0.92), max_width=1360, quality=86)
    u_mem = crop_data_uri("06_memories.png", (0.172, 0.06, 0.992, 0.78), max_width=1360, quality=86)
    u_rsk = crop_data_uri("04_risks.png", (0.172, 0.06, 0.992, 0.65), max_width=1360, quality=86)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Quality AI Copilot · 跟着一条真实异常走完 20 分钟</title>
  <style>
    :root {{
      --bg: #0b1320;
      --panel: #111c2e;
      --panel-2: #16243b;
      --border: rgba(148, 163, 184, 0.18);
      --blue: #3b82f6;
      --blue-glow: rgba(59, 130, 246, 0.45);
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
    }}
    body {{
      background:
        radial-gradient(circle at 18% 8%, rgba(37, 99, 235, 0.18), transparent 36%),
        radial-gradient(circle at 86% 18%, rgba(16, 185, 129, 0.12), transparent 32%),
        var(--bg);
      min-height: 100vh;
    }}

    .wrap {{ max-width: 1120px; margin: 0 auto; padding: 26px 22px 64px; }}

    /* Top Header */
    .hdr {{
      display: flex; justify-content: space-between; align-items: center;
      flex-wrap: wrap; gap: 14px; margin-bottom: 20px;
    }}
    .hdr-l h1 {{ margin: 0; font-size: 23px; font-weight: 800; letter-spacing: -0.01em; }}
    .hdr-l p {{ margin: 4px 0 0; font-size: 13.5px; color: var(--muted); }}
    .hdr-r {{ display: flex; align-items: center; gap: 8px; }}
    .btn {{
      border: 1px solid var(--border); background: var(--panel-2); color: var(--text);
      border-radius: 999px; padding: 7px 15px; font-size: 12.5px; font-weight: 600;
      cursor: pointer; transition: all 0.15s;
    }}
    .btn:hover {{ border-color: var(--blue); color: #fff; }}
    .btn.primary {{ background: var(--blue); border-color: var(--blue); color: #fff; }}
    .btn.primary:hover {{ background: #2563eb; }}
    .btn.playing {{ background: #dc2626; border-color: #dc2626; }}

    /* 5-Scene Timeline Stepper */
    .timeline {{
      display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px;
      margin-bottom: 16px;
    }}
    .t-step {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
      padding: 10px 12px; text-align: left; color: var(--muted); cursor: pointer;
      transition: all 0.18s ease; position: relative; overflow: hidden;
    }}
    .t-step:hover {{ border-color: rgba(59, 130, 246, 0.5); color: var(--text); }}
    .t-step.active {{
      background: linear-gradient(135deg, rgba(37, 99, 235, 0.24), rgba(16, 185, 129, 0.12));
      border-color: var(--blue); color: #fff;
      box-shadow: 0 0 0 1px rgba(59, 130, 246, 0.4), 0 8px 24px rgba(0, 0, 0, 0.25);
    }}
    .t-time {{
      font-size: 11px; font-weight: 800; color: #60a5fa; letter-spacing: 0.04em;
      display: block; margin-bottom: 2px;
    }}
    .t-step.active .t-time {{ color: #6ee7b7; }}
    .t-name {{ font-size: 13px; font-weight: 700; display: block; }}

    /* Interactive Theater Stage */
    .stage-shell {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 18px;
      overflow: hidden; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.42);
    }}
    .stage-bar {{
      background: rgba(15, 23, 42, 0.85); border-bottom: 1px solid var(--border);
      padding: 10px 18px; display: flex; justify-content: space-between; align-items: center;
      gap: 12px;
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
      position: relative; background: #0f172a; min-height: 520px;
      display: flex; align-items: center; justify-content: center;
      padding: 18px;
    }}
    .scene {{ display: none; width: 100%; }}
    .scene.active {{ display: block; }}
    .scene.anim {{ animation: fadeIn 0.25s ease; }}
    @keyframes fadeIn {{
      from {{ opacity: 0; transform: translateY(6px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}

    /* Scene 1: Realistic WeCom Alert Card */
    .wecom-stage {{
      display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 24px;
      align-items: center; padding: 18px 24px; min-height: 480px;
      background: radial-gradient(circle at 75% 40%, rgba(59, 130, 246, 0.15), transparent 50%);
      border-radius: 12px;
    }}
    .wecom-phone {{
      background: #ededed; color: #111827; border-radius: 18px;
      overflow: hidden; box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
      border: 4px solid #1e293b; max-width: 470px; margin: 0 auto; width: 100%;
    }}
    .wc-top {{
      background: #2f7cf6; color: #fff; padding: 12px 16px;
      display: flex; justify-content: space-between; align-items: center; font-size: 13px; font-weight: 700;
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
      cursor: pointer; display: flex; justify-content: center; align-items: center; gap: 6px;
      box-shadow: 0 0 0 0 rgba(37, 99, 235, 0.7);
      animation: pulseBtn 1.8s infinite;
    }}
    .wc-cta:hover {{ background: #1d4ed8; }}
    .wecom-note {{ padding: 10px 8px; }}
    .wecom-pill {{
      display: inline-block; font-size: 12px; font-weight: 700; color: #6ee7b7;
      background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.35);
      padding: 4px 11px; border-radius: 999px; margin-bottom: 12px;
    }}
    .wecom-note h2 {{ margin: 0 0 12px; font-size: 26px; line-height: 1.3; }}
    .wecom-note p {{ margin: 0 0 16px; font-size: 14.5px; color: #cbd5e1; line-height: 1.7; }}
    .mini-stat {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .ms {{
      background: rgba(255,255,255,0.06); border: 1px solid var(--border);
      border-radius: 10px; padding: 9px 13px; font-size: 12.5px; color: #e2e8f0;
    }}
    .ms b {{ color: #60a5fa; }}

    /* Real UI Shot Frame with Interactive Hotspots */
    .ui-stage {{
      position: relative; border-radius: 12px; overflow: hidden;
      border: 1px solid rgba(255,255,255,0.14); background: #fff; line-height: 0;
      max-width: 1040px; margin: 0 auto;
    }}
    .ui-stage img {{ width: 100%; height: auto; display: block; }}

    /* Pulsing interactive hotspot directly on the real button */
    .hotspot {{
      position: absolute; transform: translate(-50%, -50%);
      border: 2px solid #fff; background: #2563eb; color: #fff;
      border-radius: 999px; padding: 7px 14px; font-size: 12.5px; font-weight: 800;
      cursor: pointer; white-space: nowrap; line-height: 1.2;
      box-shadow: 0 6px 20px rgba(37, 99, 235, 0.55);
      animation: pulseBtn 1.8s infinite; z-index: 5;
      transition: transform 0.15s;
    }}
    .hotspot:hover {{ transform: translate(-50%, -50%) scale(1.06); }}
    .hotspot.green {{ background: #059669; box-shadow: 0 6px 20px rgba(5, 150, 105, 0.55); animation: pulseGreen 1.8s infinite; }}
    .hotspot.red {{ background: #dc2626; box-shadow: 0 6px 20px rgba(220, 38, 38, 0.55); }}

    .spot-ring {{
      position: absolute; border: 2.5px solid #ef4444; border-radius: 10px;
      background: rgba(239, 68, 68, 0.06); pointer-events: none;
      box-shadow: 0 0 0 9999px rgba(15, 23, 42, 0.28);
    }}
    .spot-ring.blue {{
      border-color: #3b82f6; background: rgba(59, 130, 246, 0.05);
      box-shadow: 0 0 0 9999px rgba(15, 23, 42, 0.22);
    }}

    @keyframes pulseBtn {{
      0% {{ box-shadow: 0 0 0 0 rgba(59, 130, 246, 0.7); }}
      70% {{ box-shadow: 0 0 0 14px rgba(59, 130, 246, 0); }}
      100% {{ box-shadow: 0 0 0 0 rgba(59, 130, 246, 0); }}
    }}
    @keyframes pulseGreen {{
      0% {{ box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }}
      70% {{ box-shadow: 0 0 0 14px rgba(16, 185, 129, 0); }}
      100% {{ box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }}
    }}

    /* Scene 4 branch banner */
    .fp-banner {{
      display: none; margin-top: 12px; padding: 12px 16px; border-radius: 12px;
      background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.4);
      color: #a7f3d0; font-size: 13.5px; align-items: center; justify-content: space-between; gap: 12px;
    }}
    .fp-banner.show {{ display: flex; }}

    /* Caption footer inside stage */
    .stage-foot {{
      background: var(--panel-2); border-top: 1px solid var(--border);
      padding: 14px 20px; display: flex; justify-content: space-between; align-items: center;
      flex-wrap: wrap; gap: 12px;
    }}
    .caption {{ font-size: 14.5px; font-weight: 600; color: #f1f5f9; }}
    .caption b {{ color: #6ee7b7; }}
    .foot-nav {{ display: flex; gap: 8px; }}

    /* Backstage 4 supporting modules */
    .backstage {{ margin-top: 30px; }}
    .bs-head {{
      display: flex; justify-content: space-between; align-items: baseline;
      margin-bottom: 12px; flex-wrap: wrap; gap: 8px;
    }}
    .bs-head h2 {{ margin: 0; font-size: 16.5px; color: #e2e8f0; }}
    .bs-head span {{ font-size: 12.5px; color: var(--muted); }}
    .bs-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }}
    .bs-card {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 14px;
      padding: 14px 16px; cursor: pointer; transition: all 0.18s; text-align: left; color: inherit;
    }}
    .bs-card:hover {{ border-color: var(--blue); transform: translateY(-2px); background: var(--panel-2); }}
    .bs-tag {{
      display: inline-block; font-size: 11px; font-weight: 700; color: #60a5fa;
      background: rgba(59, 130, 246, 0.15); padding: 2px 8px; border-radius: 999px; margin-bottom: 8px;
    }}
    .bs-card strong {{ display: block; font-size: 14.5px; color: #fff; margin-bottom: 4px; }}
    .bs-card p {{ margin: 0; font-size: 12.4px; color: var(--muted); line-height: 1.5; }}
    .bs-view {{ display: block; margin-top: 8px; font-size: 11.5px; color: #6ee7b7; font-weight: 600; }}

    /* Modal for viewing backstage UI screens */
    .modal {{
      position: fixed; inset: 0; z-index: 100; background: rgba(2, 6, 23, 0.86);
      display: none; align-items: center; justify-content: center; padding: 20px;
    }}
    .modal.open {{ display: flex; }}
    .modal-box {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 16px;
      max-width: 1040px; width: 100%; overflow: hidden; box-shadow: 0 24px 60px rgba(0,0,0,0.6);
    }}
    .modal-top {{
      padding: 12px 18px; display: flex; justify-content: space-between; align-items: center;
      border-bottom: 1px solid var(--border);
    }}
    .modal-top strong {{ font-size: 14.5px; }}
    .modal-x {{
      background: transparent; border: 1px solid var(--border); color: #cbd5e1;
      border-radius: 8px; padding: 4px 10px; cursor: pointer; font-size: 13px;
    }}
    .modal-img {{ width: 100%; height: auto; display: block; background: #fff; }}

    @media (max-width: 860px) {{
      .timeline, .wecom-stage, .bs-grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hdr">
      <div class="hdr-l">
        <h1>Quality AI Copilot · 跟着一条真实异常走完 20 分钟</h1>
        <p>直接点画面里的蓝色按钮，亲手走完「群告警 → 看红灯 → 30 秒查原因 → 现场核查 → 一键出 8D」</p>
      </div>
      <div class="hdr-r">
        <button class="btn primary" id="autoBtn" type="button" onclick="toggleAuto()">▶ 自动演一遍</button>
      </div>
    </header>

    <!-- 5-Step Timeline -->
    <nav class="timeline" aria-label="故事时间线">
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

    <!-- Interactive Theater -->
    <section class="stage-shell">
      <div class="stage-bar">
        <div class="dots"><i></i><i></i><i></i></div>
        <span class="stage-title" id="stageTitle">08:00 · 企微值班群收到早班巡检告警卡片</span>
        <span class="stage-hint" id="stageHint">请点击卡片里的按钮进入下一步</span>
      </div>

      <div class="stage-body">
        <!-- SCENE 0: WeCom Alert Card -->
        <div class="scene active" data-s="0">
          <div class="wecom-stage">
            <div class="wecom-phone">
              <div class="wc-top">
                <span>早班质量预警值班群（18）</span>
                <span>08:00</span>
              </div>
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
              <span class="wecom-pill">起点 · 无人值守自动巡检</span>
              <h2>产线平稳不刷屏，<br />有苗头才往群里喊人</h2>
              <p>每天早 8 点系统自动扫描全车间 125 台次。今天这台 <strong>G02022474</strong> 抽检报表全写着“合格”，但波动已放大 2.3 倍，系统提前发红灯到工作群。</p>
              <div class="mini-stat">
                <div class="ms">平稳日：<b>安静跳过不发消息</b></div>
                <div class="ms">风险日：<b>企微 / 钉钉 / 飞书直推</b></div>
              </div>
            </div>
          </div>
        </div>

        <!-- SCENE 1: Workbench Focused Spotlight -->
        <div class="scene" data-s="1">
          <div class="ui-stage">
            <img src="{u_wb_focus}" alt="预测预警工作台聚焦" />
            <!-- Spotlight box around Row 1 G02022474 -->
            <div class="spot-ring" style="left:1.5%; top:46.5%; width:97%; height:22%;"></div>
            <button class="hotspot" style="left:90%; top:52%;" type="button" onclick="go(2)">点这里：AI 排查 →</button>
          </div>
        </div>

        <!-- SCENE 2: Smart Analysis 30s Comparison Report -->
        <div class="scene" data-s="2">
          <div class="ui-stage">
            <img src="{u_rep_focus}" alt="30 秒单机排查报告" />
            <div class="spot-ring blue" style="left:2.5%; top:50%; width:95%; height:48%;"></div>
            <button class="hotspot green" style="left:82%; top:90%;" type="button" onclick="go(3)">去现场复测完，点「现场核查」→</button>
          </div>
        </div>

        <!-- SCENE 3: Interactive Feedback Modal with Dual Branching -->
        <div class="scene" data-s="3">
          <div class="ui-stage">
            <img src="{u_modal_focus}" alt="现场核查交互弹窗" />
            <button class="hotspot green" style="left:41%; top:40%;" type="button" onclick="showFalsePositive()">试试分支 A：标为误报</button>
            <button class="hotspot" style="left:65%; top:76%;" type="button" onclick="go(4)">走分支 B：确认真异常 → 生成 8D 初稿</button>
          </div>
          <div class="fp-banner" id="fpBanner">
            <span>✅ <strong>分支 A 效果：</strong>已自动写入「长期记忆」并通知全组，该机台 <strong>48 小时内不再重复告警</strong>！</span>
            <button class="btn" type="button" onclick="openBackstage('mem')">看写入后的长期记忆界面</button>
          </div>
        </div>

        <!-- SCENE 4: 1-Click Generated 8D Report -->
        <div class="scene" data-s="4">
          <div class="ui-stage">
            <img src="{u_8d_focus}" alt="一键生成 8D 异常报告初稿" />
            <div class="spot-ring blue" style="left:2.5%; top:24%; width:95%; height:72%;"></div>
            <button class="hotspot green" style="left:82%; top:11%;" type="button" onclick="go(0)">闭环完成 · 重新演一遍 ↻</button>
          </div>
        </div>
      </div>

      <div class="stage-foot">
        <div class="caption" id="stageCaption"><b>08:00</b> 自动巡检发现 G02022474 波动放大 2.3 倍，自动推送告警卡片到企微群。</div>
        <div class="foot-nav">
          <button class="btn" type="button" onclick="step(-1)">← 上一步</button>
          <button class="btn primary" type="button" onclick="step(1)">下一步 →</button>
        </div>
      </div>
    </section>

    <!-- Backstage: 4 Supporting Modules -->
    <section class="backstage">
      <div class="bs-head">
        <h2>刚才这 20 分钟，背后是这 4 个模块在自动配合</h2>
        <span>点击任意卡片查看真实系统界面</span>
      </div>
      <div class="bs-grid">
        <button class="bs-card" type="button" onclick="openBackstage('kb')">
          <span class="bs-tag">为什么懂厂内排查步骤？</span>
          <strong>知识库</strong>
          <p>提前上传厂内 SOP 与历史案例（支持 PDF 表格/扫描件），分析时自动检索引用。</p>
          <span class="bs-view">查看知识库界面 →</span>
        </button>
        <button class="bs-card" type="button" onclick="openBackstage('skl')">
          <span class="bs-tag">为什么报告格式统一？</span>
          <strong>技能库</strong>
          <p>内置 4 套标准排查与简报模板，可随时复制改造或一句话新建。</p>
          <span class="bs-view">查看技能库界面 →</span>
        </button>
        <button class="bs-card" type="button" onclick="openBackstage('mem')">
          <span class="bs-tag">为什么误报不再反复烦人？</span>
          <strong>长期记忆</strong>
          <p>现场核查结论自动沉淀共享，标误报后 48 小时自动降噪，换班不丢经验。</p>
          <span class="bs-view">查看长期记忆界面 →</span>
        </button>
        <button class="bs-card" type="button" onclick="openBackstage('rsk')">
          <span class="bs-tag">怎么防漏跟 &amp; 管权限？</span>
          <strong>风险事件 &amp; 用户审计</strong>
          <p>所有异常自动去重入台账跟踪；4 级角色分权、内网只读、全量审计日志。</p>
          <span class="bs-view">查看风险事件界面 →</span>
        </button>
      </div>
    </section>
  </div>

  <!-- Backstage Modal -->
  <div class="modal" id="bsModal" onclick="if(event.target===this) closeModal()">
    <div class="modal-box">
      <div class="modal-top">
        <strong id="bsModalTitle">界面预览</strong>
        <button class="modal-x" type="button" onclick="closeModal()">关闭 (Esc)</button>
      </div>
      <img class="modal-img" id="bsModalImg" src="" alt="" />
    </div>
  </div>

  <script>
    const META = [
      {{
        title: '08:00 · 企微值班群收到早班巡检告警卡片',
        hint: '点卡片里的蓝色按钮进入系统',
        cap: '<b>08:00</b> 自动巡检发现 G02022474 波动放大 2.3 倍，主动推送告警卡片到企微群。'
      }},
      {{
        title: '08:02 · ML 预测预警榜（顶部看成效，第一行红灯置顶）',
        hint: '点红灯行右侧的「AI 排查」按钮',
        cap: '<b>08:02</b> 红灯机台排第一，直接标出“余量 4.8% / 波动 2.3 倍”，点「AI 排查」查原因。'
      }},
      {{
        title: '08:03 · 智能分析 30 秒生成单机对比报告',
        hint: '看完对比表，去现场复测后点「现场核查」',
        cap: '<b>08:03</b> 自动拉出同款 3 台机实测对比——另 2 台平稳，排除原材料，锁定单机检查。'
      }},
      {{
        title: '08:18 · 现场核查弹窗（试试点击两个分支）',
        hint: '可分别点击「标为误报」或「确认真异常」',
        cap: '<b>08:18</b> 复测回来点一下：标误报 48h 免打扰；确认真异常，顺手一键出 8D 初稿。'
      }},
      {{
        title: '08:20 · 自动生成标准 8D 异常报告初稿（D1–D5）',
        hint: '可直接导出 Markdown 或打印 PDF 流转',
        cap: '<b>08:20</b> 自动结合对比数据、核查备注与厂内 SOP 生成 D1–D5 规范初稿，整个闭环完成。'
      }}
    ];

    const BS_IMGS = {{
      kb: {{ title: '知识库 · 已上传厂内 SOP 与历史复盘（PDF/Word 自动解析）', src: '{u_kb}' }},
      skl: {{ title: '技能库 · 内置 4 套标准分析模板，支持复制改造与新建', src: '{u_skl}' }},
      mem: {{ title: '长期记忆 · 现场核查自动回流共享，标误报 48 小时降噪', src: '{u_mem}' }},
      rsk: {{ title: '风险事件台账 · 自动归集去重、状态流转与一键接力追查', src: '{u_rsk}' }}
    }};

    let cur = 0;
    let timer = null;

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

    function showFalsePositive() {{
      document.getElementById('fpBanner').classList.add('show');
    }}

    function toggleAuto() {{
      const btn = document.getElementById('autoBtn');
      if (timer) {{
        clearInterval(timer);
        timer = null;
        btn.textContent = '▶ 自动演一遍';
        btn.classList.remove('playing');
        return;
      }}
      btn.textContent = '■ 停止自动播放';
      btn.classList.add('playing');
      go(0);
      timer = setInterval(() => {{
        if (cur === META.length - 1) {{
          toggleAuto();
          return;
        }}
        go(cur + 1);
      }}, 3800);
    }}

    function openBackstage(key) {{
      const item = BS_IMGS[key];
      if (!item) return;
      document.getElementById('bsModalTitle').textContent = item.title;
      document.getElementById('bsModalImg').src = item.src;
      document.getElementById('bsModal').classList.add('open');
    }}
    function closeModal() {{ document.getElementById('bsModal').classList.remove('open'); }}

    document.addEventListener('keydown', (e) => {{
      if (e.key === 'Escape') closeModal();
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
