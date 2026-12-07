"""生成《Quality AI Copilot · 运营管理中心交流调研资料清单》：
1. 可直接发给运营填报与跟进的 Excel 表格（.xlsx，带下拉状态、色块优先级、A4 横向打印排版）
2. 可现场勾选记录并一键打印存 PDF 的网页表单（.html）
"""

from __future__ import annotations

from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
OUT_XLSX = HERE / "运营管理中心交流调研资料清单.xlsx"
OUT_HTML = HERE / "运营管理中心交流调研资料清单.html"

ROWS = [
    # (id, category, priority, item, detail, module, owner_dept)
    ("01", "一、指标与报表", "必拿", "核心质量 KPI 口径与红线", "运营考核关注指标（良率、不良率、一次合格率、报废/返工成本、客诉率）及预警阈值", "预测预警 / 成效看板", "运营管理中心 / 品质部"),
    ("02", "一、指标与报表", "必拿", "现行早报 / 周报 / 月报样本（2–3 份）", "可脱敏；用于对齐 AI 输出简报的结构和阅读习惯，避免二次改版", "技能库 / 智能分析", "运营管理中心"),
    ("03", "一、指标与报表", "必拿", "痛点最集中的 1–2 个车间 / 工序", "报废损失最大或人工查表写报告最耗时的产线，用于圈定首批试点范围", "试点范围界定", "运营管理中心 / 生产部"),
    ("04", "二、流程与模板", "必拿", "现行 8D / 异常改善报告模板 + 结案样例", "空白表单字段 + 1–2 份已结案样例，让一键生成初稿直接对齐公司正式格式", "一键生成 8D 初稿", "品质部 / QE"),
    ("05", "二、流程与模板", "必拿", "异常分级与工作群推送规则", "哪类风险推一线班组、哪类升级推主管/运营；企微/钉钉/飞书推送时间与免打扰要求", "自动巡检 / 群推送", "运营管理中心 / 生产部"),
    ("06", "二、流程与模板", "建议提供", "现有异常问题台账跟踪口径", "问题状态流转定义（待确认/跟进中/已关闭）及超期未闭环升级时限", "风险事件台账", "品质部 / 运营管理中心"),
    ("07", "三、规范与经验", "建议提供", "试点工序 SOP / 检验标准 / 排查指引", "3–5 份现行文档（PDF 含表格/扫描件、Word 均可），让 AI 按厂内规矩给排查建议", "知识库", "品质部 / 工艺工程部"),
    ("08", "三、规范与经验", "建议提供", "近 3–6 个月典型异常 / 客诉复盘案例", "3–5 个案例：含“抽检合格但流出”的漏检案例，以及高频误报场景", "知识库 / 预警调优", "品质部 / 客服部"),
    ("09", "三、规范与经验", "建议提供", "常见“正常磨合 / 免打扰”业务规则", "如换耗材（瓷嘴/钢网）、换线首件、保养后前几批的正常波动规律，用于降噪", "长期记忆（48h 降噪）", "工艺工程部 / 品质部"),
    ("10", "四、数据与安全", "必拿", "拟接入关联的数据源清单与对接人", "除现有 MOM 推拉力外，是否关联 MES 良率、IQC 来料批次、设备保养、客诉台账及只读接口人", "数据只读接入", "IT / 信息部"),
    ("11", "四、数据与安全", "必拿", "权限分级、车间隔离与脱敏红线", "各角色可见车间范围、需脱敏字段（客户名/条码/单价）、内网部署与审计要求", "用户与审计", "运营管理中心 / IT"),
    ("12", "五、试点与验收", "会上敲定", "首批试点车间与核心试用人名单", "确定 1 个试跑车间 + 2–3 位种子用户（一线质量、车间主管、运营接口人）", "2 周试跑推进", "运营管理中心 / 车间"),
    ("13", "五、试点与验收", "会上敲定", "试点 2 周验收评估指标", "约定真异常拦截率 / 误报率上限、单次排查与写 8D 省时目标、早班推送采纳率", "首页成效看板口径", "运营管理中心"),
]

