"""生成实用版《Quality AI Copilot 系统使用说明》（去推销，纯操作指南：
第一部分讲 4 条串联用法，第二部分逐屏讲解 8 个功能界面怎么用，离线内嵌 7 张真实界面截图）。
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "screenshots"
OUT_HTML = HERE / "quality-ai-copilot-brochure.html"


def img_data_uri(filename: str, max_width: int = 1440, quality: int = 87) -> str:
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


def ui_figure(uri: str, caption: str) -> str:
    return f"""
      <div class="ui-box">
        <div class="ui-bar">
          <span>{caption}</span>
          <span class="ui-tip no-print">点击图片可放大</span>
        </div>
        <img src="{uri}" alt="{caption}" class="ui-img" onclick="openLb(this.src, this.alt)" />
      </div>
    """


def build_html() -> Path:
    u_wb = img_data_uri("01_workbench.png", max_width=1440, quality=88)
    u_rep = img_data_uri("02_report.png", max_width=1440, quality=88)
    u_sch = img_data_uri("03_schedules.png", max_width=1360, quality=86)
    u_rsk = img_data_uri("04_risks.png", max_width=1360, quality=86)
    u_kb = img_data_uri("05_knowledge.png", max_width=1360, quality=86)
    u_mem = img_data_uri("06_memories.png", max_width=1360, quality=86)
    u_skl = img_data_uri("07_skills.png", max_width=1360, quality=86)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Quality AI Copilot · 功能界面与串联使用说明</title>
  <style>
    :root {{
      --navy: #0f2942;
      --blue: #2563eb;
      --blue-bg: #eff6ff;
      --green: #0f766e;
      --green-bg: #ecfdf5;
      --ink: #1e293b;
      --muted: #64748b;
      --line: #e2e8f0;
      --bg: #f8fafc;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; background: var(--bg); color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      line-height: 1.68;
    }}
    .topbar {{
      position: sticky; top: 0; z-index: 30;
      background: #fff; border-bottom: 1px solid var(--line);
    }}
    .topbar-inner {{
      max-width: 1120px; margin: 0 auto; padding: 11px 24px;
      display: flex; justify-content: space-between; align-items: center; gap: 16px;
    }}
    .brand {{ font-weight: 700; font-size: 15px; color: var(--navy); }}
    .nav {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 13px; }}
    .nav a {{ color: var(--muted); text-decoration: none; }}
    .nav a:hover {{ color: var(--blue); }}
    .print-btn {{
      border: 1px solid var(--line); background: #fff; color: var(--navy);
      border-radius: 6px; padding: 5px 12px; font-size: 12.5px; cursor: pointer;
    }}
    .print-btn:hover {{ background: var(--bg); }}

    main {{ max-width: 1120px; margin: 0 auto; padding: 28px 24px 64px; }}
    .doc-head {{
      background: #fff; border: 1px solid var(--line); border-radius: 12px;
      padding: 24px 26px; margin-bottom: 28px;
    }}
    .doc-head h1 {{ margin: 0 0 8px; font-size: 25px; color: var(--navy); }}
    .doc-head p {{ margin: 0; font-size: 14px; color: var(--muted); }}

    section {{ margin-bottom: 36px; }}
    h2.sec-t {{
      margin: 0 0 14px; font-size: 19px; color: var(--navy);
      padding-left: 10px; border-left: 4px solid var(--blue);
    }}

    /* Flow cards */
    .flow-card {{
      background: #fff; border: 1px solid var(--line); border-radius: 12px;
      padding: 18px 20px; margin-bottom: 14px;
    }}
    .flow-title {{
      font-size: 15px; font-weight: 700; color: var(--navy); margin: 0 0 12px;
      display: flex; align-items: center; gap: 8px;
    }}
    .flow-tag {{
      font-size: 11.5px; font-weight: 700; padding: 2px 8px; border-radius: 4px;
      background: var(--blue-bg); color: var(--blue);
    }}
    .flow-tag.g {{ background: var(--green-bg); color: var(--green); }}
    .chain {{
      display: flex; flex-wrap: wrap; align-items: stretch; gap: 8px;
    }}
    .node {{
      flex: 1 1 165px; background: var(--bg); border: 1px solid var(--line);
      border-radius: 8px; padding: 10px 12px;
    }}
    .node-page {{
      font-size: 12px; font-weight: 700; color: var(--blue); margin-bottom: 3px;
    }}
    .node-do {{ font-size: 12.6px; color: var(--ink); line-height: 1.5; }}
    .arrow {{
      display: flex; align-items: center; font-weight: 700; color: var(--muted);
      font-size: 15px; padding: 0 2px;
    }}
    .branch-note {{
      margin-top: 10px; padding: 9px 12px; border-radius: 8px;
      background: #f8fafc; border-left: 3px solid var(--green);
      font-size: 12.8px; color: var(--ink);
    }}

    /* Screen guide cards */
    .screen-card {{
      background: #fff; border: 1px solid var(--line); border-radius: 12px;
      padding: 20px 22px; margin-bottom: 20px;
    }}
    .screen-top {{
      display: flex; justify-content: space-between; align-items: baseline;
      flex-wrap: wrap; gap: 8px; padding-bottom: 10px; border-bottom: 1px solid var(--line);
      margin-bottom: 12px;
    }}
    .screen-top h3 {{ margin: 0; font-size: 17.5px; color: var(--navy); }}
    .entry-pill {{
      font-size: 12px; color: var(--muted); background: var(--bg);
      border: 1px solid var(--line); border-radius: 999px; padding: 2px 10px;
    }}
    .how-grid {{
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 14px;
    }}
    .how-grid.two {{ grid-template-columns: repeat(2, 1fr); }}
    .how-box {{
      background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 11px 13px;
    }}
    .how-box strong {{ display: block; font-size: 12.5px; color: var(--navy); margin-bottom: 5px; }}
    .how-box ul {{ margin: 0; padding-left: 16px; font-size: 12.8px; color: var(--ink); }}
    .how-box li {{ margin-bottom: 4px; }}
    .link-line {{
      margin-top: 10px; font-size: 12.6px; color: var(--green);
      background: var(--green-bg); padding: 7px 11px; border-radius: 6px;
    }}

    .ui-box {{
      border: 1px solid #cbd5e1; border-radius: 10px; overflow: hidden; background: #fff;
    }}
    .ui-bar {{
      background: #f1f5f9; border-bottom: 1px solid #e2e8f0;
      padding: 6px 12px; display: flex; justify-content: space-between; font-size: 12px;
      color: var(--navy); font-weight: 600;
    }}
    .ui-tip {{ font-weight: 500; color: var(--blue); font-size: 11.5px; }}
    .ui-img {{ width: 100%; height: auto; display: block; cursor: zoom-in; }}

    .lb {{
      position: fixed; inset: 0; z-index: 100; background: rgba(15,23,42,0.88);
      display: none; align-items: center; justify-content: center; padding: 20px; cursor: zoom-out;
    }}
    .lb.open {{ display: flex; }}
    .lb img {{ max-width: 95vw; max-height: 88vh; border-radius: 8px; background: #fff; }}

    @media (max-width: 860px) {{
      .how-grid, .how-grid.two {{ grid-template-columns: 1fr; }}
      .arrow {{ display: none; }}
      .nav {{ display: none; }}
    }}
    @media print {{
      body {{ background: #fff; }}
      .topbar, .no-print, .lb {{ display: none !important; }}
      .flow-card, .screen-card, .ui-box {{ break-inside: avoid; page-break-inside: avoid; }}
      .ui-bar, .how-box, .node, .link-line {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    }}
  </style>
</head>
<body>
  <header class="topbar no-print">
    <div class="topbar-inner">
      <div class="brand">Quality AI Copilot · 系统使用说明</div>
      <nav class="nav">
        <a href="#flows">怎么串起来用</a>
        <a href="#s1">预测预警</a>
        <a href="#s2">智能分析</a>
        <a href="#s3">自动巡检</a>
        <a href="#s4">风险事件</a>
        <a href="#s5">知识库</a>
        <a href="#s6">技能库</a>
        <a href="#s7">长期记忆</a>
        <a href="#s8">用户与审计</a>
      </nav>
      <button class="print-btn" type="button" onclick="window.print()">打印 / 存 PDF</button>
    </div>
  </header>

  <main>
    <div class="doc-head">
      <h1>Quality AI Copilot · 功能界面与串联使用说明</h1>
      <p>本文只讲两件事：一、日常工作里怎么把几个界面串起来用；二、系统 8 个界面分别在哪、怎么点、互相怎么联动。点击任意截图可放大查看。</p>
    </div>

    <!-- ==================== 第一部分：串起来怎么用 ==================== -->
    <section id="flows">
      <h2 class="sec-t">一、几个界面串起来怎么用？（4 条日常工作动线）</h2>

      <div class="flow-card">
        <div class="flow-title"><span class="flow-tag">动线 1 · 核心主线</span>日常预警 → 查原因 → 现场核查 → 出 8D 初稿</div>
        <div class="chain">
          <div class="node">
            <div class="node-page">① 自动巡检</div>
            <div class="node-do">到点（如早 8 点）自动扫描全车间；检出高风险机台后推送到企微/钉钉群。</div>
          </div>
          <div class="arrow">→</div>
          <div class="node">
            <div class="node-page">② ML 预测预警</div>
            <div class="node-do">打开工作台看排在最前的高风险机台（如 G02022474），点该行「AI 排查」。</div>
          </div>
          <div class="arrow">→</div>
          <div class="node">
            <div class="node-page">③ 智能分析</div>
            <div class="node-do">自动生成单机报告：对比同款产品其他机台，判断是单机问题还是整批问题，并给出排查步骤。</div>
          </div>
          <div class="arrow">→</div>
          <div class="node">
            <div class="node-page">④ 回「预测预警」核查</div>
            <div class="node-do">现场复测后点「现场核查」，选择「确认真异常 / 标为误报 / 已处置」并写一句现场说明。</div>
          </div>
        </div>
        <div class="branch-note">
          <strong>核查之后系统会自动分叉联动：</strong>
          选「标为误报 / 已处置」→ 自动写入 <strong>长期记忆</strong>，并让该机台 <strong>48 小时内不再重复告警</strong>；
          选「确认真异常」→ 自动写入 <strong>长期记忆</strong>，同时该行出现 <strong>「生成 8D 初稿」</strong> 按钮，点一下跳回 <strong>智能分析</strong> 自动写出 D1–D5 报告初稿。
        </div>
      </div>

      <div class="flow-card">
        <div class="flow-title"><span class="flow-tag">动线 2 · 临时查数</span>主动提问排查 → 自动记入风险台账 → 跟踪闭环</div>
        <div class="chain">
          <div class="node">
            <div class="node-page">① 智能分析</div>
            <div class="node-do">点「+ 新建分析」，直接打字提问（如“查近 24 小时波动”或“查某台机台”）。</div>
          </div>
          <div class="arrow">→</div>
          <div class="node">
            <div class="node-page">② 风险事件</div>
            <div class="node-do">分析出的异常自动汇总进台账，同一对象重复异常自动合并计数，不会建重复条目。</div>
          </div>
          <div class="arrow">→</div>
          <div class="node">
            <div class="node-page">③ 状态流转 / 接力查</div>
            <div class="node-do">点「查看详情」把状态改为「跟踪中 / 已关闭」；没查透时点「深入分析」带历史证据回到智能分析。</div>
          </div>
        </div>
      </div>

      <div class="flow-card">
        <div class="flow-title"><span class="flow-tag g">动线 3 · 前期配置</span>导入厂内规范与模板 → 后续分析自动生效</div>
        <div class="chain">
          <div class="node">
            <div class="node-page">① 知识库</div>
            <div class="node-do">上传厂里现成的 SOP、检验标准、历史故障案例（PDF/Word/TXT）。</div>
          </div>
          <div class="arrow">+</div>
          <div class="node">
            <div class="node-page">② 技能库</div>
            <div class="node-do">启用内置排查套路，或按团队习惯新建固定汇报模板。</div>
          </div>
          <div class="arrow">+</div>
          <div class="node">
            <div class="node-page">③ 长期记忆</div>
            <div class="node-do">记录产线背景、个人汇报格式偏好与现场核查结论。</div>
          </div>
          <div class="arrow">→</div>
          <div class="node">
            <div class="node-page">④ 自动生效</div>
            <div class="node-do">之后每次在「智能分析」和「自动巡检」跑报告，系统都会自动检索知识库、套用技能并参考记忆。</div>
          </div>
        </div>
      </div>

      <div class="flow-card">
        <div class="flow-title"><span class="flow-tag g">动线 4 · 管理员维护</span>账号权限配置 + 模型定时更新</div>
        <div class="chain">
          <div class="node">
            <div class="node-page">① 用户与审计</div>
            <div class="node-do">开账号、分角色（只读/员工/主管/管理员）、限定可见车间、查操作审计日志。</div>
          </div>
          <div class="arrow">→</div>
          <div class="node">
            <div class="node-page">② 预测预警 · 重训计划</div>
            <div class="node-do">点顶部「重训计划与历史」，开启每周凌晨自动拉最新数据更新模型，查看历次准度记录。</div>
          </div>
        </div>
      </div>
    </section>

    <!-- ==================== 第二部分：8 个界面逐屏操作说明 ==================== -->
    <section>
      <h2 class="sec-t">二、8 个功能界面逐屏怎么用</h2>

      <!-- 1. ML 预测预警 -->
      <article class="screen-card" id="s1">
        <div class="screen-top">
          <h3>界面 01｜ML 预测预警（机台风险预警榜与效果看板）</h3>
          <span class="entry-pill">入口：页面右上角「ML 预测预警」</span>
        </div>
        <div class="how-grid">
          <div class="how-box">
            <strong>界面上看什么</strong>
            <ul>
              <li>顶部 4 张卡片（可切近 7/30 天）：看现场核查次数、真异常有效率、雷达巡检次数、定时重训开关状态。</li>
              <li>中间列表：按风险分从高到低排，展示机台号、产品型号、最近最低值、下卡预测/下界、规格下限和趋势标签（均值下漂、离散放大、几天触限）。</li>
              <li>页面底部：展示各检验项模型的历史回测准度参考。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>怎么筛、怎么操作</strong>
            <ul>
              <li>在搜索框输入机台号或料号，或点右侧按钮按检验项 / 风险等级快速过滤。</li>
              <li>点行末 <b>「AI 排查」</b>：自动带该机台参数跳转做单机专项分析。</li>
              <li>点行末 <b>「现场核查」</b>：选真异常 / 误报 / 已处置，填现场备注提交。</li>
              <li>确认真异常后点 <b>「生成 8D 初稿」</b>：自动生成 D1–D5 报告初稿。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>顶部按钮怎么用</strong>
            <ul>
              <li><b>重训计划与历史</b>：设置每天/每周定时自动更新模型，并查看历次训练时间与指标历史。</li>
              <li><b>刷新数据</b>：重新拉取当前预警列表与核查状态。</li>
              <li><b>拉取最新 MOM 重训</b>（主管/管理员）：手动立即用最新数据重训模型。</li>
            </ul>
          </div>
        </div>
        {ui_figure(u_wb, "界面 01 · ML 预测预警工作台")}
        <div class="link-line">界面联动：点「AI 排查」「生成 8D 初稿」→ 跳转「智能分析」；点「现场核查」→ 自动同步「长期记忆」并更新顶部成效卡片。</div>
      </article>

      <!-- 2. 智能分析 -->
      <article class="screen-card" id="s2">
        <div class="screen-top">
          <h3>界面 02｜智能分析（对话查数与自动报告）</h3>
          <span class="entry-pill">入口：默认首页 / 左侧「+ 新建分析」「智能分析」</span>
        </div>
        <div class="how-grid">
          <div class="how-box">
            <strong>怎么发起分析</strong>
            <ul>
              <li>在底部输入框直接打字提问（如“排查 G02022474 近期为何波动大”“汇总早班车间异常”）。</li>
              <li>也可以从「ML 预测预警」或「风险事件」点按钮，系统会自动把机台信息和问题描述填好并直接运行。</li>
              <li>左侧底部列出历史对话，随时点开回看。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>怎么看报告结果</strong>
            <ul>
              <li>顶部 6 张指标卡：一眼看核心数值（风险分、最近实测、预测值、规格下限等）。</li>
              <li>正文卡片：先给核心定性结论，再给同款产品机台对比表、批次核查与分步排查建议。</li>
              <li>底部附带本次参考的知识库或记忆提示。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>看完后怎么用</strong>
            <ul>
              <li>右上角操作：导出 Markdown 文档、直接打印 / 存 PDF、或把有价值的结论一键存入「长期记忆」。</li>
              <li>在当前对话底部可继续追问（如“这批货流向哪些工单”），不需要重开会话。</li>
            </ul>
          </div>
        </div>
        {ui_figure(u_rep, "界面 02 · 智能分析（以 G02022474 单机排查报告为例）")}
        <div class="link-line">界面联动：分析过程中自动调用「知识库」「技能库」「长期记忆」；检出的风险自动归档到「风险事件」。</div>
      </article>

      <!-- 3. 自动巡检 -->
      <article class="screen-card" id="s3">
        <div class="screen-top">
          <h3>界面 03｜自动巡检（定时任务与工作群推送）</h3>
          <span class="entry-pill">入口：左侧菜单「自动巡检」</span>
        </div>
        <div class="how-grid two">
          <div class="how-box">
            <strong>怎么新建巡检任务</strong>
            <ul>
              <li>点右上角 <b>「创建任务」</b>，填写任务名、场景（如 LED 封装）和分析要求。</li>
              <li>设定执行频率（每天固定时间如 08:00、每周指定星期、或按小时）与分析时间窗（如最近 24 小时 / 7 天）。</li>
              <li>粘贴企微 / 钉钉 / 飞书群机器人 Webhook 地址，可先点「测试推送」确认群里能收到。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>怎么防刷屏 &amp; 怎么管任务</strong>
            <ul>
              <li>勾选 <b>「ML 雷达触发」</b> 并设阈值（如 ≥55 分）：每次到点先快速扫一遍，全车间平稳就直接跳过不发群消息；只有检出高风险才运行深度分析并推送。</li>
              <li>列表里点开任务可看每次运行日志与完整报告，也可点右侧菜单手动「立即运行」、暂停或编辑。</li>
            </ul>
          </div>
        </div>
        {ui_figure(u_sch, "界面 03 · 自动质量巡检")}
        <div class="link-line">界面联动：每次巡检检出的新风险自动写入「风险事件」；命中与跳过次数同步计入「ML 预测预警」顶部成效卡片。</div>
      </article>

      <!-- 4. 风险事件 -->
      <article class="screen-card" id="s4">
        <div class="screen-top">
          <h3>界面 04｜风险事件（异常汇总与跟踪台账）</h3>
          <span class="entry-pill">入口：左侧菜单「风险事件」</span>
        </div>
        <div class="how-grid two">
          <div class="how-box">
            <strong>数据从哪来、怎么看</strong>
            <ul>
              <li>无需手动录入：「智能分析」和「自动巡检」发现的风险会自动汇总到这里。</li>
              <li>同一个对象的相同风险不会每天重复建新条目，会自动合并并累加右侧「出现次数」。</li>
              <li>顶部可按状态、严重程度（高/中/低）、场景或机台号筛选。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>怎么处理和跟进</strong>
            <ul>
              <li>点行末 <b>「查看详情」</b> 查看具体证据与来源分析记录。</li>
              <li>按现场处理进度更新状态：「待确认 → 跟踪中 → 已关闭 / 已忽略」。</li>
              <li>需要继续追查时，在详情里点 <b>「深入分析」</b>，自动带着历史证据跳回「智能分析」。</li>
            </ul>
          </div>
        </div>
        {ui_figure(u_rsk, "界面 04 · 风险事件台账")}
        <div class="link-line">界面联动：由「智能分析」「自动巡检」自动写入；点「深入分析」可一键回到「智能分析」接力追查。</div>
      </article>

      <!-- 5. 知识库 -->
      <article class="screen-card" id="s5">
        <div class="screen-top">
          <h3>界面 05｜知识库（上传厂内 SOP 与案例文档）</h3>
          <span class="entry-pill">入口：左侧菜单「知识库」</span>
        </div>
        <div class="how-grid two">
          <div class="how-box">
            <strong>怎么上传和管理</strong>
            <ul>
              <li>点右上角 <b>「上传文档」</b>，支持 PDF（含复杂表格、插图和扫描件中文 OCR）、Word、Markdown/TXT。</li>
              <li>上传时选择对应场景（如 LED 封装 / SMT）和类型（SOP / 历史案例），不同场景分开隔离。</li>
              <li>列表支持按关键词或语义问题搜索，随时可查看原文、替换或删除。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>传完之后怎么用</strong>
            <ul>
              <li>上传完就自动生效，平时提问不用再去手动勾选文件。</li>
              <li>当你在「智能分析」排查异常时，系统会自动检索匹配该场景的文档片段作为排查参考（不会替代当前批次实测数据）。</li>
            </ul>
          </div>
        </div>
        {ui_figure(u_kb, "界面 05 · 知识库")}
        <div class="link-line">界面联动：配置一次，后续「智能分析」与「自动巡检」给出排查建议时自动检索引用。</div>
      </article>

      <!-- 6. 技能库 -->
      <article class="screen-card" id="s6">
        <div class="screen-top">
          <h3>界面 06｜技能库（标准分析套路与模板）</h3>
          <span class="entry-pill">入口：左侧菜单「技能库」</span>
        </div>
        <div class="how-grid two">
          <div class="how-box">
            <strong>内置技能怎么用</strong>
            <ul>
              <li>系统默认内置 4 套分析技能（多机台横向对标排查、LED 推拉力专项过程审计、班次质量交接简报、良率突降五步排查法），状态为「生效中」时提问命中场景会自动套用。</li>
              <li>对任意技能可点「查看」看具体分析步骤，或点「复制改造」按本车间要求微调，也能「停用」「导出」。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>怎么添加自己的技能</strong>
            <ul>
              <li>点右上角 <b>「创建技能」</b>：可填表单自定义，或直接用一句话描述你想要的排查步骤/周报格式让 AI 帮你生成。</li>
              <li>点 <b>「安装技能」</b>：支持上传 `.md / .zip` 技能包。</li>
              <li>边界说明：技能只提供分析指令，涉及建定时任务等变更动作必须人工点批准才执行。</li>
            </ul>
          </div>
        </div>
        {ui_figure(u_skl, "界面 06 · 技能库")}
        <div class="link-line">界面联动：「智能分析」与「自动巡检」按问题自动加载匹配技能，规范分析步骤与报告排版。</div>
      </article>

      <!-- 7. 长期记忆 -->
      <article class="screen-card" id="s7">
        <div class="screen-top">
          <h3>界面 07｜长期记忆（现场核查经验与偏好管理）</h3>
          <span class="entry-pill">入口：左侧菜单「长期记忆」</span>
        </div>
        <div class="how-grid two">
          <div class="how-box">
            <strong>记忆从哪来</strong>
            <ul>
              <li><b>自动回流</b>：在「ML 预测预警」点「现场核查」并勾选同步记忆后，核查结论会自动写入这里（带 `ML 现场核查回流` 标签）。</li>
              <li><b>手动新增</b>：点右上角 <b>「新增记忆」</b>，录入个人汇报偏好（如“早班简报控制在 1 页纸内”）或产线近期检修背景。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>怎么生效、怎么维护</strong>
            <ul>
              <li><b>作用域区分</b>：「团队共享」全组分析时都能参考；「个人私有」只影响你自己的输出风格。</li>
              <li><b>48 小时降噪</b>：由误报/已处置回流的记忆会让对应机台 48 小时内不再重复告警。</li>
              <li>每条记忆都可随时点右侧「编辑」「停用」或「删除」，过期可清理。</li>
            </ul>
          </div>
        </div>
        {ui_figure(u_mem, "界面 07 · 长期记忆")}
        <div class="link-line">界面联动：接收「ML 预测预警」的核查结论与「智能分析」的沉淀记忆，并在下次分析与告警判断时自动生效。</div>
      </article>

      <!-- 8. 用户与审计 -->
      <article class="screen-card" id="s8">
        <div class="screen-top">
          <h3>界面 08｜用户与审计（账号、角色权限与操作日志）</h3>
          <span class="entry-pill">入口：左侧菜单「用户与审计」（仅管理员可见）</span>
        </div>
        <div class="how-grid">
          <div class="how-box">
            <strong>开账号与分角色</strong>
            <ul>
              <li>管理员新建账号并分配 4 种角色：<b>只读（viewer）</b>仅看报告、<b>分析员（analyst）</b>可提问核查、<b>主管（supervisor）</b>可配巡检与重训、<b>管理员（admin）</b>管用户与审计。</li>
              <li>可按人勾选允许访问的车间场景，实现数据隔离。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>密码与账号状态</strong>
            <ul>
              <li>新账号首次登录会强制修改初始密码；连续输错密码自动锁定防撞库。</li>
              <li>人员离职或调岗时，管理员可一键「停用」并踢出当前登录会话。</li>
            </ul>
          </div>
          <div class="how-box">
            <strong>查操作审计日志</strong>
            <ul>
              <li>切换到「审计日志」页签，可按用户、动作类型和时间筛选。</li>
              <li>登录登出、现场核查、改巡检计划、上传知识库、触发模型重训等操作均有完整记录。</li>
            </ul>
          </div>
        </div>
        <div class="link-line">说明：系统只读现有质检数据源，不写回生产系统单据，也不控制机台设备。</div>
      </article>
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
