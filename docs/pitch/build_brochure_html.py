"""生成极简可视化图解版《Quality AI Copilot 看图秒懂使用指南》HTML
（极少文字、大图为主、真实界面直接叠加 ①②③ 定位气泡 + 1 行短说明 + 一张图串联动线，离线单文件）。
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "screenshots"
OUT_HTML = HERE / "quality-ai-copilot-brochure.html"


def img_data_uri(filename: str, max_width: int = 1440, quality: int = 88) -> str:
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


def render_screen(
    sid: str,
    num: str,
    title: str,
    entry: str,
    link_to: str,
    uri: str,
    pins: list[tuple[int, float, float, str, str]],
) -> str:
    """Render one ultra-clean visual screen card with numbered pins overlaid directly on the real UI."""
    pin_dots = "\n".join(
        f'<span class="pin" data-pin="{sid}-{idx}" style="left:{x}%;top:{y}%" title="{head}：{sub}">{idx}</span>'
        for idx, x, y, head, sub in pins
    )
    legends = "\n".join(
        f"""<div class="leg" onmouseenter="hl('{sid}-{idx}',1)" onmouseleave="hl('{sid}-{idx}',0)">
              <span class="leg-n">{idx}</span>
              <div><strong>{head}</strong><span>{sub}</span></div>
            </div>"""
        for idx, _x, _y, head, sub in pins
    )
    cols = len(pins)
    return f"""
    <article class="sc" id="{sid}">
      <div class="sc-head">
        <div class="sc-title-row">
          <span class="sc-num">{num}</span>
          <h3>{title}</h3>
          <span class="sc-entry">{entry}</span>
        </div>
        <span class="sc-link">{link_to}</span>
      </div>
      <div class="shot-stage">
        <img src="{uri}" alt="{title}" onclick="openLb(this.src)" />
        {pin_dots}
        <span class="zoom-pill no-print">点击放大</span>
      </div>
      <div class="leg-grid leg-{cols}">
        {legends}
      </div>
    </article>
    """


def build_html() -> Path:
    u_wb = img_data_uri("01_workbench.png")
    u_rep = img_data_uri("02_report.png")
    u_sch = img_data_uri("03_schedules.png")
    u_rsk = img_data_uri("04_risks.png")
    u_kb = img_data_uri("05_knowledge.png")
    u_mem = img_data_uri("06_memories.png")
    u_skl = img_data_uri("07_skills.png")

    cards = "".join(
        [
            render_screen(
                "s1",
                "01",
                "ML 预测预警",
                "入口：右上角",
                "联动 → 智能分析 / 长期记忆",
                u_wb,
                [
                    (1, 19.2, 16.0, "定时重训", "设每周自动更新模型"),
                    (2, 50.0, 25.0, "成效看板", "看近 7/30 天核查与巡检"),
                    (3, 19.5, 51.5, "风险置顶榜", "高风险排最前，可搜机台"),
                    (4, 90.2, 52.0, "三键闭环", "AI 排查 · 核查 · 8D 初稿"),
                ],
            ),
            render_screen(
                "s2",
                "02",
                "智能分析",
                "入口：默认首页",
                "联动 → 风险事件 / 长期记忆",
                u_rep,
                [
                    (1, 56.0, 88.0, "提问 / 追问", "打字提问或预警页自动带入"),
                    (2, 46.0, 44.0, "指标 + 对比", "核心数字卡与同款机台对比表"),
                    (3, 84.0, 23.5, "一键带走", "导出文档 · 打印 PDF · 存记忆"),
                ],
            ),
            render_screen(
                "s3",
                "03",
                "自动巡检",
                "入口：左侧菜单",
                "联动 → 企微/钉钉群 / 风险事件",
                u_sch,
                [
                    (1, 94.0, 12.5, "创建任务", "定时间、绑企微/钉钉群"),
                    (2, 34.0, 38.5, "雷达防刷屏", "平稳跳过，高风险才推群"),
                    (3, 73.0, 38.5, "执行记录", "看结果日志，支持手动补跑"),
                ],
            ),
            render_screen(
                "s4",
                "04",
                "风险事件",
                "入口：左侧菜单",
                "联动 ← 分析/巡检  → 继续追查",
                u_rsk,
                [
                    (1, 46.0, 25.5, "多维筛选", "按状态、等级、机台号快搜"),
                    (2, 88.5, 37.5, "合并去重", "同对象重复异常自动累加次数"),
                    (3, 95.0, 37.5, "跟进闭环", "改处理状态或带回智能分析"),
                ],
            ),
            render_screen(
                "s5",
                "05",
                "知识库",
                "入口：左侧菜单",
                "自动注入 → 智能分析 / 巡检",
                u_kb,
                [
                    (1, 94.0, 12.5, "上传厂内文档", "支持 PDF 表格/扫描件、Word"),
                    (2, 60.5, 38.5, "按场景隔离", "传完自动生效，分析时引用"),
                ],
            ),
            render_screen(
                "s6",
                "06",
                "技能库",
                "入口：左侧菜单",
                "自动注入 → 智能分析 / 巡检",
                u_skl,
                [
                    (1, 94.0, 12.5, "创建 / 安装", "一句话造新模板或传技能包"),
                    (2, 32.0, 44.0, "内置 4 套模板", "生效中自动匹配分析步骤"),
                    (3, 91.0, 44.0, "灵活管理", "复制改造 · 停用 · 导出"),
                ],
            ),
            render_screen(
                "s7",
                "07",
                "长期记忆",
                "入口：左侧菜单",
                "联动 ← 现场核查  → 48h 降噪",
                u_mem,
                [
                    (1, 94.0, 12.5, "手动新增", "记个人汇报偏好或产线背景"),
                    (2, 29.0, 44.0, "核查自动回流", "标误报后 48h 不重复告警"),
                    (3, 51.0, 44.0, "团队 / 个人", "随时编辑、停用或删除"),
                ],
            ),
        ]
    )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Quality AI Copilot · 看图秒懂使用指南</title>
  <style>
    :root {{
      --navy: #0f2942;
      --blue: #2563eb;
      --blue-soft: #eff6ff;
      --green: #059669;
      --green-soft: #ecfdf5;
      --red: #dc2626;
      --red-soft: #fef2f2;
      --ink: #0f172a;
      --muted: #64748b;
      --line: #e2e8f0;
      --bg: #f1f5f9;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; background: var(--bg); color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      -webkit-font-smoothing: antialiased;
    }}

    /* Top bar */
    .top {{
      position: sticky; top: 0; z-index: 40;
      background: rgba(255,255,255,0.92); backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--line);
    }}
    .top-in {{
      max-width: 1100px; margin: 0 auto; padding: 10px 24px;
      display: flex; justify-content: space-between; align-items: center; gap: 12px;
    }}
    .brand {{ font-weight: 800; font-size: 14.5px; color: var(--navy); letter-spacing: -0.01em; white-space: nowrap; }}
    .nav {{ display: flex; flex-wrap: nowrap; gap: 2px; overflow-x: auto; }}
    .nav a {{
      font-size: 12px; color: var(--muted); text-decoration: none; white-space: nowrap;
      padding: 4px 8px; border-radius: 999px; transition: all 0.15s;
    }}
    .nav a:hover {{ background: var(--blue-soft); color: var(--blue); }}
    .btn-p {{
      border: 1px solid var(--line); background: #fff; color: var(--navy); white-space: nowrap;
      border-radius: 999px; padding: 5px 13px; font-size: 12px; font-weight: 600; cursor: pointer;
    }}
    .btn-p:hover {{ border-color: var(--blue); color: var(--blue); }}

    main {{ max-width: 1100px; margin: 0 auto; padding: 28px 24px 64px; }}

    /* Compact Header */
    .hero {{
      display: flex; justify-content: space-between; align-items: flex-end;
      flex-wrap: wrap; gap: 12px; margin-bottom: 22px;
    }}
    .hero h1 {{ margin: 0; font-size: 26px; font-weight: 800; color: var(--navy); }}
    .hero span {{ font-size: 13.5px; color: var(--muted); }}

    /* Visual Flow Map Card */
    .map-card {{
      background: #fff; border: 1px solid var(--line); border-radius: 18px;
      padding: 24px 26px; margin-bottom: 28px;
      box-shadow: 0 4px 20px rgba(15, 23, 42, 0.04);
    }}
    .sec-kicker {{
      font-size: 12px; font-weight: 800; color: var(--blue); letter-spacing: 0.04em;
      margin-bottom: 14px; display: flex; align-items: center; gap: 8px;
    }}
    .sec-kicker b {{ font-size: 16px; color: var(--navy); letter-spacing: 0; }}

    /* Main visual loop */
    .main-flow {{
      display: grid; grid-template-columns: 1fr auto 1fr auto 1fr auto 1fr;
      align-items: center; gap: 8px;
      background: linear-gradient(135deg, #f8fafc 0%, #eff6ff 100%);
      border: 1px solid #dbeafe; border-radius: 14px; padding: 16px 18px;
    }}
    .f-node {{
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      background: #fff; border: 1px solid #cbd5e1; border-radius: 12px;
      padding: 12px 14px; text-align: center; text-decoration: none; color: inherit;
      transition: transform 0.15s, border-color 0.15s;
    }}
    .f-node:hover {{ transform: translateY(-2px); border-color: var(--blue); }}
    .f-step {{
      display: inline-flex; align-items: center; justify-content: center;
      width: 24px; height: 24px;
      border-radius: 50%; background: var(--blue); color: #fff;
      font-size: 12px; font-weight: 800; margin: 0 auto 6px;
    }}
    .f-node strong {{ display: block; font-size: 14px; color: var(--navy); }}
    .f-node > span:not(.f-step) {{ display: block; font-size: 12px; color: var(--muted); margin-top: 2px; }}
    .f-arr {{
      text-align: center; font-size: 11px; font-weight: 700; color: var(--blue);
      white-space: nowrap;
    }}
    .f-arr i {{ display: block; font-style: normal; font-size: 16px; line-height: 1; }}

    .split-row {{
      display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 12px;
    }}
    .split-pill {{
      border-radius: 10px; padding: 10px 14px; font-size: 13px;
      display: flex; align-items: center; gap: 10px;
    }}
    .split-pill.ok {{ background: var(--green-soft); border: 1px solid #a7f3d0; color: #065f46; }}
    .split-pill.warn {{ background: var(--red-soft); border: 1px solid #fecaca; color: #991b1b; }}
    .split-badge {{
      font-size: 11.5px; font-weight: 800; padding: 2px 8px; border-radius: 6px;
      background: rgba(255,255,255,0.85); white-space: nowrap;
    }}

    /* 3 compact sub-flows */
    .sub-flows {{
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-top: 14px;
    }}
    .sf {{
      background: #f8fafc; border: 1px solid var(--line); border-radius: 12px;
      padding: 12px 14px;
    }}
    .sf-t {{ font-size: 12px; font-weight: 800; color: var(--muted); margin-bottom: 6px; }}
    .sf-chain {{ font-size: 13px; font-weight: 600; color: var(--navy); line-height: 1.5; }}
    .sf-chain em {{ font-style: normal; color: var(--blue); margin: 0 3px; }}

    /* Screen Cards */
    .sc {{
      background: #fff; border: 1px solid var(--line); border-radius: 18px;
      padding: 20px 22px 22px; margin-bottom: 24px;
      box-shadow: 0 4px 20px rgba(15, 23, 42, 0.04);
    }}
    .sc-head {{
      display: flex; justify-content: space-between; align-items: center;
      flex-wrap: wrap; gap: 10px; margin-bottom: 14px;
    }}
    .sc-title-row {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .sc-num {{
      font-size: 12px; font-weight: 800; color: #fff; background: var(--navy);
      padding: 3px 9px; border-radius: 999px;
    }}
    .sc-head h3 {{ margin: 0; font-size: 18px; font-weight: 800; color: var(--navy); }}
    .sc-entry {{
      font-size: 12px; color: var(--muted); background: #f1f5f9;
      padding: 3px 10px; border-radius: 999px;
    }}
    .sc-link {{
      font-size: 12px; font-weight: 700; color: var(--green);
      background: var(--green-soft); padding: 4px 11px; border-radius: 999px;
    }}

    /* Screenshot stage with numbered pins */
    .shot-stage {{
      position: relative; border: 1px solid #cbd5e1; border-radius: 12px;
      overflow: hidden; background: #fff; line-height: 0;
      box-shadow: 0 8px 26px rgba(15, 41, 66, 0.08);
    }}
    .shot-stage img {{ width: 100%; height: auto; display: block; cursor: zoom-in; }}
    .pin {{
      position: absolute; transform: translate(-50%, -50%);
      display: inline-flex; align-items: center; justify-content: center;
      width: 28px; height: 28px;
      border-radius: 50%; background: var(--blue); color: #fff;
      font-size: 13px; font-weight: 800; line-height: 1;
      border: 2.5px solid #fff;
      box-shadow: 0 4px 12px rgba(37, 99, 235, 0.45);
      pointer-events: none; transition: transform 0.18s ease, background 0.18s ease;
    }}
    .pin.active {{
      transform: translate(-50%, -50%) scale(1.28);
      background: #dc2626;
      box-shadow: 0 0 0 6px rgba(220, 38, 38, 0.25);
    }}
    .zoom-pill {{
      position: absolute; right: 10px; bottom: 10px;
      background: rgba(15, 23, 42, 0.72); color: #fff;
      font-size: 11px; padding: 4px 10px; border-radius: 999px;
      line-height: 1.2; pointer-events: none;
    }}

    /* Legend strip below screenshot */
    .leg-grid {{
      display: grid; gap: 10px; margin-top: 14px;
    }}
    .leg-2 {{ grid-template-columns: repeat(2, 1fr); }}
    .leg-3 {{ grid-template-columns: repeat(3, 1fr); }}
    .leg-4 {{ grid-template-columns: repeat(4, 1fr); }}
    .leg {{
      display: flex; align-items: flex-start; gap: 10px;
      background: #f8fafc; border: 1px solid var(--line); border-radius: 12px;
      padding: 11px 13px; cursor: default; transition: border-color 0.15s, background 0.15s;
    }}
    .leg:hover {{ border-color: var(--blue); background: var(--blue-soft); }}
    .leg-n {{
      flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center;
      width: 24px; height: 24px; line-height: 1;
      border-radius: 50%; background: var(--blue); color: #fff;
      font-size: 12px; font-weight: 800; margin-top: 1px;
    }}
    .leg strong {{ display: block; font-size: 13.5px; color: var(--navy); line-height: 1.3; }}
    .leg > div > span {{ display: block; font-size: 12px; color: var(--muted); margin-top: 2px; line-height: 1.4; }}

    /* Screen 08 compact 4 tiles */
    .admin-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }}
    .a-tile {{
      background: #f8fafc; border: 1px solid var(--line); border-radius: 12px; padding: 14px 15px;
    }}
    .a-tile strong {{ display: block; font-size: 14px; color: var(--navy); margin-bottom: 4px; }}
    .a-tile span {{ display: block; font-size: 12.4px; color: var(--muted); line-height: 1.5; }}

    /* Lightbox */
    .lb {{
      position: fixed; inset: 0; z-index: 100; background: rgba(15,23,42,0.88);
      display: none; align-items: center; justify-content: center; padding: 20px; cursor: zoom-out;
    }}
    .lb.open {{ display: flex; }}
    .lb img {{ max-width: 95vw; max-height: 90vh; border-radius: 10px; background: #fff; }}

    @media (max-width: 860px) {{
      .main-flow, .split-row, .sub-flows, .leg-2, .leg-3, .leg-4, .admin-grid {{ grid-template-columns: 1fr; }}
      .f-arr {{ display: none; }}
      .nav {{ display: none; }}
    }}
    @media print {{
      body {{ background: #fff; }}
      .top, .no-print, .lb {{ display: none !important; }}
      .map-card, .sc {{ break-inside: avoid; page-break-inside: avoid; box-shadow: none; }}
      .pin, .leg-n, .sc-num, .f-step, .split-pill, .sc-link, .main-flow {{
        -webkit-print-color-adjust: exact; print-color-adjust: exact;
      }}
    }}
  </style>
</head>
<body>
  <header class="top no-print">
    <div class="top-in">
      <div class="brand">Quality AI Copilot · 看图指南</div>
      <nav class="nav">
        <a href="#flow">串联总图</a>
        <a href="#s1">01 预测预警</a>
        <a href="#s2">02 智能分析</a>
        <a href="#s3">03 自动巡检</a>
        <a href="#s4">04 风险事件</a>
        <a href="#s5">05 知识库</a>
        <a href="#s6">06 技能库</a>
        <a href="#s7">07 长期记忆</a>
        <a href="#s8">08 用户审计</a>
      </nav>
      <button class="btn-p" type="button" onclick="window.print()">导出 PDF</button>
    </div>
  </header>

  <main>
    <div class="hero">
      <div>
        <h1>Quality AI Copilot · 界面与串联图解</h1>
      </div>
      <span>鼠标悬停下方编号可高亮界面位置 · 点击图片放大</span>
    </div>

    <!-- 一张图看懂怎么串起来 -->
    <section class="map-card" id="flow">
      <div class="sec-kicker"><b>一张图看懂：几个界面怎么串起来用</b></div>

      <div class="main-flow">
        <a class="f-node" href="#s3">
          <span class="f-step">1</span>
          <strong>自动巡检</strong>
          <span>早 8 点扫全车间</span>
        </a>
        <div class="f-arr">推工作群<i>→</i></div>
        <a class="f-node" href="#s1">
          <span class="f-step">2</span>
          <strong>ML 预测预警</strong>
          <span>红灯机台排第一</span>
        </a>
        <div class="f-arr">点「AI 排查」<i>→</i></div>
        <a class="f-node" href="#s2">
          <span class="f-step">3</span>
          <strong>智能分析</strong>
          <span>对比同款出步骤</span>
        </a>
        <div class="f-arr">现场复测<i>→</i></div>
        <a class="f-node" href="#s1">
          <span class="f-step">4</span>
          <strong>点「现场核查」</strong>
          <span>标真异常 / 误报</span>
        </a>
      </div>

      <div class="split-row">
        <div class="split-pill ok">
          <span class="split-badge">标误报 / 已处置</span>
          <span>自动记入 <strong>长期记忆</strong> → <strong>48 小时内不再重复告警</strong></span>
        </div>
        <div class="split-pill warn">
          <span class="split-badge">确认真异常</span>
          <span>自动记入 <strong>长期记忆</strong> → 点 <strong>生成 8D 初稿</strong> 跳回智能分析</span>
        </div>
      </div>

      <div class="sub-flows">
        <div class="sf">
          <div class="sf-t">临时提问 &amp; 跟踪</div>
          <div class="sf-chain">智能分析提问 <em>→</em> 风险事件自动去重 <em>→</em> 改状态 / 继续追查</div>
        </div>
        <div class="sf">
          <div class="sf-t">配一次 · 长期自动生效</div>
          <div class="sf-chain">知识库传 SOP <em>+</em> 技能库定模板 <em>+</em> 长期记忆 <em>→</em> 每次分析自动引用</div>
        </div>
        <div class="sf">
          <div class="sf-t">管理员后台维护</div>
          <div class="sf-chain">用户与审计分权查日志 <em>+</em> 预测页开启每周自动重训</div>
        </div>
      </div>
    </section>

    <!-- 01-07 带定位气泡的真实界面 -->
    {cards}

    <!-- 08 用户与审计 -->
    <article class="sc" id="s8">
      <div class="sc-head">
        <div class="sc-title-row">
          <span class="sc-num">08</span>
          <h3>用户与审计</h3>
          <span class="sc-entry">入口：左侧菜单（仅管理员可见）</span>
        </div>
        <span class="sc-link">只读生产数据 · 不控机台</span>
      </div>
      <div class="admin-grid">
        <div class="a-tile"><strong>4 级角色分权</strong><span>只读 / 分析员 / 主管 / 管理员，按角色开放按钮</span></div>
        <div class="a-tile"><strong>车间可见隔离</strong><span>按人员勾选可看车间，数据互不串看</span></div>
        <div class="a-tile"><strong>账号安全控制</strong><span>首登改密、输错锁定、离职一键踢下线</span></div>
        <div class="a-tile"><strong>全量审计日志</strong><span>登录、核查、改巡检、重训全可按人查</span></div>
      </div>
    </article>
  </main>

  <div class="lb" id="lb" onclick="this.classList.remove('open')">
    <img id="lb-img" src="" alt="" />
  </div>
  <script>
    function openLb(src) {{
      document.getElementById('lb-img').src = src;
      document.getElementById('lb').classList.add('open');
    }}
    function hl(id, on) {{
      var p = document.querySelector('[data-pin="' + id + '"]');
      if (p) p.classList.toggle('active', !!on);
    }}
    document.addEventListener('keydown', function(e) {{
      if (e.key === 'Escape') document.getElementById('lb').classList.remove('open');
    }});
  </script>
</body>
</html>
"""
    OUT_HTML.write_text(html, encoding="utf-8")
    return OUT_HTML


if __name__ == "__main__":
    p = build_html()
    print(f"Generated: {p} ({p.stat().st_size:,} bytes)")
