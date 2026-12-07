"""生成素雅商务版《运营管理中心交流调研·资料与数据需求清单.xlsx》
聚焦运营管理中心自身掌握的经营指标、质量成本、现行报表、客诉台账、重点产品优先级与试点口径（不混入 IT 底层设备数采项）。
"""

from __future__ import annotations

from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
OUT_XLSX = HERE / "质量AI数据需求清单.xlsx"

OPS_ROWS = [
    (
        "01",
        "必拿",
        "各车间质量 KPI 目标与红线标准",
        "按车间/工序/产品线的目标良率、不良率红线、一次合格率及预警阈值口径",
        "对齐系统风险预警红线与首页看板达标判断",
        "Excel / 考核口径表",
    ),
    (
        "02",
        "必拿",
        "现行运营质量报表样本（2–3 份）",
        "日常质量早报、周报、月度经营分析会质量页（可脱敏）",
        "直接配进「技能库」模板，让 AI 输出格式贴合管理层阅读习惯",
        "Excel / PPT / Word",
    ),
    (
        "03",
        "必拿",
        "质量损失与成本统计（报废 / 返工 / 客诉）",
        "近 3–6 个月各车间报废、返工、退换货或索赔汇总统计（金额可脱敏或给区间/占比）",
        "定位损失最大的优先试点车间，并作为后续成效复盘的对比基准",
        "Excel 汇总表",
    ),
    (
        "04",
        "必拿",
        "重点产品 / 重点客户 / 高风险订单优先级",
        "近期大客户重点机型、高价值产品、新导入量产型号清单（客户名可编码脱敏）",
        "为高优先级产品设置更高预警权重，重点保障不流出异常",
        "Excel 清单",
    ),
    (
        "05",
        "必拿",
        "异常分级、汇报与升级规则",
        "哪类异常只发一线班组、哪类升级报主管/运营；企微/钉钉推送时间点与闭环时限",
        "配置「自动巡检」推送策略与「风险事件」超期跟踪规则",
        "制度文档 / 口头确认",
    ),
    (
        "06",
        "建议提供",
        "近期客诉 / 退货 / 市场质量反馈台账",
        "近 3–6 个月重点客诉汇总（涉及型号、现象、根因大类、处理周期，可脱敏）",
        "沉淀进「知识库」并对照产线预警记录，验证能否提前拦截流出风险",
        "Excel 台账",
    ),
    (
        "07",
        "会上敲定",
        "首批试点范围、对接人与验收口径",
        "确定 1 个试跑车间、2–3 位试用对接人，以及 2 周试跑验收看哪 2–3 个指标",
        "推进 2 周低风险试跑，并统一顶部「成效看板」复盘标准",
        "会议纪要确认",
    ),
]


def build_xlsx() -> Path:
    wb = xlsxwriter.Workbook(str(OUT_XLSX))

    # Strict monochrome corporate formats
    f_title = wb.add_format({"bold": True, "font_size": 15, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#FFFFFF", "align": "left", "valign": "vcenter", "bottom": 2, "bottom_color": "#111827"})
    f_sub = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#4B5563", "bg_color": "#F9FAFB", "align": "left", "valign": "vcenter", "border": 1, "border_color": "#D1D5DB"})
    f_th = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#F3F4F6", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#9CA3AF"})
    f_c = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#1F2937", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_cb = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_l = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#374151", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_lb = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})

    ws = wb.add_worksheet("运营管理中心需提供数据")
    ws.set_landscape()
    ws.fit_to_pages(1, 1)
    ws.set_row(0, 32)
    ws.merge_range("A1:I1", "Quality AI Copilot · 运营管理中心需提供的数据与资料清单", f_title)
    ws.set_row(1, 24)
    ws.merge_range("A2:I2", "说明：本表仅列出运营管理中心侧掌握的经营/指标/报表/客诉与管理规则资料（所有敏感字段均可脱敏或用编码替代）", f_sub)

    headers = [
        "序号",
        "优先级",
        "需提供的数据 / 资料",
        "具体内容说明",
        "拿到后的用途",
        "建议格式",
        "提供状态",
        "对接人",
        "预计提供日期 / 备注",
    ]
    widths = [6, 10, 26, 40, 34, 16, 11, 12, 22]
    ws.set_row(2, 26)
    for ci, (h, w) in enumerate(zip(headers, widths)):
        ws.write(2, ci, h, f_th)
        ws.set_column(ci, ci, w)
    ws.freeze_panes(3, 0)

    for ri, (num, prio, name, detail, usage, fmt) in enumerate(OPS_ROWS, start=3):
        ws.set_row(ri, 44)
        ws.write(ri, 0, num, f_c)
        ws.write(ri, 1, prio, f_cb if prio == "必拿" else f_c)
        ws.write(ri, 2, name, f_lb)
        ws.write(ri, 3, detail, f_l)
        ws.write(ri, 4, usage, f_l)
        ws.write(ri, 5, fmt, f_c)
        ws.write(ri, 6, "待提供", f_c)
        ws.write(ri, 7, "", f_c)
        ws.write(ri, 8, "", f_l)

    ws.data_validation(f"G4:G{3 + len(OPS_ROWS)}", {"validate": "list", "source": ["待提供", "部分提供", "已提供", "暂不提供"]})

    wb.close()
    return OUT_XLSX


if __name__ == "__main__":
    p = build_xlsx()
    print(f"Generated: {p} ({p.stat().st_size:,} bytes)")