PRE_MEETING = [
    ("1", "现有质量早报 / 周报样本 1–2 份（可脱敏）", "对齐 AI 报告排版与指标口径"),
    ("2", "公司现行 8D / 异常改善报告模板 1 份", "对齐一键生成 8D 初稿字段"),
    ("3", "重点试点工序的 SOP / 检验规范 2–3 份", "直接导入知识库验证排查效果"),
    ("4", "近半年 2–3 个典型质量异常复盘案例", "验证系统预警与对比排查能力"),
    ("5", "建议试点车间、关注指标口径及 IT 对接人名单", "会上敲定 2 周试跑范围与数据权限"),
]


def build_xlsx() -> Path:
    wb = xlsxwriter.Workbook(str(OUT_XLSX))

    # Formats
    f_title = wb.add_format({"bold": True, "font_size": 16, "font_name": "Microsoft YaHei", "font_color": "#FFFFFF", "bg_color": "#0F2942", "align": "left", "valign": "vcenter", "indent": 1})
    f_sub = wb.add_format({"font_size": 10.5, "font_name": "Microsoft YaHei", "font_color": "#1E293B", "bg_color": "#EFF6FF", "align": "left", "valign": "vcenter", "border": 1, "border_color": "#CBD5E1"})
    f_th = wb.add_format({"bold": True, "font_size": 10.5, "font_name": "Microsoft YaHei", "font_color": "#FFFFFF", "bg_color": "#1E3A5F", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#CBD5E1"})
    f_c = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#1E293B", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#E2E8F0"})
    f_l = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#1E293B", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#E2E8F0"})
    f_lb = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#0F2942", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#E2E8F0"})
    f_cat = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#1E3A5F", "bg_color": "#F8FAFC", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#E2E8F0"})
    f_p_must = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#B91C1C", "bg_color": "#FEE2E2", "align": "center", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_p_rec = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#1D4ED8", "bg_color": "#DBEAFE", "align": "center", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_p_meet = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#B45309", "bg_color": "#FEF3C7", "align": "center", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_status = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#475569", "bg_color": "#FFFBEB", "align": "center", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})

    # ---------------- Sheet 1: Full Checklist ----------------
    ws = wb.add_worksheet("调研资料收集清单")
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.set_row(0, 36)
    ws.merge_range("A1:J1", "Quality AI Copilot · 运营管理中心交流调研资料清单", f_title)
    ws.set_row(1, 24)
    ws.merge_range("A2:J2", "调研日期：2026-__-__    ｜    参会部门：运营管理中心 / 品质部 / IT    ｜    运营对接人：__________    ｜    说明：所有样本均可脱敏，仅用于系统只读对接与规则配置", f_sub)

    headers = ["序号", "分类", "优先级", "需提供资料 / 确认事项", "具体内容说明", "对应系统模块", "建议配合部门", "提供状态", "对接人", "预计提供日期 / 备注"]
    widths = [6, 15, 10, 26, 40, 18, 17, 11, 11, 22]
    ws.set_row(2, 28)
    for ci, (h, w) in enumerate(zip(headers, widths)):
        ws.write(2, ci, h, f_th)
        ws.set_column(ci, ci, w)
    ws.freeze_panes(3, 0)

    for ri, (num, cat, prio, item, detail, mod, dept) in enumerate(ROWS, start=3):
        ws.set_row(ri, 40)
        ws.write(ri, 0, num, f_c)
        ws.write(ri, 1, cat, f_cat)
        pf = f_p_must if prio == "必拿" else (f_p_rec if prio == "建议提供" else f_p_meet)
        ws.write(ri, 2, prio, pf)
        ws.write(ri, 3, item, f_lb)
        ws.write(ri, 4, detail, f_l)
        ws.write(ri, 5, mod, f_c)
        ws.write(ri, 6, dept, f_c)
        ws.write(ri, 7, "待提供", f_status)
        ws.write(ri, 8, "", f_c)
        ws.write(ri, 9, "", f_l)

    # Dropdown validation for status column
    ws.data_validation(f"H4:H{3 + len(ROWS)}", {"validate": "list", "source": ["待提供", "部分提供", "已提供", "暂不需要"]})

    # ---------------- Sheet 2: Pre-meeting Top 5 ----------------
    ws2 = wb.add_worksheet("会前先带5样速查")
    ws2.set_landscape()
    ws2.fit_to_pages(1, 1)
    ws2.set_row(0, 34)
    ws2.merge_range("A1:D1", "会前沟通精简清单（建议先带这 5 样到会上看）", f_title)
    ws2.set_row(1, 26)
    for ci, (h, w) in enumerate(zip(["序号", "建议会前准备的资料", "主要用途", "准备状态"], [8, 44, 38, 14])):
        ws2.write(1, ci, h, f_th)
        ws2.set_column(ci, ci, w)
    for ri, (n, t, u) in enumerate(PRE_MEETING, start=2):
        ws2.set_row(ri, 32)
        ws2.write(ri, 0, n, f_c)
        ws2.write(ri, 1, t, f_lb)
        ws2.write(ri, 2, u, f_l)
        ws2.write(ri, 3, "待准备", f_status)
    ws2.data_validation(f"D3:D{2 + len(PRE_MEETING)}", {"validate": "list", "source": ["待准备", "已准备"]})

    wb.close()
    return OUT_XLSX


def build_html() -> Path:
    prio_cls = {"必拿": "p-must", "建议提供": "p-rec", "会上敲定": "p-meet"}
    rows_html = "\n".join(
        f"""
        <tr>
          <td class="tc"><input type="checkbox" class="chk" onchange="syncCount()" /></td>
          <td class="tc num">{num}</td>
          <td class="cat">{cat}</td>
          <td class="tc"><span class="pill {prio_cls[prio]}">{prio}</span></td>
          <td class="item"><strong>{item}</strong><div class="sub">{detail}</div></td>
          <td class="tc mod">{mod}</td>
          <td class="tc dept">{dept}</td>
          <td contenteditable="true" class="edit" data-ph="填对接人 / 日期 / 纪要"></td>
        </tr>
        """
        for num, cat, prio, item, detail, mod, dept in ROWS
    )

    pre_html = "".join(
        f'<li><strong>{t}</strong><span>（{u}）</span></li>' for _, t, u in PRE_MEETING
    )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>运营管理中心交流调研资料清单</title>
  <style>
    :root {{
      --navy: #0f2942;
      --blue: #2563eb;
      --ink: #1e293b;
      --muted: #64748b;
      --line: #cbd5e1;
      --bg: #f8fafc;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; background: var(--bg); color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      font-size: 13px; line-height: 1.55;
    }}
    .wrap {{ max-width: 1160px; margin: 24px auto 48px; padding: 0 20px; }}
    .sheet {{
      background: #fff; border: 1px solid var(--line); border-radius: 12px;
      padding: 24px 26px; box-shadow: 0 4px 20px rgba(15, 23, 42, 0.05);
    }}
    .top {{
      display: flex; justify-content: space-between; align-items: flex-start;
      flex-wrap: wrap; gap: 12px; padding-bottom: 14px; border-bottom: 2px solid var(--navy);
      margin-bottom: 14px;
    }}
    .top h1 {{ margin: 0 0 4px; font-size: 21px; color: var(--navy); }}
    .top p {{ margin: 0; font-size: 12.5px; color: var(--muted); }}
    .actions {{ display: flex; gap: 8px; align-items: center; }}
    .stat {{
      font-size: 12.5px; font-weight: 700; color: var(--blue);
      background: #eff6ff; padding: 5px 12px; border-radius: 999px;
    }}
    .btn {{
      border: 1px solid var(--line); background: var(--navy); color: #fff;
      border-radius: 8px; padding: 6px 14px; font-size: 12.5px; font-weight: 600; cursor: pointer;
    }}
    .btn:hover {{ background: #1e3a5f; }}

    .meta {{
      display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px;
      background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px;
      padding: 10px 14px; margin-bottom: 16px; font-size: 12.5px;
    }}
    .meta label {{ color: var(--muted); font-weight: 600; margin-right: 4px; }}
    .meta span[contenteditable] {{
      display: inline-block; min-width: 90px; border-bottom: 1px dashed #94a3b8;
      color: var(--navy); font-weight: 600; outline: none;
    }}

    table {{ width: 100%; border-collapse: collapse; margin-bottom: 18px; }}
    th, td {{ border: 1px solid #dbe2ea; padding: 9px 10px; vertical-align: middle; }}
    th {{ background: #0f2942; color: #fff; font-weight: 700; font-size: 12.5px; white-space: nowrap; }}
    tbody tr:nth-child(even) {{ background: #fafcff; }}
    tbody tr.done {{ opacity: 0.62; background: #f0fdf4; }}
    .tc {{ text-align: center; }}
    .chk {{ width: 16px; height: 16px; cursor: pointer; accent-color: #059669; }}
    .num {{ font-weight: 700; color: var(--muted); }}
    .cat {{ font-weight: 700; color: var(--navy); white-space: nowrap; }}
    .item strong {{ display: block; color: var(--navy); font-size: 13px; margin-bottom: 2px; }}
    .item .sub {{ font-size: 12px; color: var(--muted); }}
    .mod, .dept {{ font-size: 12px; color: #334155; }}
    .pill {{
      display: inline-block; padding: 2px 8px; border-radius: 999px;
      font-size: 11.5px; font-weight: 700; white-space: nowrap;
    }}
    .p-must {{ background: #fee2e2; color: #b91c1c; }}
    .p-rec {{ background: #dbeafe; color: #1d4ed8; }}
    .p-meet {{ background: #fef3c7; color: #b45309; }}
    .edit {{ min-width: 150px; font-size: 12px; outline: none; background: #fffdf5; }}
    .edit:empty:before {{ content: attr(data-ph); color: #94a3b8; }}

    .pre-box {{
      background: #f0f9ff; border: 1px solid #bae6fd; border-radius: 10px;
      padding: 13px 16px;
    }}
    .pre-box h3 {{ margin: 0 0 8px; font-size: 13.5px; color: var(--navy); }}
    .pre-box ol {{ margin: 0; padding-left: 20px; font-size: 12.5px; }}
    .pre-box li {{ margin-bottom: 4px; }}
    .pre-box span {{ color: var(--muted); }}

    @media print {{
      @page {{ size: A4 landscape; margin: 10mm; }}
      body {{ background: #fff; }}
      .wrap {{ margin: 0; padding: 0; max-width: none; }}
      .sheet {{ border: none; box-shadow: none; padding: 0; }}
      .no-print {{ display: none !important; }}
      th, .pill, .pre-box, .meta {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
      .edit:empty:before {{ content: ""; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="sheet">
      <div class="top">
        <div>
          <h1>Quality AI Copilot · 运营管理中心交流调研资料清单</h1>
          <p>所有样本均可脱敏提供，仅用于系统只读对接、报告模板对齐与首批试点规则配置（可直接勾选并在最右列录入会议纪要）</p>
        </div>
        <div class="actions no-print">
          <span class="stat" id="cnt">已完成 0 / {len(ROWS)}</span>
          <button class="btn" type="button" onclick="window.print()">打印 / 导出 A4 PDF</button>
        </div>
      </div>

      <div class="meta">
        <div><label>调研日期：</label><span contenteditable="true">2026-12-</span></div>
        <div><label>参会部门：</label><span contenteditable="true">运营管理中心 / 品质 / IT</span></div>
        <div><label>运营对接人：</label><span contenteditable="true"></span></div>
        <div><label>项目对接人：</label><span contenteditable="true"></span></div>
      </div>

      <table>
        <thead>
          <tr>
            <th style="width:42px">勾选</th>
            <th style="width:44px">序号</th>
            <th style="width:118px">分类</th>
            <th style="width:76px">优先级</th>
            <th>需提供资料 / 确认事项及说明</th>
            <th style="width:128px">对应系统模块</th>
            <th style="width:126px">建议配合部门</th>
            <th style="width:170px">对接人 / 日期 / 纪要</th>
          </tr>
        </thead>
        <tbody>
          {rows_html}
        </tbody>
      </table>

      <div class="pre-box">
        <h3>会前可先发对方的「精简 5 样」速查（直接复制发企微 / 钉钉）：</h3>
        <ol>{pre_html}</ol>
      </div>
    </div>
  </div>
  <script>
    function syncCount() {{
      const chks = Array.from(document.querySelectorAll('.chk'));
      let done = 0;
      chks.forEach(c => {{
        c.closest('tr').classList.toggle('done', c.checked);
        if (c.checked) done++;
      }});
      document.getElementById('cnt').textContent = '已完成 ' + done + ' / ' + chks.length;
    }}
  </script>
</body>
</html>
"""
    OUT_HTML.write_text(html, encoding="utf-8")
    return OUT_HTML


if __name__ == "__main__":
    p1 = build_xlsx()
    p2 = build_html()
    print(f"Generated: {p1} ({p1.stat().st_size:,} bytes)")
    print(f"Generated: {p2} ({p2.stat().st_size:,} bytes)")
