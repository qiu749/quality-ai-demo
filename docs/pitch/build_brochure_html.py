"""生成自带真实系统界面截图（离线内嵌高清图 + 点击放大灯箱 + A4 PDF 打印样式）的
《产线 AI 质量助理 · 产品推介与详细功能说明书（运营通俗实景版）》HTML。
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "screenshots"
OUT_HTML = HERE / "quality-ai-copilot-brochure.html"


def img_data_uri(filename: str, max_width: int = 1360, quality: int = 86) -> str:
    src = SHOTS / filename
    with Image.open(src) as im:
        im = im.convert("RGB")
        if im.width > max_width:
            new_h = int(im.height * (max_width / im.width))
            im = im.resize((max_width, new_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def shot_frame(uri: str, bar_title: str, caption_pills: list[tuple[str, str]], *, large: bool = False) -> str:
    pills_html = "".join(
        f'<div class="anno-pill"><span class="anno-idx">{idx}</span><span>{txt}</span></div>'
        for idx, txt in caption_pills
    )
    cls = "ui-frame ui-frame-lg" if large else "ui-frame"
    return f"""
      <div class="{cls}">
        <div class="ui-chrome">
          <div class="ui-dots"><i></i><i></i><i></i></div>
          <span class="ui-url">{bar_title}</span>
          <span class="ui-zoom-hint no-print">点击图片可放大查看</span>
        </div>
        <div class="ui-img-wrap">
          <img src="{uri}" alt="{bar_title}" class="ui-shot" onclick="openLightbox(this.src, this.alt)" />
        </div>
        <div class="anno-bar">{pills_html}</div>
      </div>
    """


def build_html() -> Path:
    u_wb = img_data_uri("01_workbench.png", max_width=1440, quality=88)
    u_rep = img_data_uri("02_report.png", max_width=1440, quality=88)
    u_sch = img_data_uri("03_schedules.png", max_width=1280, quality=85)
    u_rsk = img_data_uri("04_risks.png", max_width=1280, quality=85)
    u_kb = img_data_uri("05_knowledge.png", max_width=1280, quality=85)
    u_mem = img_data_uri("06_memories.png", max_width=1280, quality=85)
    u_skl = img_data_uri("07_skills.png", max_width=1280, quality=85)

    frame_wb = shot_frame(
        u_wb,
        "实景界面 · 顶栏「预测预警工作台」（实时监控 125 台次设备）",
        [
            ("①", "顶部「效果账本」：近 7/30 天核查次数、真问题有效率、自动巡检省算力次数一目了然"),
            ("②", "红灯自动置顶：快跌破合格线的 1 号机器（77.8 分）排第一，标清“波动放大 2.3 倍 / 几天触限”"),
            ("③", "右侧 3 个快捷按钮：「AI 排查」30 秒查原因、「现场核查」标真假、「生成 8D 初稿」5 分钟成稿"),
        ],
        large=True,
    )

    frame_rep = shot_frame(
        u_rep,
        "实景界面 · 首页「智能分析」30 秒自动生成的单机排查报告",
        [
            ("①", "顶部 6 张核心数字卡：最关键的实测值、下一次预测值、合格底线一眼看清"),
            ("②", "蓝框「核心定性」：直接说清是单台机器变差，还是整批原材料问题"),
            ("③", "自动拉出同款产品 3 台机对比表 + 排查动作清单，支持一键导出 Word / 打印 PDF"),
        ],
        large=True,
    )

    frame_sch = shot_frame(
        u_sch,
        "实景界面 · 左侧菜单「自动巡检」",
        [
            ("①", "可设每天早 8 点、每周一等定时排班，自动扫描全车间"),
            ("②", "开启「雷达触发」：产线平稳安静跳过，有高风险才往企微/钉钉群喊人"),
        ],
    )

    frame_rsk = shot_frame(
        u_rsk,
        "实景界面 · 左侧菜单「风险事件」跟踪台账",
        [
            ("①", "自动汇集所有巡检与分析出的异常，相同问题自动合并计数不刷屏"),
            ("②", "清晰标明「待确认 / 跟进中 / 已关闭」，每条可点开继续追查"),
        ],
    )

    frame_kb = shot_frame(
        u_kb,
        "实景界面 · 左侧菜单「知识库」",
        [
            ("①", "直接上传公司现成 PDF（含表格和扫描图）、Word 与历史案例"),
            ("②", "按车间场景分类隔离，AI 给建议时自动引用咱们自己的规范"),
        ],
    )

    frame_skl = shot_frame(
        u_skl,
        "实景界面 · 左侧菜单「技能库」",
        [
            ("①", "已内置 4 套开箱即用的标准分析模板（设备对比、良率排查、交接班简报等）"),
            ("②", "点右上角「创建技能」一句话生成新模板，全团队对齐同一高标准"),
        ],
    )

    frame_mem = shot_frame(
        u_mem,
        "实景界面 · 左侧菜单「长期记忆」",
        [
            ("①", "现场核查标完「误报 / 真异常」自动沉淀进团队共享经验库"),
            ("②", "标为误报的机器 48 小时内自动免打扰，换班也不丢老师傅经验"),
        ],
    )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>产线 AI 质量助理 · 实景产品推介与详细功能说明书（运营通俗版）</title>
  <style>
    :root {{
      --navy: #0f2942;
      --navy-2: #163a5f;
      --blue: #2563eb;
      --blue-soft: #eff6ff;
      --green: #0f766e;
      --green-soft: #ecfdf5;
      --amber: #b45309;
      --amber-soft: #fffbeb;
      --red: #dc2626;
      --red-soft: #fef2f2;
      --ink: #1e293b;
      --muted: #64748b;
      --line: #e2e8f0;
      --bg: #f8fafc;
      --card: #ffffff;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0;
      padding: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
      line-height: 1.72;
      -webkit-font-smoothing: antialiased;
    }}
    .topbar {{
      position: sticky;
      top: 0;
      z-index: 40;
      background: rgba(15, 41, 66, 0.96);
      backdrop-filter: blur(8px);
      color: #fff;
      border-bottom: 1px solid rgba(255, 255, 255, 0.1);
    }}
    .topbar-inner {{
      max-width: 1120px;
      margin: 0 auto;
      padding: 12px 24px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
    }}
    .brand {{ display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 15px; }}
    .brand-dot {{
      width: 28px; height: 28px; border-radius: 8px;
      background: linear-gradient(135deg, #38bdf8, #10b981);
      display: grid; place-items: center; font-weight: 800; font-size: 13px; color: #fff;
    }}
    .nav {{ display: flex; gap: 16px; font-size: 13px; }}
    .nav a {{ color: rgba(255, 255, 255, 0.85); text-decoration: none; }}
    .nav a:hover {{ color: #fff; }}
    .print-btn {{
      border: 1px solid rgba(255, 255, 255, 0.3);
      background: rgba(255, 255, 255, 0.14);
      color: #fff;
      border-radius: 999px;
      padding: 6px 14px;
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
    }}
    .print-btn:hover {{ background: rgba(255, 255, 255, 0.24); }}

    .hero {{
      background:
        radial-gradient(circle at 86% 20%, rgba(56, 189, 248, 0.25), transparent 38%),
        radial-gradient(circle at 12% 85%, rgba(16, 185, 129, 0.2), transparent 36%),
        linear-gradient(135deg, #0b1f33 0%, #153a60 55%, #1d4ed8 100%);
      color: #fff;
      padding: 50px 24px 44px;
    }}
    .hero-inner {{ max-width: 1120px; margin: 0 auto; }}
    .pill-hero {{
      display: inline-block;
      padding: 4px 13px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.15);
      border: 1px solid rgba(255, 255, 255, 0.25);
      font-size: 12.5px;
      font-weight: 600;
      margin-bottom: 14px;
    }}
    .hero h1 {{ margin: 0 0 14px; font-size: 35px; line-height: 1.24; max-width: 880px; }}
    .hero-analogy {{
      background: rgba(255, 255, 255, 0.11);
      border-left: 4px solid #6ee7b7;
      border-radius: 0 12px 12px 0;
      padding: 13px 18px;
      font-size: 15px;
      color: rgba(255, 255, 255, 0.94);
      max-width: 880px;
      margin: 0 0 24px;
    }}
    .hero-kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }}
    .hk {{
      background: rgba(255, 255, 255, 0.1);
      border: 1px solid rgba(255, 255, 255, 0.18);
      border-radius: 12px;
      padding: 15px 16px;
    }}
    .hk strong {{ display: block; font-size: 26px; font-weight: 800; line-height: 1.2; color: #7dd3fc; }}
    .hk.g strong {{ color: #6ee7b7; }}
    .hk span {{ display: block; margin-top: 5px; font-size: 12.5px; color: rgba(255, 255, 255, 0.88); }}

    main {{ max-width: 1120px; margin: 0 auto; padding: 34px 24px 68px; }}
    section {{ margin-bottom: 46px; }}
    .part-divider {{
      display: flex;
      align-items: center;
      gap: 14px;
      margin: 44px 0 26px;
    }}
    .part-badge {{
      padding: 5px 14px;
      border-radius: 999px;
      background: var(--navy);
      color: #fff;
      font-size: 12.5px;
      font-weight: 700;
      white-space: nowrap;
    }}
    .part-line {{ height: 2px; flex: 1; background: linear-gradient(90deg, var(--navy), transparent); opacity: 0.18; }}
    .kicker {{ font-size: 12.5px; font-weight: 700; color: var(--blue); margin-bottom: 4px; }}
    .title {{ margin: 0 0 8px; font-size: 24px; font-weight: 800; color: var(--navy); }}
    .desc {{ margin: 0 0 20px; font-size: 14.5px; color: var(--muted); max-width: 860px; }}

    .g4 {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }}
    .g3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }}
    .g2 {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 18px; }}

    .card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 20px;
      box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
    }}
    .pain-card {{ border-top: 4px solid var(--red); }}
    .card h3 {{ margin: 0 0 8px; font-size: 16px; color: var(--navy); }}
    .card p {{ margin: 0; font-size: 13.5px; color: var(--muted); }}

    .badge {{
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 700;
    }}
    .b-blue {{ background: var(--blue-soft); color: var(--blue); }}
    .b-green {{ background: var(--green-soft); color: var(--green); }}
    .b-amber {{ background: var(--amber-soft); color: var(--amber); }}
    .b-navy {{ background: #e8eef6; color: var(--navy); }}

    /* Real UI Browser Frame */
    .ui-frame {{
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 12px;
      overflow: hidden;
      box-shadow: 0 10px 28px rgba(15, 41, 66, 0.09);
      margin-top: 10px;
    }}
    .ui-frame-lg {{
      margin-top: 14px;
      border-color: #94a3b8;
      box-shadow: 0 14px 36px rgba(15, 41, 66, 0.12);
    }}
    .ui-chrome {{
      background: #f1f5f9;
      border-bottom: 1px solid #e2e8f0;
      padding: 7px 12px;
      display: flex;
      align-items: center;
      gap: 10px;
      font-size: 11.5px;
      color: #475569;
    }}
    .ui-dots {{ display: flex; gap: 5px; }}
    .ui-dots i {{
      width: 9px; height: 9px; border-radius: 50%; display: block;
    }}
    .ui-dots i:nth-child(1) {{ background: #f87171; }}
    .ui-dots i:nth-child(2) {{ background: #fbbf24; }}
    .ui-dots i:nth-child(3) {{ background: #34d399; }}
    .ui-url {{
      font-weight: 600;
      color: var(--navy);
      flex: 1;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
    .ui-zoom-hint {{
      font-size: 11px;
      color: var(--blue);
      background: #dbeafe;
      padding: 1px 8px;
      border-radius: 999px;
      font-weight: 600;
    }}
    .ui-img-wrap {{
      background: #f8fafc;
      line-height: 0;
    }}
    .ui-shot {{
      width: 100%;
      height: auto;
      display: block;
      cursor: zoom-in;
      transition: opacity 0.15s ease;
    }}
    .ui-shot:hover {{ opacity: 0.96; }}
    .anno-bar {{
      background: #f8fafc;
      border-top: 1px solid #e2e8f0;
      padding: 10px 14px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}
    .anno-pill {{
      display: flex;
      align-items: flex-start;
      gap: 8px;
      font-size: 12.4px;
      line-height: 1.5;
      color: var(--ink);
    }}
    .anno-idx {{
      color: var(--blue);
      font-weight: 800;
      flex-shrink: 0;
    }}

    /* Featured full-width module block */
    .mod-featured {{
      background: #fff;
      border: 1px solid #cbd5e1;
      border-radius: 16px;
      padding: 22px 24px;
      margin-bottom: 20px;
      box-shadow: 0 4px 16px rgba(15, 23, 42, 0.04);
    }}
    .mod-feat-top {{
      display: grid;
      grid-template-columns: 1fr 1.15fr;
      gap: 20px;
      align-items: start;
      margin-bottom: 14px;
    }}

    /* Standard module card with embedded screenshot */
    .mod-card {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 20px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}
    .mod-head {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 10px;
      padding-bottom: 10px;
      border-bottom: 1px solid var(--line);
    }}
    .mod-num {{ font-size: 11.5px; font-weight: 800; color: var(--blue); letter-spacing: 0.04em; }}
    .mod-head h3 {{ margin: 2px 0 0; font-size: 17px; color: var(--navy); }}
    .mod-oneliner {{
      margin: 0;
      font-size: 13.5px;
      color: var(--navy);
      font-weight: 600;
      background: var(--bg);
      padding: 8px 12px;
      border-radius: 8px;
      border-left: 3px solid var(--blue);
    }}
    .mod-list {{ margin: 0; padding-left: 18px; font-size: 13px; color: var(--ink); }}
    .mod-list li {{ margin-bottom: 5px; }}
    .mod-foot {{
      margin-top: auto;
      padding-top: 8px;
      border-top: 1px dashed var(--line);
      font-size: 12px;
      color: var(--muted);
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .mod-foot b {{ color: var(--green); }}

    /* Proof */
    .proof-num {{ font-size: 32px; font-weight: 800; color: var(--navy); line-height: 1.15; margin: 6px 0; }}
    .proof-sub {{ font-size: 12.8px; color: var(--muted); margin-bottom: 10px; }}
    .p-bar {{ height: 8px; background: #e2e8f0; border-radius: 999px; overflow: hidden; margin-bottom: 10px; }}
    .p-fill {{ height: 100%; background: linear-gradient(90deg, #2563eb, #10b981); border-radius: 999px; }}

    /* Security grid inside Module 8 */
    .sec-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 10px;
      margin-top: 8px;
    }}
    .sec-tile {{
      background: #f8fafc;
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 12px 14px;
    }}
    .sec-tile strong {{ display: block; font-size: 13px; color: var(--navy); margin-bottom: 3px; }}
    .sec-tile span {{ font-size: 12px; color: var(--muted); }}

    /* Table */
    table.tbl {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
      background: #fff;
      border-radius: 12px;
      overflow: hidden;
      border: 1px solid var(--line);
    }}
    table.tbl th, table.tbl td {{
      padding: 10px 13px;
      border-bottom: 1px solid var(--line);
      text-align: left;
      vertical-align: top;
    }}
    table.tbl th {{ background: #f1f5f9; color: var(--navy); font-weight: 700; white-space: nowrap; }}
    table.tbl tbody tr:last-child td {{ border-bottom: none; }}
    table.tbl tbody tr:nth-child(even) {{ background: #fafcff; }}
    .win {{ color: var(--green); font-weight: 700; }}

    /* Pilot steps */
    .steps {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }}
    .step {{ background: #fff; border: 1px solid var(--line); border-radius: 14px; padding: 18px; }}
    .step-day {{
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      background: var(--navy);
      color: #fff;
      font-size: 12px;
      font-weight: 700;
      margin-bottom: 10px;
    }}
    .step h4 {{ margin: 0 0 6px; font-size: 15px; color: var(--navy); }}
    .step p {{ margin: 0; font-size: 13px; color: var(--muted); }}

    .cta {{
      background: linear-gradient(135deg, #0f2942, #1d4ed8);
      color: #fff;
      border-radius: 16px;
      padding: 28px 32px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 16px;
    }}
    .cta h2 {{ margin: 0 0 6px; font-size: 21px; }}
    .cta p {{ margin: 0; font-size: 13.8px; color: rgba(255, 255, 255, 0.9); }}
    .cta-badges {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    .cta-b {{ padding: 6px 13px; border-radius: 999px; background: rgba(255, 255, 255, 0.16); font-size: 12px; font-weight: 600; }}

    /* Lightbox */
    .lb-mask {{
      position: fixed; inset: 0; z-index: 100;
      background: rgba(15, 23, 42, 0.86);
      display: none; align-items: center; justify-content: center;
      padding: 24px; cursor: zoom-out;
    }}
    .lb-mask.open {{ display: flex; }}
    .lb-box {{ max-width: 94vw; max-height: 92vh; text-align: center; }}
    .lb-box img {{
      max-width: 94vw; max-height: 84vh;
      border-radius: 10px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
      background: #fff;
    }}
    .lb-cap {{ color: #e2e8f0; font-size: 13px; margin-top: 10px; }}

    @media (max-width: 900px) {{
      .hero-kpis, .g4, .g3, .g2, .mod-feat-top, .steps, .sec-grid {{ grid-template-columns: 1fr; }}
      .nav {{ display: none; }}
      .hero h1 {{ font-size: 26px; }}
    }}
    @media print {{
      body {{ background: #fff; }}
      .topbar, .no-print, .lb-mask {{ display: none !important; }}
      .hero, .cta, .hk, .badge, .part-badge, .step-day, .mod-oneliner, .ui-chrome, .anno-bar {{
        -webkit-print-color-adjust: exact;
        print-color-adjust: exact;
      }}
      .card, .mod-card, .mod-featured, .step, .cta, .ui-frame {{ break-inside: avoid; page-break-inside: avoid; }}
    }}
  </style>
</head>
<body>
  <header class="topbar no-print">
    <div class="topbar-inner">
      <div class="brand">
        <span class="brand-dot">AI</span>
        <span>产线 AI 质量助理 · 实景功能说明书</span>
      </div>
      <nav class="nav">
        <a href="#why">为什么要上</a>
        <a href="#workbench-live">核心主界面实景</a>
        <a href="#story">真实排查实景</a>
        <a href="#manual">8 大功能全览</a>
        <a href="#pilot">算账与两周试跑</a>
      </nav>
      <button class="print-btn" type="button" onclick="window.print()">打印 / 导出 PDF</button>
    </div>
  </header>

  <section class="hero">
    <div class="hero-inner">
      <div class="pill-hero">真实系统界面实拍 + 全功能说明书（运营通俗版） · 0 元硬件 · 零停产风险</div>
      <h1>不是画大饼，系统已经跑通真实数据：<br />看看工厂的「24 小时 AI 体检医生」长什么样</h1>
      <div class="hero-analogy">
        <strong>一秒听懂：</strong>
        就像人的血压还没到高血压标准，但连着三天往红线爬——普通体检单还写着“一切正常”，<strong>这套系统却能提前 1–3 天拉响警报</strong>，30 秒帮你查清“哪台机器快出残次品、是不是原材料问题、先查哪三步”，还顺手把异常报告初稿帮你写好。下方所有截图均来自<strong>已上线可演示的真实系统界面</strong>。
      </div>
      <div class="hero-kpis">
        <div class="hk g">
          <strong>提前 1–3 天</strong>
          <span>在还没做出残次品之前，提前拦住走下坡路的机器</span>
        </div>
        <div class="hk">
          <strong>省 70% 时间</strong>
          <span>查一次从 1 小时缩到 30 秒，写报告从 3 小时缩到 5 分钟</span>
        </div>
        <div class="hk g">
          <strong>约 9 成准度</strong>
          <span>已用 5,500 条真实历史记录验证，报 10 次约 9 次真偏低</span>
        </div>
        <div class="hk">
          <strong>8 大实景模块</strong>
          <span>全部开发完成，点开浏览器即可 5 分钟现场演示</span>
        </div>
      </div>
    </div>
  </section>

  <main>
    <!-- ==================== 上篇：为什么值得上 ==================== -->
    <div class="part-divider" id="why">
      <span class="part-badge">上篇 · 先看痛点与实绩（2 分钟看清为什么要上）</span>
      <span class="part-line"></span>
    </div>

    <section>
      <div class="kicker">01 · 解决什么经营痛点</div>
      <h2 class="title">现在工厂最花钱、最耗人力的 4 个现实问题</h2>
      <div class="g4">
        <div class="card pain-card">
          <h3>发烧 40 度才看病</h3>
          <p>只有真测出残次品才知道出事，那时一整批货往往已做完，只能返工甚至赔客户，损失很大。</p>
        </div>
        <div class="card pain-card">
          <h3>员工天天埋头做表格</h3>
          <p>早班翻报表 40 分钟、查一台异常机器导 Excel 1 小时、写事故总结熬半天，人效被严重消耗。</p>
        </div>
        <div class="card pain-card">
          <h3>老员工一走经验就断</h3>
          <p>哪台机器爱出毛病、刚保养完容易虚惊一场，全靠老员工记，一换班新人又要从头踩坑。</p>
        </div>
        <div class="card pain-card">
          <h3>怕系统难用且看不到回报</h3>
          <p>传统软件又难学又爱瞎报警，最后没人打开；领导也说不清投钱之后到底省了多少。</p>
        </div>
      </div>
    </section>

    <!-- 实测准度卡片 -->
    <section>
      <div class="kicker">02 · 已用公司 5,500 条真实记录做过“遮答案盲测”</div>
      <h2 class="title">不拿假数据充数：挡住后几天的真实结果让系统自己猜</h2>
      <div class="g3">
        <div class="card">
          <span class="badge b-green">主力预警 · 最拿手</span>
          <div class="proof-num">89.1%</div>
          <div class="proof-sub">核心工序一：报 10 次高风险警，约 9 次是真的偏低</div>
          <div class="p-bar"><div class="p-fill" style="width: 89.1%"></div></div>
          <p>已可直接作为每天盯产线的主力预警。</p>
        </div>
        <div class="card">
          <span class="badge b-blue">估数很准 · 看清余量</span>
          <div class="proof-num">91.2%</div>
          <div class="proof-sub">核心工序二：10 次里有 9 次预测非常接近真实结果</div>
          <div class="p-bar"><div class="p-fill" style="width: 91.2%"></div></div>
          <p>提前算清离底线还有多少安全空间，配下滑警报抓异常。</p>
        </div>
        <div class="card">
          <span class="badge b-amber">换新产品也排得准</span>
          <div class="proof-num">91 分</div>
          <div class="proof-sub">核心工序三：把最危险机器排最前的能力（满分 100）</div>
          <div class="p-bar"><div class="p-fill" style="width: 91%"></div></div>
          <p>哪怕刚换了 30% 以上新款式，照样能排准高风险。</p>
        </div>
      </div>
    </section>

    <!-- ==================== 下篇：带真实界面的 8 大功能说明书 ==================== -->
    <div class="part-divider" id="manual">
      <span class="part-badge">下篇 · 实景功能说明书（带你看真实系统里的全部 8 大界面）</span>
      <span class="part-line"></span>
    </div>

    <!-- 核心主打 1：模块 02 实时预测预警工作台 -->
    <section id="workbench-live">
      <div class="kicker">03 · 每天打开最多的主屏（模块 02 · 预测预警工作台）</div>
      <h2 class="title">一屏看清全车间 125 台次健康排名 + 管理层「效果账本」</h2>
      <p class="desc">不用翻几十页报表，打开这个界面，哪台机器快跌破合格底线、预计几天触红线、近 30 天拦截了多少真问题，全都明明白白摆在眼前（点击截图可高清放大）：</p>

      <article class="mod-featured">
        <div class="mod-feat-top">
          <div>
            <div class="mod-num">模块 02 · 顶栏入口「ML 预测预警」 · 核心主打</div>
            <h3 style="margin: 4px 0 8px; font-size: 19px; color: var(--navy)">实时机台风险预警榜 &amp; 预警闭环效果账本</h3>
            <p class="mod-oneliner">全车间机器的“健康红绿灯排行榜” + 给领导随时查账的“投入产出看板”。</p>
          </div>
          <ul class="mod-list">
            <li><strong>顶部「效果账本」（近 7/30 天）</strong>：直接统计现场核查几次、真问题比例、自动巡检省了多少次人工、自动更新是否开启。</li>
            <li><strong>红色高风险自动排第一</strong>：标出“安全余量仅剩 4.8%”“波动放大 2.3 倍”“预计 5.4 天触红线”，支持搜机台号/型号秒定位。</li>
            <li><strong>每行三大一键按钮</strong>：点「AI 排查」30 秒查原因；点「现场核查」标真假；真问题直接点「生成 8D 初稿」5 分钟自动写出规范异常报告初稿。</li>
          </ul>
        </div>
        {frame_wb}
      </article>
    </section>

    <!-- 核心主打 2：模块 01 智能分析 + 真实案例报告 -->
    <section id="story">
      <div class="kicker">04 · 真实案例实景（模块 01 · 首页「智能分析」对话助理）</div>
      <h2 class="title">在上面点一下「AI 排查」，30 秒自动生成这样一份排查报告</h2>
      <p class="desc">这台 1 号机器（G02022474）当时的抽检报表全写着“100% 合格”，但系统提前发现它波动放大 2.3 倍。点一下「AI 排查」，系统 30 秒自动拉出同款产品的另外 2 台机器做对比，直接证明不是原材料问题，在做出残次品前就提前防住：</p>

      <article class="mod-featured">
        <div class="mod-feat-top">
          <div>
            <div class="mod-num">模块 01 · 首页入口「智能分析」 · 全员可用</div>
            <h3 style="margin: 4px 0 8px; font-size: 19px; color: var(--navy)">像发微信一样提问，30 秒自动查数、对比、出定制报告</h3>
            <p class="mod-oneliner">替代过去人工导 Excel 折腾 1 小时，系统自动把结论、对比表和排查三步列出来。</p>
          </div>
          <ul class="mod-list">
            <li><strong>不限问法、按需排版</strong>：问单台机器出单机排查单，问整体出早班巡检简报，问异常出改善初稿，告别死板模板。</li>
            <li><strong>一眼看懂的 6 张数字卡</strong>：直接标出风险分、当前值、预测值与合格底线，业务和车间都能秒懂。</li>
            <li><strong>一键带走发群 / 汇报</strong>：报告顶部支持一键导出文档、直接打印存 PDF，也能接着追问“波及哪些批次”。</li>
          </ul>
        </div>
        {frame_rep}
      </article>
    </section>

    <!-- 模块 03–08 实景图解 -->
    <section>
      <div class="kicker">05 · 其余 6 大配套模块实景界面（让系统真正用起来、越用越省心）</div>
      <h2 class="title">从自动值班推送、异常台账，到企业知识库与权限审计，全部现成</h2>

      <div class="g2">
        <!-- Module 3 -->
        <article class="mod-card">
          <div class="mod-head">
            <div>
              <div class="mod-num">模块 03 · 左侧菜单「自动巡检」</div>
              <h3>定时自动体检 + 工作群消息推送</h3>
            </div>
            <span class="badge b-green">省心必备</span>
          </div>
          <p class="mod-oneliner">每天早 8 点自己巡检全车间：产线正常安静跳过，发现高风险才往企微/钉钉群喊人。</p>
          <ul class="mod-list">
            <li>支持按天/周/小时排班；开启「雷达触发」绝不无效刷屏。</li>
            <li>直连企业微信、钉钉、飞书群机器人，支持一键测试发送。</li>
          </ul>
          {frame_sch}
          <div class="mod-foot"><span>替代：每天早班 40 分钟人工翻系统</span><b>缩至 3 分钟看群提醒</b></div>
        </article>

        <!-- Module 4 -->
        <article class="mod-card">
          <div class="mod-head">
            <div>
              <div class="mod-num">模块 04 · 左侧菜单「风险事件」</div>
              <h3>异常问题统一跟踪台账</h3>
            </div>
            <span class="badge b-amber">闭环防漏</span>
          </div>
          <p class="mod-oneliner">自动把巡检和分析发现的风险汇成一张清单，相同问题自动合并计数，绝不漏跟。</p>
          <ul class="mod-list">
            <li>同一台机器连续多天偏低自动合并为 1 条，标注出现次数。</li>
            <li>支持「待确认 / 跟进中 / 已关闭」流转，点详情可一键接力深查。</li>
          </ul>
          {frame_rsk}
          <div class="mod-foot"><span>替代：手工填 Excel 异常跟踪表</span><b>零漏跟、责任到人</b></div>
        </article>

        <!-- Module 5 -->
        <article class="mod-card">
          <div class="mod-head">
            <div>
              <div class="mod-num">模块 05 · 左侧菜单「知识库」</div>
              <h3>公司专属规范与历史案例库</h3>
            </div>
            <span class="badge b-blue">按厂规干活</span>
          </div>
          <p class="mod-oneliner">把厂里现成的检验规范、作业手册、故障案例传进去，AI 给建议自动引用本厂规矩。</p>
          <ul class="mod-list">
            <li>支持 PDF（含表格和扫描件自动识字）、Word、文本一键上传。</li>
            <li>不同车间知识独立隔离，排查回答标明出处，不说外行套话。</li>
          </ul>
          {frame_kb}
          <div class="mod-foot"><span>替代：新人翻几十份文件夹找规范</span><b>秒级匹配本厂规程</b></div>
        </article>

        <!-- Module 6 -->
        <article class="mod-card">
          <div class="mod-head">
            <div>
              <div class="mod-num">模块 06 · 左侧菜单「技能库」</div>
              <h3>一键复用的标准分析套路</h3>
            </div>
            <span class="badge b-navy">标准固化</span>
          </div>
          <p class="mod-oneliner">把好用的分析方法和汇报格式做成标准模板，全团队一键套用，保证输出水平统一。</p>
          <ul class="mod-list">
            <li>内置多机台对比、良率五步排查、交接班简报等开箱即用技能。</li>
            <li>主管说一句话就能造新技能；敏感动作必须人工点批准才执行。</li>
          </ul>
          {frame_skl}
          <div class="mod-foot"><span>替代：每人报告写法五花八门</span><b>全员对齐统一高标准</b></div>
        </article>

        <!-- Module 7 -->
        <article class="mod-card">
          <div class="mod-head">
            <div>
              <div class="mod-num">模块 07 · 左侧菜单「长期记忆」</div>
              <h3>团队共享经验库与 48h 防骚扰</h3>
            </div>
            <span class="badge b-green">留住老师傅经验</span>
          </div>
          <p class="mod-oneliner">记住车间的特殊背景与核查结论，换班不丢经验；标过误报的机器两天内不再重复报警。</p>
          <ul class="mod-list">
            <li>现场核查点“误报/真异常”自动写进团队记忆，新人接班也能看到。</li>
            <li>区分「个人偏好」与「团队共享」，每条记忆随时可编辑或停用。</li>
          </ul>
          {frame_mem}
          <div class="mod-foot"><span>替代：口头交接班 + 微信群翻聊天记录</span><b>经验沉淀为公司资产</b></div>
        </article>

        <!-- Module 8 -->
        <article class="mod-card">
          <div class="mod-head">
            <div>
              <div class="mod-num">模块 08 · 左侧菜单「用户与审计」</div>
              <h3>4 级岗位分权与全量安全审计</h3>
            </div>
            <span class="badge b-navy">内网合规安心</span>
          </div>
          <p class="mod-oneliner">谁能看什么、谁能改什么、谁在什么时候点过什么，全都有规矩、全留痕、数据不出厂。</p>
          <div class="sec-grid">
            <div class="sec-tile">
              <strong>🛡️ 只看不改 · 零停产风险</strong>
              <span>只读现有质检数据，绝不改业务单据、绝不碰机器开关。</span>
            </div>
            <div class="sec-tile">
              <strong>👥 4 级岗位权限 + 车间隔离</strong>
              <span>只读 / 一线员工 / 主管 / 管理员分权，可限定只看负责车间。</span>
            </div>
            <div class="sec-tile">
              <strong>🔐 账号安全保护</strong>
              <span>首登强制改密、输错多次自动锁定、员工离职管理员一键踢下线。</span>
            </div>
            <div class="sec-tile">
              <strong>📋 全量审计日志 + 数据不出内网</strong>
              <span>登录、核查、改巡检、更新模型全部留痕，敏感条码自动隐藏。</span>
            </div>
          </div>
          <div class="mod-foot"><span>替代：多人共用密码、操作无追溯</span><b>符合企业内控与 IT 审计要求</b></div>
        </article>
      </div>
    </section>

    <!-- 角色分工 + 算账 + 两周试跑 -->
    <section id="pilot">
      <div class="kicker">06 · 各岗位怎么用 &amp; 算清投入产出</div>
      <h2 class="title">0 元买硬件、不停产：10 分钟上手，2 周看清真实账本</h2>

      <table class="tbl" style="margin-bottom: 18px">
        <thead>
          <tr>
            <th style="width: 145px">岗位角色</th>
            <th style="width: 190px">每天主要看哪个界面</th>
            <th>实际动作（一看就会）</th>
            <th style="width: 215px">最直接的好处</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td><strong>运营 / 管理层</strong></td>
            <td>效果账本、早班群简报</td>
            <td>每天 2 分钟看工作群摘要；每周打开预测页顶部「效果账本」看拦截率和提效。</td>
            <td class="win">随时掌控风险与投入产出</td>
          </tr>
          <tr>
            <td><strong>车间主管 / 班长</strong></td>
            <td>预测预警榜、智能分析</td>
            <td>看到红色高风险点一下「AI 排查」，照着对比表和 3 条建议派人点检。</td>
            <td class="win">提前拦住潜在报废，少救火</td>
          </tr>
          <tr>
            <td><strong>一线质量同事</strong></td>
            <td>现场核查、生成 8D 初稿</td>
            <td>复测后点「真异常/误报」；确认真异常点一键生成报告初稿改两句发单。</td>
            <td class="win">每天省 1–2 小时做表写文</td>
          </tr>
          <tr>
            <td><strong>IT / 管理员</strong></td>
            <td>用户与审计、重训计划</td>
            <td>开账号分权限、设好每周凌晨自动更新，系统几乎零日常维护。</td>
            <td class="win">只看不改零风险、内网好管</td>
          </tr>
        </tbody>
      </table>

      <table class="tbl" style="margin-bottom: 20px">
        <thead>
          <tr>
            <th>日常工作（按 1 个车间 4 名质量同事测算）</th>
            <th>现在耗时</th>
            <th>上线后</th>
            <th>经营价值</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td><strong>早班全车间巡查</strong></td>
            <td>40 分钟 / 天人工翻系统</td>
            <td class="win">3 分钟看工作群重点提醒</td>
            <td>每天省下大半小时</td>
          </tr>
          <tr>
            <td><strong>查一台异常机器原因</strong></td>
            <td>30–60 分钟导 Excel 对比</td>
            <td class="win">30 秒自动出对比表 + 排查步骤</td>
            <td>排查提速几十倍</td>
          </tr>
          <tr>
            <td><strong>写一份规范异常报告</strong></td>
            <td>2–4 小时手工拼图写文</td>
            <td class="win">5 分钟一键出完整初稿</td>
            <td>把人从做表里解放</td>
          </tr>
          <tr>
            <td><strong>发现批量次品的时机</strong></td>
            <td>爆出不合格后事后补救</td>
            <td class="win">提前 1–3 天红灯拦截</td>
            <td>少报废、少返工、少客诉</td>
          </tr>
          <tr>
            <td><strong>试点硬件与停产成本</strong></td>
            <td>—</td>
            <td class="win">0 元买硬件 · 零停产风险</td>
            <td>几乎零成本启动验证</td>
          </tr>
        </tbody>
      </table>

      <div class="steps">
        <div class="step">
          <span class="step-day">第 1–2 天</span>
          <h4>装进内网连上数据</h4>
          <p>装在现有内网服务器，只读接通质检数据，连上企微/钉钉群。</p>
        </div>
        <div class="step">
          <span class="step-day">第 3–4 天</span>
          <h4>喂进厂里的规范手册</h4>
          <p>上传 3–5 份车间现有检验规范与处理经验，让 AI 按咱们规矩干活。</p>
        </div>
        <div class="step">
          <span class="step-day">第 5–11 天</span>
          <h4>2–3 位同事日常试用</h4>
          <p>看早班群提醒、用 30 秒排查和一键写报告，随手点真问题或误报。</p>
        </div>
        <div class="step">
          <span class="step-day">第 12–14 天</span>
          <h4>打开「效果账本」复盘</h4>
          <p>用两周真实拦截数和省下工时说话——划算再推全厂，零试错损失。</p>
        </div>
      </div>
    </section>

    <footer class="cta">
      <div>
        <h2>上面所有界面均已开发就绪，随时支持 5 分钟真实数据现场演示</h2>
        <p>今天只需拍板 1 件事：选定 1 个试跑车间 + 2–3 位试用同事，两周后看真实「效果账本」决定推广。</p>
      </div>
      <div class="cta-badges">
        <span class="cta-b">0 元硬件投入</span>
        <span class="cta-b">只看不改 · 零停产</span>
        <span class="cta-b">7 张实景界面已就绪</span>
        <span class="cta-b">2 周看清账本</span>
      </div>
    </footer>
  </main>

  <div class="lb-mask" id="lb" onclick="closeLightbox()">
    <div class="lb-box">
      <img id="lb-img" src="" alt="" />
      <div class="lb-cap" id="lb-cap"></div>
    </div>
  </div>
  <script>
    function openLightbox(src, cap) {{
      document.getElementById('lb-img').src = src;
      document.getElementById('lb-cap').textContent = cap + '（点击任意处关闭）';
      document.getElementById('lb').classList.add('open');
    }}
    function closeLightbox() {{
      document.getElementById('lb').classList.remove('open');
    }}
    document.addEventListener('keydown', function(e) {{ if (e.key === 'Escape') closeLightbox(); }});
  </script>
</body>
</html>
"""
    OUT_HTML.write_text(html, encoding="utf-8")
    return OUT_HTML


if __name__ == "__main__":
    p = build_html()
    print(f"Generated: {p} ({p.stat().st_size:,} bytes)")
