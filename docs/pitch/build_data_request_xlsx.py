"""生成素雅商务版《运营管理中心交流调研·数据与知识库资料清单.xlsx》
涵盖：一、运营经营指标与管理数据（01–05）；二、SOP、8D 模板与知识库/记忆资料（06–09）；三、试点确认（10）。
严格黑白灰素雅公文排版，A4 横向打印自适应，带提供状态下拉选框。
"""

from __future__ import annotations

from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
OUT_XLSX = HERE / "质量AI数据需求清单.xlsx"

OPS_ROWS = [
    # (no, group, priority, name, detail, usage, format_hint)
    (
        "01",
        "经营与指标数据",
        "必拿",
        "各车间质量 KPI 目标与红线标准",
        "按车间/工序/产品线的目标良率、不良率红线、一次合格率及预警阈值口径",
        "对齐系统风险预警红线与首页看板达标判断",
        "Excel / 口径表",
    ),
    (
        "02",
        "经营与指标数据",
        "必拿",
        "现行运营质量报表样本（2–3 份）",
        "日常质量早报、周报、月度经营分析会质量页（可脱敏）",
        "直接配进「技能库」模板，让 AI 报告贴合管理层阅读习惯",
        "Excel / PPT / Word",
    ),
    (
        "03",
        "经营与指标数据",
        "必拿",
        "质量损失与成本统计（报废 / 返工 / 客诉）",
        "近 3–6 个月各车间报废、返工、退换货或索赔汇总（金额可脱敏或给占比）",
        "定位损失最大的优先试点车间，并作为试点复盘对比基准",
        "Excel 汇总表",
    ),
    (
        "04",
        "经营与指标数据",
        "必拿",
        "重点产品 / 重点客户 / 高风险订单优先级",
        "近期大客户重点机型、高价值产品、新导入量产型号清单（客户名可脱敏）",
        "为高优先级产品提高预警关注权重，重点防流出",
        "Excel 清单",
    ),
    (
        "05",
        "经营与指标数据",
        "必拿",
        "异常分级、汇报与升级规则",
        "哪类异常推一线班组、哪类升级报主管/运营；企微/钉钉推送时间与闭环时限",
        "配置「自动巡检」推送策略与「风险事件」超期跟踪规则",
        "制度文档 / 确认",
    ),
    (
        "06",
        "SOP 与知识库资料",
        "必拿",
        "试点工序现行 SOP 与检验标准（3–5 份）",
        "现行作业指导书、检验规范、异常排查指引（PDF 含表格/扫描件、Word 均可）",
        "上传进「知识库」，让 AI 排查异常和写根因时严格按厂内规矩给建议",
        "PDF / Word / TXT",
    ),
    (
        "07",
        "SOP 与知识库资料",
        "必拿",
        "现行 8D / 异常改善报告模板 + 结案样例",
        "公司正式 8D / CAR 空白表单 + 1–2 份已结案样例（可脱敏）",
        "对齐「一键生成 8D 初稿」字段，生成后微调即可正式流转",
        "Word / Excel / PDF",
    ),
    (
        "08",
        "SOP 与知识库资料",
        "建议提供",
        "近 3–6 个月典型质量异常与客诉复盘案例",
        "3–5 份复盘记录：含流出客诉/批量返工案例，以及高频误报场景（可脱敏）",
        "沉淀进「知识库」作为历史案例参考，并验证系统提前拦截效果",
        "PPT / Word / Excel",
    ),
    (
        "09",
        "SOP 与知识库资料",
        "建议提供",
        "常见“正常磨合 / 免打扰”经验规则",
        "如换耗材（瓷嘴/钢网）、换线首件试产、设备保养后前几批的正常波动规律",
        "预先写入「长期记忆」，开启 48 小时自动降噪，减少现场误报打扰",
        "文档 / 口头整理",
    ),
    (
        "10",
        "试点推进确认",
        "会上敲定",
        "首批试点范围、对接人与 2 周验收口径",
        "确定 1 个试跑车间、2–3 位试用对接人，以及 2 周试跑复盘看哪 2–3 个指标",
        "推进 2 周试跑并统一顶部「成效看板」验收标准",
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

    ws = wb.add_worksheet("运营管理中心需提供资料")
    ws.set_landscape()
    ws.fit_to_pages(1, 1)
    ws.set_row(0, 32)
    ws.merge_range("A1:J1", "Quality AI Copilot · 运营管理中心交流调研资料与数据清单", f_title)
    ws.set_row(1, 24)
    ws.merge_range("A2:J2", "说明：含经营指标数据（01–05）与 SOP / 模板 / 知识库资料（06–09）；所有敏感字段（客户名、金额、条码）均可脱敏提供", f_sub)

    headers = [
        "序号",
        "分类",
        "优先级",
        "需提供的数据 / 资料",
        "具体内容说明",
        "对应系统用途",
        "建议格式",
        "提供状态",
        "对接人",
        "预计日期 / 备注",
    ]
    widths = [6, 16, 9, 26, 38, 32, 16, 11, 11, 20]
    ws.set_row(2, 26)
    for ci, (h, w) in enumerate(zip(headers, widths)):
        ws.write(2, ci, h, f_th)
        ws.set_column(ci, ci, w)
    ws.freeze_panes(3, 0)

    for ri, (num, grp, prio, name, detail, usage, fmt) in enumerate(OPS_ROWS, start=3):
        ws.set_row(ri, 42)
        ws.write(ri, 0, num, f_c)
        ws.write(ri, 1, grp, f_c)
        ws.write(ri, 2, prio, f_cb if prio == "必拿" else f_c)
        ws.write(ri, 3, name, f_lb)
        ws.write(ri, 4, detail, f_l)
        ws.write(ri, 5, usage, f_l)
        ws.write(ri, 6, fmt, f_c)
        ws.write(ri, 7, "待提供", f_c)
        ws.write(ri, 8, "", f_c)
        ws.write(ri, 9, "", f_l)

    ws.data_validation(f"H4:H{3 + len(OPS_ROWS)}", {"validate": "list", "source": ["待提供", "部分提供", "已提供", "暂不提供"]})

    wb.close()
    return OUT_XLSX


if __name__ == "__main__":
    p = build_xlsx()
    print(f"Generated: {p} ({p.stat().st_size:,} bytes)")
