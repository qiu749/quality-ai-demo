"""生成素雅商务版《运营管理中心交流调研资料清单.xlsx》
清晰分为两块：
- A 类（5 项）：运营管理中心直接提供 / 会上拍板（经营指标、报表样本、重点范围、汇报规则、试点验收）
- B 类（4 项）：请运营协助拉「品质部 / 工艺工程部」提供（SOP、8D 模板、历史复盘、现场磨合免打扰规则）
严格黑白灰素雅排版，A4 横向打印一页自适应，带状态下拉选框。
"""

from __future__ import annotations

from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
OUT_XLSX = HERE / "质量AI数据需求清单.xlsx"

PART_A = [
    (
        "A1",
        "必拿",
        "各车间质量 KPI 目标与红线",
        "年度/月度良率目标、不良率红线、一次合格率等考核口径",
        "对齐系统风险预警阈值与看板达标判断",
        "运营管理中心",
        "Excel / 口径表",
    ),
    (
        "A2",
        "必拿",
        "现行运营质量报表样本（2–3 份）",
        "早报、周报或月度经营分析会质量页（可脱敏）",
        "直接配进「技能库」模板，让 AI 输出贴合领导阅读习惯",
        "运营管理中心",
        "PPT / Excel / Word",
    ),
    (
        "A3",
        "建议提供",
        "质量损失 / 报废返工汇总口径",
        "近 3–6 个月各车间报废、返工或客诉损失汇总（有占比或月度汇总即可）",
        "圈定损失最大的优先试点车间，并作为试点复盘基准",
        "运营管理中心",
        "Excel 汇总 / 口头",
    ),
    (
        "A4",
        "必拿",
        "重点关注车间与重点产品优先级",
        "大客户重点机型、高价值或新导入量产型号（可会上口头圈定）",
        "对高优先级产品提高预警关注权重，重点防流出",
        "运营管理中心",
        "清单 / 会上圈定",
    ),
    (
        "A5",
        "会上拍板",
        "汇报推送偏好与 2 周试点验收口径",
        "确认推哪个工作群、几点推、先试哪个车间及 2 周验收看哪 2–3 个指标",
        "配置「自动巡检」推送并启动 2 周低风险试跑",
        "运营管理中心",
        "会议纪要确认",
    ),
]

PART_B = [
    (
        "B1",
        "必拿",
        "试点工序现行 SOP 与检验标准（3–5 份）",
        "现行作业指导书、检验规范、异常排查指引（PDF 含表格/扫描件、Word 均可）",
        "导入「知识库」，让 AI 按厂内规矩给出排查步骤",
        "品质部 / 工艺工程部 / 文控",
        "PDF / Word",
    ),
    (
        "B2",
        "必拿",
        "现行 8D / 异常改善报告模板 + 结案样例",
        "公司正式 8D / CAR 空白表单 + 1–2 份已结案脱敏样例",
        "对齐「一键生成 8D 初稿」字段，出稿微调即可流转",
        "品质部（QE / CQE）",
        "Word / Excel / PDF",
    ),
    (
        "B3",
        "建议提供",
        "近 3–6 个月典型质量异常 / 客诉复盘",
        "3–5 个典型案例：含流出客诉/批量返工，以及高频误报场景（可脱敏）",
        "沉淀进「知识库」并验证系统能否提前拦截同类风险",
        "品质部 / 客服部",
        "PPT / Word / Excel",
    ),
    (
        "B4",
        "建议提供",
        "现场“正常磨合 / 免打扰”经验规则",
        "如换耗材（瓷嘴/钢网）、换线首件、保养后前几批的正常波动规律",
        "写入「长期记忆」做 48 小时自动降噪，减少现场误报",
        "工艺工程部 / 一线 QE",
        "文档 / 访谈整理",
    ),
]


