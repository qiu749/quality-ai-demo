"""生成素雅商务版《质量 AI 助手 · 数据需求清单.xlsx》
- Sheet 1「数据需求清单」：按 P0(必拿) / P1(增强预测与根因) / P2(闭环回溯) 列出 8 类核心数据、关键字段、时间范围、提供方式、状态下拉
- Sheet 2「对接方式与安全约定」：明确只读接入的 3 种方式（先给离线表最省事）与脱敏边界
- 严格素雅黑白灰排版，A4 横向打印自适应
"""

from __future__ import annotations

from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
OUT_XLSX = HERE / "质量AI数据需求清单.xlsx"

DATA_ROWS = [
    (
        "01",
        "P0 必拿",
        "过程抽检 / 实测原始数据",
        "MOM / QMS",
        "检验时间、车间/产线、工序、检验项、机台号、产品型号/料号、工单号、批次号、实测值（单点/最低/均值）、规格上下限（LSL/USL）、判定结果（OK/NG）",
        "近 3–6 个月历史 + 每日增量",
        "提前预警机台下漂与波动、同款机台横向对比（注：LED 推拉力已通，需确认试点其他工序）",
        "IT / 品质部",
    ),
    (
        "02",
        "P0 必拿",
        "产线良率与不良明细数据",
        "MES / QMS",
        "日期/班次、车间/产线、工序、机台号、产品型号、工单号、投入数、良品数、不良数、不良代码、不良现象描述",
        "近 3–6 个月历史 + 每班/每日增量",
        "良率突降五步排查、早班自动巡检与多机台横向对标",
        "IT / 生产部",
    ),
    (
        "03",
        "P0 必拿",
        "产品检验规格与公差标准表",
        "QMS / ERP",
        "产品型号/料号、工序、检验项目、规格下限（LSL）、规格上限（USL）、目标值、单位、抽检频次/样本量",
        "当前生效全量（变更时同步）",
        "准确计算每台机台的安全裕量与触限倒计时，防止混规格误判",
        "品质部 / 工程部",
    ),
    (
        "04",
        "P1 增强",
        "关键耗材更换与设备保养记录",
        "EAM / MES",
        "机台号、耗材类型（瓷嘴/钢网/吸嘴等）、更换时间、换前使用时长或打点次数、保养/维修类型、维修现象",
        "近 3–6 个月历史 + 每日增量",
        "区分“新耗材磨合期”与“真退化”，大幅降低误报率并提升预测准度",
        "设备部 / IT",
    ),
    (
        "05",
        "P1 增强",
        "关键原材料批次与投料关联",
        "WMS / MES / IQC",
        "工单号、机台号、投料时间、物料编码、材料批次号（线材/胶水/锡膏/芯片等）、供应商代码、IQC 来料检验结论",
        "近 3–6 个月历史 + 每日增量",
        "异常发生时 30 秒判定是“单机问题”还是“同批原材料问题”",
        "PMC / 品质 IQC / IT",
    ),
    (
        "06",
        "P1 增强",
        "设备工艺参数变更 / 调机记录",
        "EAP / MES（可选）",
        "机台号、参数名称（功率/压力/温度/时间等）、变更前值、变更后值、变更时间、班次",
        "近 1–3 个月（无自动采集可暂缓）",
        "辅助排查异常前是否存在人为调机或参数漂移",
        "工艺工程部 / IT",
    ),
    (
        "07",
        "P2 扩展",
        "历史质量异常单 / 8D / 客诉台账",
        "QMS / 客服",
        "异常单号、发现时间、涉及车间/机台/型号/批次、问题描述、根本原因、纠正措施、报废/返工数量（可脱敏）、关闭时间",
        "近 6 个月典型记录",
        "用真实历史事故回测提前预警命中率，并沉淀进知识库辅助生成 8D 初稿",
        "品质部 / 运营管理中心",
    ),
    (
        "08",
        "P2 扩展",
        "车间机台台账与班次主数据",
        "MES / 基础资料",
        "机台号、所属车间/线别、设备型号、班次时间定义（早/中/晚班）、机台运行状态",
        "当前生效全量",
        "支撑按车间权限隔离、按班次出交接简报与设备分组对比",
        "生产部 / IT",
    ),
]

ACCESS_MODES = [
    ("方式一（验证阶段最推荐）", "离线导出 CSV / Excel 样本", "先提供 P0 项近 3 个月脱敏导出文件，零接口开发成本，1–2 天即可跑通效果验证。"),
    ("方式二（试跑/上线推荐）", "数据库只读视图 / 只读账号", "IT 开放只读查询视图，系统定时增量拉取，不写回任何业务表，不影响原库性能。"),
    ("方式三（已有接口复用）", "现有系统只读 REST API", "复用现有 MOM/MES 查询接口（如当前已通的推拉力接口模式），按需查询。"),
]

SECURITY_RULES = [
    ("数据流向", "全栈部署在公司内网，只读拉取数据，绝不修改业务单据，绝不触碰设备控制。"),
    ("脱敏约定", "客户名称、成品条码、物料单价、供应商实名等敏感字段可用内部编码/哈希替代，不影响分析效果。"),
    ("权限边界", "系统支持按车间隔离与 4 级角色分权，登录、查询、核查、导出操作全记审计日志。"),
]


