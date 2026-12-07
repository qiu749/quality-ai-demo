"""生成极简干货版《产线 AI 质量助理 · 实景产品功能说明》HTML
（去废话、去营销套话、图为主、字极简；离线内嵌 7 张真实系统界面截图 + 点击放大 + A4 打印）。
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "screenshots"
OUT_HTML = HERE / "quality-ai-copilot-brochure.html"


def img_data_uri(filename: str, max_width: int = 1400, quality: int = 86) -> str:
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


def shot_box(uri: str, label: str) -> str:
    return f"""
      <div class="ui-box">
        <div class="ui-bar">
          <span class="ui-label">{label}</span>
          <span class="ui-tip no-print">点击放大</span>
        </div>
        <img src="{uri}" alt="{label}" class="ui-img" onclick="openLb(this.src, this.alt)" />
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

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>产线 AI 质量助理 · 实景功能说明</title>
  <style>
    :root {{
      --navy: #0f2942;
      --blue: #2563eb;
      --green: #0f766e;
      --ink: #1e293b;
      --muted: #64748b;
      --line: #e2e8f0;
      --bg: #f8fafc;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; background: var(--bg); color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      line-height: 1.65;
    }}
    .topbar {{
      position: sticky; top: 0; z-index: 30;
      background: rgba(15, 41, 66, 0.96); color: #fff;
    }}
    .topbar-inner {{
      max-width: 1120px; margin: 0 auto; padding: 11px 24px;
      display: flex; justify-content: space-between; align-items: center; gap: 16px;
    }}
    .brand {{ font-weight: 700; font-size: 15px; }}
    .nav {{ display: flex; gap: 18px; font-size: 13px; }}
    .nav a {{ color: rgba(255,255,255,0.85); text-decoration: none; }}
    .nav a:hover {{ color: #fff; }}
    .print-btn {{
      border: 1px solid rgba(255,255,255,0.3); background: rgba(255,255,255,0.12);
      color: #fff; border-radius: 6px; padding: 5px 12px; font-size: 12.5px; cursor: pointer;
    }}

    .hero {{
      background: linear-gradient(135deg, #0d2238 0%, #194270 100%);
      color: #fff; padding: 38px 24px 34px;
    }}
    .hero-inner {{ max-width: 1120px; margin: 0 auto; }}
    .hero h1 {{ margin: 0 0 10px; font-size: 30px; line-height: 1.25; }}
    .hero-sub {{ margin: 0 0 22px; font-size: 15px; color: rgba(255,255,255,0.9); max-width: 820px; }}
    .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }}
    .kpi {{
      background: rgba(255,255,255,0.1); border: 1px solid rgba(255,255,255,0.18);
      border-radius: 10px; padding: 13px 15px;
    }}
    .kpi strong {{ display: block; font-size: 24px; color: #7dd3fc; line-height: 1.2; }}
    .kpi.g strong {{ color: #6ee7b7; }}
    .kpi span {{ display: block; margin-top: 4px; font-size: 12.5px; color: rgba(255,255,255,0.86); }}

    main {{ max-width: 1120px; margin: 0 auto; padding: 28px 24px 60px; }}
    section {{ margin-bottom: 36px; }}
    h2.sec-t {{
      margin: 0 0 14px; font-size: 20px; color: var(--navy);
      padding-left: 10px; border-left: 4px solid var(--blue);
    }}

    .g2 {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px; }}
    .g3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }}
    .g4 {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }}

    .card {{
      background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 18px;
    }}
    .card h3 {{ margin: 0 0 8px; font-size: 16px; color: var(--navy); }}
    .card-tag {{
      display: inline-block; font-size: 11.5px; font-weight: 700; color: var(--blue);
      background: #eff6ff; padding: 2px 8px; border-radius: 4px; margin-bottom: 6px;
    }}
    .pts {{ margin: 0; padding-left: 18px; font-size: 13.2px; color: var(--ink); }}
    .pts li {{ margin-bottom: 5px; }}
    .pts b {{ color: var(--navy); }}

    /* Real UI box */
    .ui-box {{
      margin-top: 12px; border: 1px solid #cbd5e1; border-radius: 10px;
      overflow: hidden; background: #fff;
      box-shadow: 0 6px 20px rgba(15, 41, 66, 0.08);
    }}
    .ui-bar {{
      background: #f1f5f9; border-bottom: 1px solid #e2e8f0;
      padding: 6px 12px; display: flex; justify-content: space-between; align-items: center;
      font-size: 12px;
    }}
    .ui-label {{ font-weight: 600; color: var(--navy); }}
    .ui-tip {{ font-size: 11px; color: var(--blue); }}
    .ui-img {{ width: 100%; height: auto; display: block; cursor: zoom-in; }}

    /* Featured full-width module */
    .feat-card {{
      background: #fff; border: 1px solid #cbd5e1; border-radius: 12px;
      padding: 20px; margin-bottom: 18px;
    }}
    .feat-head {{
      display: grid; grid-template-columns: 280px 1fr; gap: 18px; align-items: start;
    }}
    .feat-head h3 {{ margin: 4px 0 4px; font-size: 18px; color: var(--navy); }}
    .feat-head p {{ margin: 0; font-size: 13px; color: var(--muted); }}

    /* Tables */
    table.tbl {{
      width: 100%; border-collapse: collapse; font-size: 13px;
      background: #fff; border: 1px solid var(--line); border-radius: 10px; overflow: hidden;
    }}
    table.tbl th, table.tbl td {{
      padding: 9px 12px; border-bottom: 1px solid var(--line); text-align: left;
    }}
    table.tbl th {{ background: #f1f5f9; color: var(--navy); font-weight: 700; }}
    table.tbl tr:last-child td {{ border-bottom: none; }}
    .win {{ color: var(--green); font-weight: 700; }}

    .metric-box {{
      background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px;
    }}
    .metric-box strong {{ display: block; font-size: 26px; color: var(--navy); line-height: 1.2; }}
    .metric-box span {{ display: block; font-size: 12.5px; color: var(--muted); margin-top: 3px; }}

    .step {{ background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }}
    .step-d {{ font-size: 12px; font-weight: 700; color: var(--blue); margin-bottom: 4px; }}
    .step h4 {{ margin: 0 0 4px; font-size: 14.5px; color: var(--navy); }}
    .step p {{ margin: 0; font-size: 12.8px; color: var(--muted); }}

    .cta {{
      background: var(--navy); color: #fff; border-radius: 12px; padding: 20px 24px;
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
    }}
    .cta strong {{ font-size: 16.5px; }}
    .cta span {{ font-size: 13px; color: rgba(255,255,255,0.85); }}

    .lb {{
      position: fixed; inset: 0; z-index: 100; background: rgba(15,23,42,0.88);
      display: none; align-items: center; justify-content: center; padding: 20px; cursor: zoom-out;
    }}
    .lb.open {{ display: flex; }}
    .lb img {{ max-width: 95vw; max-height: 86vh; border-radius: 8px; background: #fff; }}

    @media (max-width: 880px) {{
      .kpis, .g2, .g3, .g4, .feat-head {{ grid-template-columns: 1fr; }}
      .nav {{ display: none; }}
    }}
    @media print {{
      body {{ background: #fff; }}
      .topbar, .no-print, .lb {{ display: none !important; }}
      .hero, .cta, .ui-bar {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
      .card, .feat-card, .ui-box, .step {{ break-inside: avoid; page-break-inside: avoid; }}
    }}
  </style>
</head>
<body>
  <header class="topbar no-print">
    <div class="topbar-inner">
      <div class="brand">产线 AI 质量助理 · 实景功能说明</div>
      <nav class="nav">
        <a href="#impact">效果与实测</a>
        <a href="#screens">8 大界面实景</a>
        <a href="#roles">岗位用法</a>
        <a href="#pilot">2 周试跑</a>
      </nav>
      <button class="print-btn" type="button" onclick="window.print()">打印 / 导出 PDF</button>
    </div>
  </header>

  <section class="hero">
    <div class="hero-inner">
      <h1>产线 AI 质量助理</h1>
      <p class="hero-sub">
        连接现有质检数据的网页工具，直接解决 3 件事：<strong>提前标出快不合格的机台</strong>、<strong>30 秒自动查原因写报告</strong>、<strong>定时把异常推到工作群</strong>。零硬件采购、只看不改、不停产。
      </p>
      <div class="kpis">
        <div class="kpi g"><strong>提前 1–3 天</strong><span>在出次品前标记下漂/波动机台</span></div>
        <div class="kpi"><strong>1 小时 → 30 秒</strong><span>自动对比同款产品机台并出步骤</span></div>
        <div class="kpi g"><strong>89.1% / 91.2%</strong><span>5,500 条真实历史记录回测准度</span></div>
        <div class="kpi"><strong>0 元硬件</strong><span>内网部署，只读现有质检数据</span></div>
      </div>
    </div>
  </section>

  <main>
    <!-- 1. 实测数据与时间对比 -->
    <section id="impact">
      <h2 class="sec-t">一、效率对比与真实数据回测</h2>
      <div class="g2" style="margin-bottom: 14px">
        <table class="tbl">
          <thead>
            <tr><th>工作项</th><th>现在耗时</th><th>上线后</th></tr>
          </thead>
          <tbody>
            <tr><td>早班全车间巡查</td><td>40 分钟翻报表</td><td class="win">3 分钟看群提醒</td></tr>
            <tr><td>查 1 台异常机台原因</td><td>30–60 分钟导表对比</td><td class="win">30 秒自动出报告</td></tr>
            <tr><td>写异常改善报告初稿</td><td>2–4 小时手工整理</td><td class="win">5 分钟一键生成</td></tr>
            <tr><td>发现异常时机</td><td>测出不合格之后</td><td class="win">提前 1–3 天预警</td></tr>
          </tbody>
        </table>
        <div class="g3" style="grid-template-columns: 1fr; gap: 10px">
          <div class="metric-box">
            <strong>89.1% <span style="display:inline;font-size:13px;color:var(--green)">核心工序一 · 预警准度</span></strong>
            <span>5,500 条历史数据盲测：报 10 次高风险，约 9 次后续确实偏低。</span>
          </div>
          <div class="metric-box">
            <strong>91.2% <span style="display:inline;font-size:13px;color:var(--blue)">核心工序二 · 数值贴近率</span></strong>
            <span>10 次里有 9 次预测值贴近真实实测，用于提前算清安全余量。</span>
          </div>
          <div class="metric-box">
            <strong>91 分 <span style="display:inline;font-size:13px;color:var(--navy)">核心工序三 · 风险排序分（满分 100）</span></strong>
            <span>切换 30%+ 新产品型号后，仍能把高风险机台排在最前。</span>
          </div>
        </div>
      </div>
    </section>

    <!-- 2. 真实系统 8 大功能界面 -->
    <section id="screens">
      <h2 class="sec-t">二、系统真实界面与功能清单（全部已开发就绪）</h2>

      <!-- 界面 1：预测预警工作台 -->
      <article class="feat-card">
        <div class="feat-head">
          <div>
            <span class="card-tag">模块 01 · 顶栏「ML 预测预警」</span>
            <h3>实时机台风险榜 + 效果账本</h3>
            <p>每天打开最多的主界面</p>
          </div>
          <ul class="pts">
            <li><b>顶部效果账本</b>：切换近 7/30 天，直接看核查次数、真异常占比、自动巡检省算力次数与定时更新状态。</li>
            <li><b>机台风险排序</b>：监控 125 台次，按风险分置顶，标出当前值、下一次预测值、合格底线及波动放大倍数。</li>
            <li><b>每行 3 个操作</b>：点「AI 排查」出对比报告；点「现场核查」标真异常/误报/已处置；确认真异常点「生成 8D 初稿」。</li>
          </ul>
        </div>
        {shot_box(u_wb, "实际界面 · 预测预警工作台（效果账本 + 125 台次风险榜 + 一键 8D 初稿）")}
      </article>

      <!-- 界面 2：智能分析 -->
      <article class="feat-card">
        <div class="feat-head">
          <div>
            <span class="card-tag">模块 02 · 首页「智能分析」</span>
            <h3>对话查数 + 30 秒单机排查报告</h3>
            <p>例：G02022474 报表全合格，系统提前揪出波动放大 2.3 倍</p>
          </div>
          <ul class="pts">
            <li><b>直接打字提问</b>：或从预警榜点「AI 排查」自动带入机台信息，不用手动配筛选条件。</li>
            <li><b>自动拉同款对比</b>：输出 6 张核心指标卡 + 同款产品 3 台机实测对比表（另 2 台平稳，排除原材料问题）+ 排查步骤。</li>
            <li><b>一键导出与追问</b>：顶部可直接下载文档或打印 PDF，底部可继续追问受影响批次。</li>
          </ul>
        </div>
        {shot_box(u_rep, "实际界面 · 智能分析自动生成的 G02022474 单机排查报告")}
      </article>

      <!-- 界面 3-8 -->
      <div class="g2">
        <article class="card">
          <span class="card-tag">模块 03 · 左侧「自动巡检」</span>
          <h3>定时扫描 + 工作群推送</h3>
          <ul class="pts">
            <li>按天（如早 08:00）、周或小时定时扫描全车间。</li>
            <li>开启「雷达触发」：无高风险安静跳过；有高风险直推企微/钉钉/飞书群。</li>
          </ul>
          {shot_box(u_sch, "实际界面 · 自动质量巡检")}
        </article>

        <article class="card">
          <span class="card-tag">模块 04 · 左侧「风险事件」</span>
          <h3>异常跟踪台账</h3>
          <ul class="pts">
            <li>自动汇集巡检与排查出的异常，同机台重复异常自动合并计数。</li>
            <li>支持「待确认 / 跟踪中 / 已关闭」状态流转，点详情继续追查。</li>
          </ul>
          {shot_box(u_rsk, "实际界面 · 风险事件台账")}
        </article>

        <article class="card">
          <span class="card-tag">模块 05 · 左侧「知识库」</span>
          <h3>厂内规范与案例库</h3>
          <ul class="pts">
            <li>支持上传 PDF（含表格和扫描件自动识字）、Word、文本。</li>
            <li>AI 给排查建议时自动检索并引用本厂文件，按车间分开存放。</li>
          </ul>
          {shot_box(u_kb, "实际界面 · 知识库")}
        </article>

        <article class="card">
          <span class="card-tag">模块 06 · 左侧「技能库」</span>
          <h3>标准分析模板</h3>
          <ul class="pts">
            <li>内置多机台对比、良率五步排查、交接班简报等 4 套模板。</li>
            <li>可按需求新增自定义模板；涉及建任务等操作需人工点批准。</li>
          </ul>
          {shot_box(u_skl, "实际界面 · 技能库")}
        </article>

        <article class="card">
          <span class="card-tag">模块 07 · 左侧「长期记忆」</span>
          <h3>核查经验共享 + 48h 免打扰</h3>
          <ul class="pts">
            <li>现场标完「真异常 / 误报」自动记入团队记忆，接班人员可见。</li>
            <li>标为误报的机台 48 小时内不再重复报警，每条可随时改删。</li>
          </ul>
          {shot_box(u_mem, "实际界面 · 长期记忆")}
        </article>

        <article class="card">
          <span class="card-tag">模块 08 · 左侧「用户与审计」</span>
          <h3>权限管控与数据安全</h3>
          <ul class="pts">
            <li><b>只看不改</b>：只读现有质检数据，不改业务单据、不碰设备控制。</li>
            <li><b>4 级分权</b>：只读 / 一线员工 / 主管 / 管理员，支持按车间数据隔离。</li>
            <li><b>账号安全</b>：首登强制改密、输错多次锁定、离职一键下线。</li>
            <li><b>内网合规</b>：部署在公司内网，敏感条码隐藏，登录与操作全记审计日志。</li>
            <li><b>自动更新</b>：支持每周凌晨用最新数据自动重训并留存准度记录。</li>
          </ul>
        </article>
      </div>
    </section>

    <!-- 3. 岗位用法 -->
    <section id="roles">
      <h2 class="sec-t">三、各岗位日常用法</h2>
      <table class="tbl">
        <thead>
          <tr><th style="width:140px">岗位</th><th style="width:190px">常用入口</th><th>实际操作</th></tr>
        </thead>
        <tbody>
          <tr><td><strong>运营 / 管理层</strong></td><td>群简报、效果账本</td><td>看早班群推送；每周看预测页顶部效果账本（拦截率、巡检次数）。</td></tr>
          <tr><td><strong>车间主管 / 班长</strong></td><td>预测预警榜、AI 排查</td><td>看红色高风险机台，点「AI 排查」照对比表和步骤派人点检。</td></tr>
          <tr><td><strong>一线质量同事</strong></td><td>现场核查、生成 8D 初稿</td><td>复测后点「真异常 / 误报」；确认真异常点「生成 8D 初稿」微调发单。</td></tr>
          <tr><td><strong>IT / 管理员</strong></td><td>用户与审计、重训计划</td><td>开账号分权限、配置每周凌晨自动更新、查看审计日志。</td></tr>
        </tbody>
      </table>
    </section>

    <!-- 4. 2 周试跑计划 -->
    <section id="pilot">
      <h2 class="sec-t">四、建议先批 1 个车间试跑 2 周</h2>
      <div class="g4" style="margin-bottom: 16px">
        <div class="step"><div class="step-d">第 1–2 天</div><h4>内网部署接入</h4><p>装在现有内网服务器，只读接通质检数据，连上企微/钉钉群。</p></div>
        <div class="step"><div class="step-d">第 3–4 天</div><h4>导入厂内规范</h4><p>上传 3–5 份现有检验规范与历史故障案例到知识库。</p></div>
        <div class="step"><div class="step-d">第 5–11 天</div><h4>2–3 人日常试用</h4><p>看早班推送、点「AI 排查」与「生成 8D 初稿」，随手标真假。</p></div>
        <div class="step"><div class="step-d">第 12–14 天</div><h4>看数据复盘决策</h4><p>核对两周真异常拦截数与节省工时，决定是否推全厂。</p></div>
      </div>
      <div class="cta">
        <div>
          <strong>待确认事项：选定 1 个试跑车间 + 2–3 位试用同事</strong><br />
          <span>系统已全部开发完成，随时可安排 5 分钟真实数据现场演示。</span>
        </div>
      </div>
    </section>
  </main>

  <div class="lb" id="lb" onclick="this.classList.remove('open')">
    <img id="lb-img" src="" alt="" />
  </div>
  <script>
    function openLb(src, alt) {{
      var el = document.getElementById('lb-img');
      el.src = src; el.alt = alt;
      document.getElementById('lb').classList.add('open');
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
