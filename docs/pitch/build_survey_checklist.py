"""生成素雅商务版《Quality AI Copilot · 运营管理中心交流调研资料清单》：
1. Excel 表格（.xlsx，白底灰线素雅排版、无花哨色块、带状态下拉选框、A4 横向打印自适应）
2. 网页表单（.html，同款素雅公文表风、可勾选填纪要、一键打印存 PDF）
"""

from __future__ import annotations

from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
OUT_XLSX = HERE / "运营管理中心交流调研资料清单.xlsx"
OUT_HTML = HERE / "运营管理中心交流调研资料清单.html"

ROWS = [
    ("01", "指标与报表", "必拿", "核心质量 KPI 口径与红线", "运营考核关注指标（良率、不良率、一次合格率、报废/返工成本、客诉率）及预警阈值", "预测预警 / 成效看板", "运营管理中心 / 品质部"),
    ("02", "指标与报表", "必拿", "现行早报 / 周报 / 月报样本（2–3 份）", "可脱敏；用于对齐 AI 输出简报的结构和阅读习惯，避免二次改版", "技能库 / 智能分析", "运营管理中心"),
    ("03", "指标与报表", "必拿", "痛点最集中的 1–2 个车间 / 工序", "报废损失最大或人工查表写报告最耗时的产线，用于圈定首批试点范围", "试点范围界定", "运营管理中心 / 生产部"),
    ("04", "流程与模板", "必拿", "现行 8D / 异常改善报告模板 + 结案样例", "空白表单字段 + 1–2 份已结案样例，让一键生成初稿直接对齐公司正式格式", "一键生成 8D 初稿", "品质部 / QE"),
    ("05", "流程与模板", "必拿", "异常分级与工作群推送规则", "哪类风险推一线班组、哪类升级推主管/运营；企微/钉钉/飞书推送时间与免打扰要求", "自动巡检 / 群推送", "运营管理中心 / 生产部"),
    ("06", "流程与模板", "建议提供", "现有异常问题台账跟踪口径", "问题状态流转定义（待确认/跟进中/已关闭）及超期未闭环升级时限", "风险事件台账", "品质部 / 运营管理中心"),
    ("07", "规范与经验", "建议提供", "试点工序 SOP / 检验标准 / 排查指引", "3–5 份现行文档（PDF 含表格/扫描件、Word 均可），让 AI 按厂内规矩给排查建议", "知识库", "品质部 / 工艺工程部"),
    ("08", "规范与经验", "建议提供", "近 3–6 个月典型异常 / 客诉复盘案例", "3–5 个案例：含“抽检合格但流出”的漏检案例，以及高频误报场景", "知识库 / 预警调优", "品质部 / 客服部"),
    ("09", "规范与经验", "建议提供", "常见“正常磨合 / 免打扰”业务规则", "如换耗材（瓷嘴/钢网）、换线首件、保养后前几批的正常波动规律，用于降噪", "长期记忆（48h 降噪）", "工艺工程部 / 品质部"),
    ("10", "数据与安全", "必拿", "拟接入关联的数据源清单与对接人", "除现有 MOM 推拉力外，是否关联 MES 良率、IQC 来料批次、设备保养、客诉台账及只读接口人", "数据只读接入", "IT / 信息部"),
    ("11", "数据与安全", "必拿", "权限分级、车间隔离与脱敏红线", "各角色可见车间范围、需脱敏字段（客户名/条码/单价）、内网部署与审计要求", "用户与审计", "运营管理中心 / IT"),
    ("12", "试点与验收", "会上敲定", "首批试点车间与核心试用人名单", "确定 1 个试跑车间 + 2–3 位种子用户（一线质量、车间主管、运营接口人）", "2 周试跑推进", "运营管理中心 / 车间"),
    ("13", "试点与验收", "会上敲定", "试点 2 周验收评估指标", "约定真异常拦截率 / 误报率上限、单次排查与写 8D 省时目标、早班推送采纳率", "首页成效看板口径", "运营管理中心"),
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

    # Clean monochrome corporate formats
    f_title = wb.add_format({"bold": True, "font_size": 15, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#FFFFFF", "align": "left", "valign": "vcenter", "bottom": 2, "bottom_color": "#111827"})
    f_sub = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#4B5563", "bg_color": "#F9FAFB", "align": "left", "valign": "vcenter", "border": 1, "border_color": "#D1D5DB"})
    f_th = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#F3F4F6", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#9CA3AF"})
    f_c = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#1F2937", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_cb = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_l = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#374151", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_lb = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})

    # Sheet 1: Full Checklist
    ws = wb.add_worksheet("调研资料收集清单")
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.set_row(0, 32)
    ws.merge_range("A1:J1", "Quality AI Copilot · 运营管理中心交流调研资料清单", f_title)
    ws.set_row(1, 24)
    ws.merge_range("A2:J2", "调研日期：2026-__-__    |    参会部门：运营管理中心 / 品质部 / IT    |    运营对接人：__________    |    说明：所有样本均可脱敏提供", f_sub)

    headers = ["序号", "分类", "优先级", "需提供资料 / 确认事项", "具体内容说明", "对应系统模块", "配合部门", "提供状态", "对接人", "预计提供日期 / 备注"]
    widths = [6, 13, 10, 26, 40, 18, 17, 11, 11, 22]
    ws.set_row(2, 26)
    for ci, (h, w) in enumerate(zip(headers, widths)):
        ws.write(2, ci, h, f_th)
        ws.set_column(ci, ci, w)
    ws.freeze_panes(3, 0)

    for ri, (num, cat, prio, item, detail, mod, dept) in enumerate(ROWS, start=3):
        ws.set_row(ri, 38)
        ws.write(ri, 0, num, f_c)
        ws.write(ri, 1, cat, f_c)
        ws.write(ri, 2, prio, f_cb if prio == "必拿" else f_c)
        ws.write(ri, 3, item, f_lb)
        ws.write(ri, 4, detail, f_l)
        ws.write(ri, 5, mod, f_c)
        ws.write(ri, 6, dept, f_c)
        ws.write(ri, 7, "待提供", f_c)
        ws.write(ri, 8, "", f_c)
        ws.write(ri, 9, "", f_l)

    ws.data_validation(f"H4:H{3 + len(ROWS)}", {"validate": "list", "source": ["待提供", "部分提供", "已提供", "暂不需要"]})

    # Sheet 2: Pre-meeting Top 5
    ws2 = wb.add_worksheet("会前先带5样速查")
    ws2.set_landscape()
    ws2.fit_to_pages(1, 1)
    ws2.set_row(0, 30)
    ws2.merge_range("A1:D1", "会前沟通精简清单（建议先带以下 5 项参会）", f_title)
    ws2.set_row(1, 26)
    for ci, (h, w) in enumerate(zip(["序号", "建议会前准备的资料", "主要用途", "准备状态"], [8, 44, 38, 14])):
        ws2.write(1, ci, h, f_th)
        ws2.set_column(ci, ci, w)
    for ri, (n, t, u) in enumerate(PRE_MEETING, start=2):
        ws2.set_row(ri, 30)
        ws2.write(ri, 0, n, f_c)
        ws2.write(ri, 1, t, f_lb)
        ws2.write(ri, 2, u, f_l)
        ws2.write(ri, 3, "待准备", f_c)
    ws2.data_validation(f"D3:D{2 + len(PRE_MEETING)}", {"validate": "list", "source": ["待准备", "已准备"]})

    wb.close()
    return OUT_XLSX


def build_html() -> Path:
    rows_html = "\n".join(
        f"""
        <tr>
          <td class="tc"><input type="checkbox" class="chk" onchange="syncCount()" /></td>
          <td class="tc num">{num}</td>
          <td class="tc cat">{cat}</td>
          <td class="tc {'prio-b' if prio == '必拿' else 'prio'}">{prio}</td>
          <td class="item"><strong>{item}</strong><div class="sub">{detail}</div></td>
          <td class="tc">{mod}</td>
          <td class="tc">{dept}</td>
          <td contenteditable="true" class="edit" data-ph="对接人 / 日期 / 纪要"></td>
        </tr>
        """
        for num, cat, prio, item, detail, mod, dept in ROWS
    )

    pre_html = "".join(f'<li><strong>{t}</strong>（{u}）</li>' for _, t, u in PRE_MEETING)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>运营管理中心交流调研资料清单</title>
  <style>
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; background: #f5f5f5; color: #111827;
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      font-size: 13px; line-height: 1.55;
    }}
    .wrap {{ max-width: 1140px; margin: 24px auto 48px; padding: 0 20px; }}
    .sheet {{
      background: #fff; border: 1px solid #d1d5db; padding: 28px 30px;
    }}
    .top {{
      display: flex; justify-content: space-between; align-items: flex-end;
      flex-wrap: wrap; gap: 12px; padding-bottom: 12px; border-bottom: 2px solid #111827;
      margin-bottom: 14px;
    }}
    .top h1 {{ margin: 0 0 4px; font-size: 20px; font-weight: 700; color: #111827; }}
    .top p {{ margin: 0; font-size: 12.5px; color: #6b7280; }}
    .actions {{ display: flex; gap: 10px; align-items: center; }}
    .stat {{ font-size: 12.5px; color: #374151; }}
    .btn {{
      border: 1px solid #374151; background: #fff; color: #111827;
      border-radius: 4px; padding: 5px 12px; font-size: 12.5px; cursor: pointer;
    }}
    .btn:hover {{ background: #f3f4f6; }}

    .meta {{
      display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px;
      padding: 8px 0 14px; font-size: 12.5px; color: #374151;
    }}
    .meta span[contenteditable] {{
      display: inline-block; min-width: 88px; border-bottom: 1px solid #9ca3af;
      color: #111827; outline: none;
    }}

    table {{ width: 100%; border-collapse: collapse; margin-bottom: 18px; }}
    th, td {{ border: 1px solid #d1d5db; padding: 8px 10px; vertical-align: middle; }}
    th {{ background: #f3f4f6; color: #111827; font-weight: 700; font-size: 12.5px; white-space: nowrap; }}
    tbody tr.done {{ color: #9ca3af; background: #fafafa; }}
    .tc {{ text-align: center; }}
    .chk {{ width: 15px; height: 15px; cursor: pointer; accent-color: #111827; }}
    .num {{ color: #6b7280; }}
    .cat {{ white-space: nowrap; color: #374151; }}
    .prio-b {{ font-weight: 700; color: #111827; white-space: nowrap; }}
    .prio {{ color: #6b7280; white-space: nowrap; }}
    .item strong {{ display: block; color: #111827; font-size: 13px; margin-bottom: 2px; }}
    .item .sub {{ font-size: 12px; color: #4b5563; }}
    .edit {{ min-width: 150px; font-size: 12px; outline: none; }}
    .edit:empty:before {{ content: attr(data-ph); color: #9ca3af; }}

    .pre-box {{
      border: 1px solid #d1d5db; background: #fafafa; padding: 12px 16px;
    }}
    .pre-box h3 {{ margin: 0 0 6px; font-size: 13px; color: #111827; }}
    .pre-box ol {{ margin: 0; padding-left: 20px; font-size: 12.5px; color: #374151; }}
    .pre-box li {{ margin-bottom: 3px; }}

    @media print {{
      @page {{ size: A4 landscape; margin: 10mm; }}
      body {{ background: #fff; }}
      .wrap {{ margin: 0; padding: 0; max-width: none; }}
      .sheet {{ border: none; padding: 0; }}
      .no-print {{ display: none !important; }}
      th, .pre-box {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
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
          <p>所有样本均可脱敏提供，仅用于系统只读对接、报告模板对齐与首批试点配置</p>
        </div>
        <div class="actions no-print">
          <span class="stat" id="cnt">已勾选 0 / {len(ROWS)}</span>
          <button class="btn" type="button" onclick="window.print()">打印 / 导出 PDF</button>
        </div>
      </div>

      <div class="meta">
        <div>调研日期：<span contenteditable="true">2026-12-</span></div>
        <div>参会部门：<span contenteditable="true">运营管理中心 / 品质 / IT</span></div>
        <div>运营对接人：<span contenteditable="true"></span></div>
        <div>项目对接人：<span contenteditable="true"></span></div>
      </div>

      <table>
        <thead>
          <tr>
            <th style="width:42px">勾选</th>
            <th style="width:44px">序号</th>
            <th style="width:92px">分类</th>
            <th style="width:72px">优先级</th>
            <th>需提供资料 / 确认事项及说明</th>
            <th style="width:128px">对应系统模块</th>
            <th style="width:128px">配合部门</th>
            <th style="width:168px">对接人 / 日期 / 纪要</th>
          </tr>
        </thead>
        <tbody>
          {rows_html}
        </tbody>
      </table>

      <div class="pre-box">
        <h3>会前可先发对方的精简 5 项清单：</h3>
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
      document.getElementById('cnt').textContent = '已勾选 ' + done + ' / ' + chks.length;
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