def build_xlsx() -> Path:
    wb = xlsxwriter.Workbook(str(OUT_XLSX))

    # Strict monochrome corporate formats
    f_title = wb.add_format({"bold": True, "font_size": 15, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#FFFFFF", "align": "left", "valign": "vcenter", "bottom": 2, "bottom_color": "#111827"})
    f_sub = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#4B5563", "bg_color": "#F9FAFB", "align": "left", "valign": "vcenter", "border": 1, "border_color": "#D1D5DB"})
    f_sec = wb.add_format({"bold": True, "font_size": 11, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#FFFFFF", "align": "left", "valign": "vcenter"})
    f_th = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "bg_color": "#F3F4F6", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#9CA3AF"})
    f_c = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#1F2937", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_cb = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_l = wb.add_format({"font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#374151", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})
    f_lb = wb.add_format({"bold": True, "font_size": 10, "font_name": "Microsoft YaHei", "font_color": "#111827", "align": "left", "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": "#D1D5DB"})

    # ---------------- Sheet 1: Data Request List ----------------
    ws = wb.add_worksheet("数据需求清单")
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.set_row(0, 32)
    ws.merge_range("A1:K1", "Quality AI Copilot · 数据需求清单（优先拿数用）", f_title)
    ws.set_row(1, 24)
    ws.merge_range("A2:K2", "原则：先拿 P0（第 1–3 项）即可启动试跑；初期支持离线导出 CSV/Excel 样本（可脱敏），无需改造现有生产系统", f_sub)

    headers = [
        "序号",
        "优先级",
        "数据名称",
        "来源系统",
        "建议提供字段",
        "时间范围 / 频次",
        "业务用途",
        "配合部门",
        "接入方式",
        "提供状态",
        "对接人 / 预计日期",
    ]
    widths = [6, 10, 22, 14, 42, 18, 28, 15, 14, 11, 18]
    ws.set_row(2, 26)
    for ci, (h, w) in enumerate(zip(headers, widths)):
        ws.write(2, ci, h, f_th)
        ws.set_column(ci, ci, w)
    ws.freeze_panes(3, 0)

    for ri, (num, prio, name, sys_src, fields, span, usage, dept) in enumerate(DATA_ROWS, start=3):
        ws.set_row(ri, 54)
        ws.write(ri, 0, num, f_c)
        ws.write(ri, 1, prio, f_cb if prio.startswith("P0") else f_c)
        ws.write(ri, 2, name, f_lb)
        ws.write(ri, 3, sys_src, f_c)
        ws.write(ri, 4, fields, f_l)
        ws.write(ri, 5, span, f_c)
        ws.write(ri, 6, usage, f_l)
        ws.write(ri, 7, dept, f_c)
        ws.write(ri, 8, "离线导出/只读视图", f_c)
        ws.write(ri, 9, "待提供", f_c)
        ws.write(ri, 10, "", f_l)

    ws.data_validation(f"I4:I{3 + len(DATA_ROWS)}", {"validate": "list", "source": ["离线导出CSV/Excel", "数据库只读视图", "只读API接口", "暂不接入"]})
    ws.data_validation(f"J4:J{3 + len(DATA_ROWS)}", {"validate": "list", "source": ["待提供", "已提供样本", "已接通只读", "暂不需要"]})

    # ---------------- Sheet 2: Access & Security ----------------
    ws2 = wb.add_worksheet("对接方式与安全说明")
    ws2.set_landscape()
    ws2.fit_to_pages(1, 1)
    ws2.set_row(0, 30)
    ws2.merge_range("A1:C1", "数据对接方式与安全边界说明", f_title)
    ws2.set_column(0, 0, 24)
    ws2.set_column(1, 1, 26)
    ws2.set_column(2, 2, 68)

    ws2.set_row(2, 24)
    ws2.write(2, 0, "一、可选接入方式（按现阶段最省事的选）", f_sec)
    ws2.set_row(3, 24)
    for ci, h in enumerate(["阶段建议", "接入方式", "说明"]):
        ws2.write(3, ci, h, f_th)
    for ri, (stage, mode, desc) in enumerate(ACCESS_MODES, start=4):
        ws2.set_row(ri, 34)
        ws2.write(ri, 0, stage, f_cb)
        ws2.write(ri, 1, mode, f_lb)
        ws2.write(ri, 2, desc, f_l)

    ws2.set_row(8, 24)
    ws2.write(8, 0, "二、数据安全与脱敏约定", f_sec)
    ws2.set_row(9, 24)
    for ci, h in enumerate(["安全项", "约定内容", "补充说明"]):
        ws2.write(9, ci, h, f_th)
    sec_rows = [
        ("只读不写回", "只读拉取数据", "全栈内网部署，绝不修改业务单据，绝不触碰机台控制，零停产风险。"),
        ("敏感字段脱敏", "支持编码替代", "客户名称、成品条码、物料单价、供应商实名等均可脱敏或用内部编号替代。"),
        ("权限与审计", "按车间分权留痕", "支持只读/分析员/主管/管理员 4 级分权与车间隔离，全部查询与操作记入审计日志。"),
    ]
    for ri, (k, v, d) in enumerate(sec_rows, start=10):
        ws2.set_row(ri, 34)
        ws2.write(ri, 0, k, f_cb)
        ws2.write(ri, 1, v, f_lb)
        ws2.write(ri, 2, d, f_l)

    wb.close()
    return OUT_XLSX


if __name__ == "__main__":
    p = build_xlsx()
    print(f"Generated: {p} ({p.stat().st_size:,} bytes)")