def build_xlsx() -> Path:
    wb = xlsxwriter.Workbook(str(OUT_XLSX))

    f_title = wb.add_format({"bold": True, "font_size": 15, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#FFFFFF", "align": "left", "valign": "vcenter", "bottom": 2, "bottom_color": "#111827"})
    f_sub = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#4B5563", "bg_color": "#F9FAFB", "align": "left", "valign": "vcenter", "border": 1, "border_color": "#D1D5DB"})
    f_sec = wb.add_format({"bold": True, "font_size": 10.5, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#E5E7EB", "align": "left", "valign": "vcenter", "indent": 1, "border": 1, "border_color": "#9CA3AF"})
    f_th = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#F3F4F6", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#9CA3AF"})
    f_c = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#1F2937", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_cb = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_l = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#374151", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_lb = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})

    ws = wb.add_worksheet("运营调研资料清单")
    ws.set_landscape()
    ws.fit_to_pages(1, 1)

    ws.set_row(0, 32)
    ws.merge_range("A1:J1", "Quality AI Copilot · 运营管理中心交流调研资料清单", f_title)
    ws.set_row(1, 24)
    ws.merge_range("A2:J2", "分工说明：A 类请运营管理中心直接提供或会上拍板；B 类请运营协助拉品质部 / 工艺工程部接口人提供（所有资料均可脱敏）", f_sub)

    headers = ["编号", "优先级", "资料 / 确认事项", "具体内容说明", "对应系统用途", "提供部门", "建议格式", "提供状态", "对接人", "预计日期 / 备注"]
    widths = [7, 10, 26, 38, 30, 18, 15, 11, 11, 20]
    ws.set_row(2, 26)
    for ci, (h, w) in enumerate(zip(headers, widths)):
        ws.write(2, ci, h, f_th)
        ws.set_column(ci, ci, w)
    ws.freeze_panes(3, 0)

    r = 3
    # Section A
    ws.set_row(r, 24)
    ws.merge_range(r, 0, r, 9, "A 类｜请运营管理中心直接提供 / 会上拍板（5 项）", f_sec)
    r += 1
    a_start = r
    for code, prio, name, detail, usage, dept, fmt in PART_A:
        ws.set_row(r, 42)
        ws.write(r, 0, code, f_cb)
        ws.write(r, 1, prio, f_cb if prio in ("必拿", "会上拍板") else f_c)
        ws.write(r, 2, name, f_lb)
        ws.write(r, 3, detail, f_l)
        ws.write(r, 4, usage, f_l)
        ws.write(r, 5, dept, f_c)
        ws.write(r, 6, fmt, f_c)
        ws.write(r, 7, "待提供", f_c)
        ws.write(r, 8, "", f_c)
        ws.write(r, 9, "", f_l)
        r += 1
    a_end = r - 1

    # Section B
    ws.set_row(r, 24)
    ws.merge_range(r, 0, r, 9, "B 类｜请运营管理中心协助拉「品质部 / 工艺工程部」提供（4 项 · 喂进知识库 / 8D / 长期记忆）", f_sec)
    r += 1
    b_start = r
    for code, prio, name, detail, usage, dept, fmt in PART_B:
        ws.set_row(r, 42)
        ws.write(r, 0, code, f_cb)
        ws.write(r, 1, prio, f_cb if prio == "必拿" else f_c)
        ws.write(r, 2, name, f_lb)
        ws.write(r, 3, detail, f_l)
        ws.write(r, 4, usage, f_l)
        ws.write(r, 5, dept, f_c)
        ws.write(r, 6, fmt, f_c)
        ws.write(r, 7, "待协调", f_c)
        ws.write(r, 8, "", f_c)
        ws.write(r, 9, "", f_l)
        r += 1
    b_end = r - 1

    ws.data_validation(a_start, 7, a_end, 7, {"validate": "list", "source": ["待提供", "部分提供", "已提供", "会上确认"]})
    ws.data_validation(b_start, 7, b_end, 7, {"validate": "list", "source": ["待协调", "已拉人对接", "已提供", "暂不提供"]})

    wb.close()
    return OUT_XLSX


if __name__ == "__main__":
    p = build_xlsx()
    print(f"Generated: {p} ({p.stat().st_size:,} bytes)")
