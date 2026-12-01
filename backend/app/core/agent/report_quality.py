"""信号归并与报告质量检查：规则/工具只提供信号和数值，报告节点再归纳表达。"""

from __future__ import annotations

import ast
import json
import re
from collections import defaultdict
from typing import Any

PROCESS_MARGIN_TYPES = {
    "outlier",
    "near_spec_limit",
    "near_spec_limit_share",
    "low_cpk",
    "measurement_drop",
    "distribution_shift",
    "volatility_increase",
    "machine_name_difference",
    "part_model_difference",
}
UNAVAILABLE_TYPES = {
    "spec_unavailable",
    "cpk_unavailable",
    "equipment_unavailable",
    "product_unavailable",
    "insufficient_evidence",
}
YIELD_TYPES = {
    "yield_decline",
    "yield_below_target",
    "fail_records",
    "defect_concentration",
    "no_threshold_signal",
}

TYPE_LABEL = {
    "outlier": "测量值离群",
    "near_spec_limit": "接近规格限值",
    "near_spec_limit_share": "接近规格限值的样本占比偏高",
    "yield_decline": "合格率下降",
    "yield_drop": "良率下降风险",
    "yield_below_target": "检验合格率低于目标",
    "fail_records": "不合格检验记录",
    "measurement_drop": "测量值下降趋势",
    "distribution_shift": "分布下移",
    "volatility_increase": "波动增大",
    "low_cpk": "过程能力偏低",
    "machine_name_difference": "设备测量值差异",
    "part_model_difference": "产品测量值差异",
    "insufficient_evidence": "证据不足",
    "no_threshold_signal": "未达阈值信号",
    "defect_concentration": "不良类型集中",
    "equipment": "设备质量异常",
    "material_lot": "物料批次异常",
    "recurrence": "历史异常复发",
    "process_margin": "过程裕量综合信号",
    "spec_unavailable": "规格限字段缺失",
    "cpk_unavailable": "过程能力暂无法估算",
    "equipment_unavailable": "设备字段缺失",
    "product_unavailable": "产品字段缺失",
    "rule_hit": "质量规则信号",
}

INVESTIGATE_LABEL = {
    "get_yield_summary": "核查当前窗口总体检验合格率与样本量",
    "get_yield_trend": "查看合格率时间趋势变化",
    "detect_trend_anomaly": "核实趋势是否存在连续下降或阶段偏移",
    "group_quality_metrics": "按设备、产品与批次分组定位异常范围",
    "compare_quality_metrics": "与同类对象或上一时间窗口进行对比",
    "get_defect_distribution": "查看不良类型分布以确认主要不良项",
    "get_batch_trace": "对异常批次进行过站与配粉对齐复核",
    "analyze_measurement_process": "复核测量值过程波动、离群与规格裕量",
    "search_quality_knowledge": "对照场景 SOP 与历史案例排查",
}


def human_label(code: Any, fallback: str = "质量信号") -> str:
    text = str(code or "").strip()
    if not text:
        return fallback
    return TYPE_LABEL.get(text, text)


def human_verify_items(items: list[Any] | None) -> list[str]:
    out: list[str] = []
    for item in items or []:
        text = str(item or "").strip()
        if not text:
            continue
        out.append(INVESTIGATE_LABEL.get(text, TYPE_LABEL.get(text, text)))
    return out

VAGUE_RECS = {
    "请质量工程师结合规格、设备与现场记录核实",
    "结合规格、设备与现场记录核实该统计信号",
    "请自行调查",
    "建议继续调查",
    "需要人工验证",
}

_TEMPLATE_MARKERS = (
    "识别到潜在质量风险：",
    "建议优先关注：",
    "在当前样本中未列出已发生的质量异常，但不排除未覆盖时段仍有问题。",
)

_PROCESS_JARGON = (
    "DEMO",
    "规则命中",
    "不应拆成",
    "测量信号主要集中",
    "机器学习预测",
    "统计/规则信号",
    "未命中额外",
    "独立事故",
    "各规则命中的独立事故",
    "不是机器学习",
)


def _pct(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return f"{round(float(value) * 100, 2)}%"
    except (TypeError, ValueError):
        return None


def _num(value: Any, digits: int = 2) -> str | None:
    if value is None:
        return None
    try:
        return f"{round(float(value), digits)}"
    except (TypeError, ValueError):
        return str(value)


def infer_object(title: str | None, *candidates: Any) -> str:
    title_s = str(title or "").strip()
    for item in candidates:
        text = str(item or "").strip()
        if not text or text == title_s:
            continue
        if text in {"measurement_unavailable", "未标明对象"}:
            continue
        return text
    match = re.match(r"^([A-Za-z][A-Za-z0-9._\-]*)", title_s)
    if match and len(title_s) > len(match.group(1)):
        return match.group(1)
    return "当前分析窗口"


def theme_for(signal: dict[str, Any]) -> str:
    typ = str(signal.get("risk_type") or signal.get("type") or "")
    title = str(signal.get("title") or "")
    src = str(signal.get("source") or "")
    if typ in YIELD_TYPES or typ.startswith("yield") or "良率" in typ or "合格率" in title:
        return "yield"
    if typ in UNAVAILABLE_TYPES:
        return "unavailable"
    if src == "rule":
        blob = f"{typ} {title}"
        if "设备" in blob or "equipment" in blob:
            return "equipment"
        if "不良" in blob or "defect" in blob:
            return "defect"
        if "物料" in blob or "批次" in blob or "material_lot" in blob:
            return "material_lot"
        if "历史" in blob or "重复" in blob or "recurrence" in blob:
            return "recurrence"
        return "rule_general"
    return "process_margin"


def _is_yield_theme(signal: dict[str, Any]) -> bool:
    return theme_for(signal) == "yield"


def evidence_points_for_signal(signal: dict[str, Any], summary: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    summary = summary or {}
    points: list[dict[str, Any]] = []

    def add(label: str, value: Any, *, raw: Any = None) -> None:
        if value is None or value == "" or value == "—":
            return
        text = str(value)
        if text == str(signal.get("title") or "").strip():
            return
        points.append({"label": label, "value": text, "raw": raw})

    if _is_yield_theme(signal):
        rate = signal.get("current") if signal.get("current") is not None else summary.get("yield_rate")
        target = signal.get("baseline") if signal.get("baseline") is not None else summary.get("target_yield")
        qty = signal.get("sample_size") if signal.get("sample_size") is not None else summary.get("qty")
        add("当前检验合格率", _pct(rate), raw=rate)
        add("质量目标", _pct(target), raw=target)
        if rate is not None and target is not None:
            try:
                add("目标差异", f"{round((float(rate) - float(target)) * 100, 2)} 个百分点")
            except (TypeError, ValueError):
                pass
        add("样本数量", qty, raw=qty)
        add("不合格数量", signal.get("fail_qty") if signal.get("fail_qty") is not None else summary.get("fail_qty"))
    add("均值", _num(signal.get("mean")), raw=signal.get("mean"))
    add("规格下限", _num(signal.get("lsl")), raw=signal.get("lsl"))
    add("规格上限", _num(signal.get("usl")), raw=signal.get("usl"))
    add("距下限裕量", _num(signal.get("margin")), raw=signal.get("margin"))
    if signal.get("share") is not None:
        add("靠近规格下限占比", _pct(signal.get("share")), raw=signal.get("share"))
    add("离群数量", signal.get("count"), raw=signal.get("count"))
    if signal.get("min") is not None and signal.get("max") is not None:
        add("离群极值", f"{signal.get('min')} ~ {signal.get('max')}")
    add("估算 Cpk", _num(signal.get("cpk"), 3), raw=signal.get("cpk"))
    if signal.get("cpk") is not None:
        add("说明", "Cpk 为统计估算，非正式工厂报告")
    if signal.get("slope_per_hour") is not None:
        add("下降斜率", f"{round(float(signal.get('slope_per_hour')), 3)} / 小时")
    add("前期均值", _num(signal.get("early_mean")), raw=signal.get("early_mean"))
    add("后期均值", _num(signal.get("late_mean")), raw=signal.get("late_mean"))
    add("前期标准差", _num(signal.get("early_std")), raw=signal.get("early_std"))
    add("后期标准差", _num(signal.get("late_std")), raw=signal.get("late_std"))
    low, high = signal.get("low") or {}, signal.get("high") or {}
    if low or high:
        lname, hname = low.get("name"), high.get("name")
        if lname and high.get("mean") is not None:
            try:
                lmean = round(float(low.get("mean") or 0), 2)
                hmean = round(float(high.get("mean") or 0), 2)
                delta = round(hmean - lmean, 2)
            except (TypeError, ValueError):
                lmean, hmean, delta = low.get("mean"), high.get("mean"), ""
            add("分组对比", f"{lname} 均值 {lmean}，{hname} 均值 {hmean}，相差 {delta}")
    # 规则信号补充具体事实，避免除时间范围外无实质证据
    if signal.get("source") == "rule" and not _is_yield_theme(signal):
        fact = str(signal.get("phenomenon") or signal.get("message") or "").strip()
        fact = re.sub(r"（DEMO[^）]*）", "", fact).strip()
        if fact and fact != str(signal.get("title") or "").strip():
            add("异常事实", fact)
    add("实际查询范围", signal.get("window_label"))
    if not points:
        text = str(signal.get("evidence") or signal.get("phenomenon") or signal.get("message") or "").strip()
        if text and text != str(signal.get("title") or "").strip():
            add("数据证据", text)
    return points


def evidence_sentence(points: list[dict[str, Any]]) -> str:
    return "；".join(f"{p.get('label')} {p.get('value')}" for p in points if p.get("label") and p.get("value"))


def collect_signals(state: dict[str, Any]) -> list[dict[str, Any]]:
    """从工具结果与规则命中收集信号，不把每条命中直接当成最终风险报告。"""
    signals: list[dict[str, Any]] = []
    summary = ((state.get("results") or {}).get("get_yield_summary") or {}).get("data") or {}
    summary_tool = (state.get("results") or {}).get("get_yield_summary") or {}
    time_range = summary_tool.get("time_range") or {}
    window_label = " — ".join(
        [
            p
            for p in [
                time_range.get("start_shanghai") or time_range.get("start"),
                time_range.get("end_shanghai") or time_range.get("end"),
            ]
            if p
        ]
    )
    completeness = summary_tool.get("coverage_label") or summary_tool.get("data_quality")

    rules = (state.get("results") or {}).get("evaluate_quality_rules") or {}
    for hit in (rules.get("data") or {}).get("hits") or []:
        title = hit.get("name") or hit.get("risk_type") or "质量规则信号"
        obj = infer_object(title, hit.get("object"), hit.get("machine"), hit.get("equipment"), hit.get("product"), hit.get("batch"))
        raw_risk_type = hit.get("risk_type") or hit.get("category") or "rule_hit"
        label = human_label(raw_risk_type, human_label(hit.get("category"), "质量规则信号"))
        raw_check = str(hit.get("check_item") or "").strip()
        check_item = raw_check if raw_check and raw_check not in TYPE_LABEL else "检验合格判定"
        sig = {
            "source": "rule",
            "title": title,
            "object": obj,
            "check_item": check_item,
            "risk_type": raw_risk_type,
            "rule_label": label,
            "level": "low" if hit.get("id") == "DEMO-HIST-001" else (hit.get("level") or "medium"),
            "kind": hit.get("kind") or "潜在风险",
            "phenomenon": hit.get("message"),
            "message": hit.get("message"),
            "current": summary.get("yield_rate"),
            "baseline": summary.get("target_yield"),
            "sample_size": summary.get("qty"),
            "fail_qty": summary.get("fail_qty"),
            "window_label": window_label,
            "triggered_rules": [hit.get("id")],
            "trigger": hit.get("name") or hit.get("id"),
            "suggested_checks": [hit.get("recommendation")] if hit.get("recommendation") else human_verify_items(hit.get("investigate")),
            "to_verify": human_verify_items(hit.get("investigate")),
            "data_completeness": completeness,
            "demo": True,
        }
        sig["evidence_points"] = evidence_points_for_signal(sig, summary)
        sig["evidence"] = evidence_sentence(sig["evidence_points"])
        signals.append(sig)

    meas = (state.get("results") or {}).get("analyze_measurement_process") or {}
    for finding in (meas.get("data") or {}).get("findings") or []:
        typ = finding.get("type") or "measurement"
        title = finding.get("title") or finding.get("message") or "测量值信号"
        label = finding.get("label") or finding.get("check_item") or finding.get("object") or ""
        obj = infer_object(title, finding.get("object"), label, (finding.get("low") or {}).get("name"))
        sig = {
            "source": "measurement",
            "title": title,
            "object": obj,
            "check_item": finding.get("check_item") or label or obj,
            "risk_type": typ,
            "rule_label": TYPE_LABEL.get(str(typ), str(typ)),
            "level": "medium" if finding.get("kind") == "潜在风险" else "low",
            "kind": finding.get("kind") or "潜在风险",
            "phenomenon": finding.get("message"),
            "message": finding.get("message"),
            "mean": finding.get("mean"),
            "lsl": finding.get("lsl"),
            "usl": finding.get("usl"),
            "margin": finding.get("margin"),
            "share": finding.get("share"),
            "count": finding.get("count"),
            "min": finding.get("min"),
            "max": finding.get("max"),
            "cpk": finding.get("cpk"),
            "slope_per_hour": finding.get("slope_per_hour"),
            "early_mean": finding.get("early_mean"),
            "late_mean": finding.get("late_mean"),
            "early_std": finding.get("early_std"),
            "late_std": finding.get("late_std"),
            "low": finding.get("low"),
            "high": finding.get("high"),
            "window_label": window_label,
            "data_completeness": meas.get("coverage_label") or meas.get("data_quality") or completeness,
            "demo": False,
        }
        sig["evidence_points"] = evidence_points_for_signal(sig, summary)
        sig["evidence"] = evidence_sentence(sig["evidence_points"]) or finding.get("message")
        signals.append(sig)

    fail_qty = int(summary.get("fail_qty") or 0)
    qty = int(summary.get("qty") or 0)
    if qty and fail_qty > 0 and not any(s.get("risk_type") == "fail_records" for s in signals):
        rate = summary.get("yield_rate")
        sig = {
            "source": "summary",
            "title": f"本窗口有 {fail_qty} 条不合格检验记录",
            "object": "当前分析窗口",
            "check_item": "检验合格判定",
            "risk_type": "fail_records",
            "rule_label": TYPE_LABEL["fail_records"],
            "level": "high" if fail_qty >= 3 else "medium",
            "kind": "已发生异常",
            "phenomenon": f"当前样本检验 {qty} 条，不合格 {fail_qty} 条，检验合格率 {_pct(rate) or '—'}。该口径不是产线生产良率。",
            "current": rate,
            "baseline": summary.get("target_yield"),
            "sample_size": qty,
            "fail_qty": fail_qty,
            "window_label": window_label,
            "suggested_checks": ["核对不合格记录的检验项目、设备、产品和时段，并查看不良类型分布"],
            "to_verify": ["确认不合格判定口径与规格，避免与过程裕量信号混淆"],
            "data_completeness": completeness,
            "demo": False,
        }
        sig["evidence_points"] = evidence_points_for_signal(sig, summary)
        sig["evidence"] = evidence_sentence(sig["evidence_points"])
        signals.append(sig)
    return signals


def _kind_rank(kind: str | None) -> int:
    return {"已发生异常": 0, "潜在风险": 1, "待验证原因": 2, "暂无法判断": 3}.get(kind or "", 9)


def _level_rank(level: str | None) -> int:
    return {"high": 0, "medium": 1, "low": 2}.get(str(level or "medium"), 1)


def _process_title(obj: str, types: list[str]) -> str:
    type_set = set(types)
    core = type_set & {"outlier", "near_spec_limit", "near_spec_limit_share", "low_cpk", "measurement_drop", "distribution_shift", "volatility_increase"}
    if "equipment_unavailable" in type_set and not core:
        return f"{obj} 设备对比暂无法判断"
    if len(core) >= 2 or (core and type_set & {"machine_name_difference", "part_model_difference", "equipment_unavailable"}):
        if "near_spec_limit_share" in type_set:
            return f"{obj} 过程裕量偏紧，近限样本偏多"
        if "low_cpk" in type_set:
            return f"{obj} 过程裕量偏紧，过程能力偏低"
        return f"{obj} 过程裕量偏紧"
    if "low_cpk" in type_set:
        return f"{obj} 过程能力偏低"
    if type_set & {"near_spec_limit", "near_spec_limit_share"}:
        return f"{obj} 测量值接近规格下限"
    if "outlier" in type_set:
        return f"{obj} 存在离群测量值"
    if "equipment_unavailable" in type_set:
        return f"{obj} 设备对比暂无法判断"
    if "machine_name_difference" in type_set:
        return f"{obj} 不同设备测量值存在差异"
    if "part_model_difference" in type_set:
        return f"{obj} 不同产品测量值存在差异"
    return f"{obj} 过程统计信号"


def _process_judgment(obj: str, types: list[str], members: list[dict[str, Any]], notes: list[dict[str, Any]] | None = None) -> str:
    type_set = set(types)
    related = type_set & {"outlier", "near_spec_limit", "near_spec_limit_share", "low_cpk"}
    if len(related) >= 2:
        text = (
            f"{obj} 同时出现离群、近规格下限或过程能力偏低等信号，更宜作为同一过程裕量问题综合判断，"
            "而不是彼此独立的故障。统计信号不能直接认定为根因。"
        )
    elif type_set & {"machine_name_difference", "part_model_difference"} and related:
        text = (
            f"{obj} 的过程信号还伴随设备或产品分组差异，可用于缩小核查范围，但不能把分组差异直接写成根因。"
        )
    else:
        first = members[0].get("phenomenon") or members[0].get("message") or ""
        text = str(first) or f"{obj} 出现过程统计信号，需结合证据进一步核实。"
    if notes:
        missing = "；".join(
            str(n.get("phenomenon") or n.get("message") or n.get("title") or "")
            for n in notes
            if n.get("phenomenon") or n.get("message") or n.get("title")
        )
        if missing:
            text = text + f" 另有证据不足项：{missing}，暂无法判断，不能解释为无风险。"
    return text


def _specific_checks(obj: str, types: list[str], theme: str) -> list[str]:
    type_set = set(types)
    if theme == "yield":
        return [
            "核对不合格记录的检验项目、规格、设备、产品和时段",
            "对照不良类型分布，确认不合格是否集中在少数对象",
        ]
    if theme == "equipment":
        return ["对比偏低设备与同类设备的检验量、产品结构及不良类型，缩小异常范围"]
    if theme == "defect":
        return ["按设备、产品与批次拆解主要不良类型，确认是否集中在单一环节"]
    if theme == "material_lot":
        return ["复核异常批次的跨设备分布、过站记录及配粉对齐情况"]
    if theme in {"recurrence", "rule_general"}:
        return ["对照历史相似案例与当前检验记录，核实是否存在重复异常因素"]
    checks: list[str] = []
    if obj and obj not in {"当前分析窗口", "未标明对象"}:
        checks.append(f"核对 {obj} 的规格下限、单位和检验方法是否与统计口径一致")
    if "outlier" in type_set:
        checks.append(f"抽取 {obj} 离群样本，核对对应设备、产品和检验时段")
    if type_set & {"near_spec_limit", "near_spec_limit_share"}:
        checks.append(f"查看 {obj} 近限样本是否集中在少数设备、产品或时段")
    if "low_cpk" in type_set:
        checks.append(f"{obj} 的 Cpk 仅为统计估算，复核样本分布与规格后再解释过程能力")
    if "machine_name_difference" in type_set:
        checks.append(f"对比 {obj} 测量值偏低与偏高的设备，核实现场参数与检验条件")
    if "part_model_difference" in type_set:
        checks.append(f"对比 {obj} 相关产品型号的规格与测量分布，避免混规格统计")
    return list(dict.fromkeys(checks))


def merge_signals(signals: list[dict[str, Any]], summary: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """将同一对象、同一业务问题的信号归并为综合风险，并保留各信号证据。"""
    summary = summary or {}
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for sig in signals or []:
        obj = infer_object(sig.get("title"), sig.get("object"), sig.get("check_item"), sig.get("label"))
        sig = {**sig, "object": obj}
        theme = theme_for(sig)
        key_theme = "process_margin" if theme in {"process_margin", "unavailable"} else theme
        buckets[(obj, key_theme)].append(sig)

    merged: list[dict[str, Any]] = []
    for (obj, theme), members in buckets.items():
        actionable = [m for m in members if m.get("kind") != "暂无法判断"]
        if theme == "process_margin" and not actionable:
            # 仅有暂无法判断时，合并为一条说明，避免每条 unavailable 单独成文
            types = [str(m.get("risk_type") or "") for m in members]
            title = f"{obj}相关过程问题暂无法判断" if obj != "当前分析窗口" else "当前窗口过程问题暂无法判断"
            points: list[dict[str, Any]] = []
            for m in members:
                points.extend(m.get("evidence_points") or evidence_points_for_signal(m, summary))
            merged.append(
                {
                    "title": title,
                    "object": obj,
                    "check_item": members[0].get("check_item") or obj,
                    "risk_type": members[0].get("risk_type"),
                    "rule_label": "证据不足",
                    "level": "low",
                    "kind": "暂无法判断",
                    "phenomenon": "；".join(str(m.get("phenomenon") or m.get("message") or "") for m in members if m.get("phenomenon") or m.get("message")),
                    "evidence_points": points,
                    "evidence": evidence_sentence(points) or "字段或样本不足，暂无法判断，不能解释为无风险。",
                    "signals": members,
                    "impact": "因字段或样本量不足，该判断无法做出，不能解释为无风险",
                    "suggested_checks": ["补充规格、设备或产品字段后再评估"],
                    "to_verify": ["确认缺失字段是否影响过程判断"],
                    "needs_human_review": True,
                    "demo": any(m.get("demo") for m in members),
                }
            )
            continue
        if theme == "process_margin":
            use = actionable
            notes = [m for m in members if m.get("kind") == "暂无法判断"]
            types = [str(m.get("risk_type") or "") for m in use]
            kinds = [m.get("kind") for m in use]
            kind = "已发生异常" if "已发生异常" in kinds else "潜在风险"
            level = "high" if any(m.get("level") == "high" for m in use) else "medium"
            points = []
            seen_ev = set()
            for m in use + notes:
                for pnt in m.get("evidence_points") or evidence_points_for_signal(m, summary):
                    key = (pnt.get("label"), pnt.get("value"))
                    if key in seen_ev:
                        continue
                    seen_ev.add(key)
                    points.append(pnt)
            checks = _specific_checks(obj, types, theme)
            title = _process_title(obj, types)
            judgment = _process_judgment(obj, types, use, notes)
            risk = {
                "title": title,
                "object": obj,
                "check_item": use[0].get("check_item") or obj,
                "risk_type": "process_margin",
                "rule_label": "过程裕量综合信号",
                "level": level,
                "kind": kind,
                "phenomenon": judgment,
                "evidence_points": points,
                "evidence": evidence_sentence(points),
                "signals": use + notes,
                "supporting_notes": notes,
                "possible_causes": "可能与规格口径、检验条件、设备或产品差异有关，当前仅为统计信号，不能直接认定为根因。",
                "impact": "可能降低质量裕量，或提示过程正在向规格边界偏移",
                "impact_scope": f"主要影响检验项目 {obj} 的测量过程判断，不能外推到未覆盖时段或其他规格。",
                "suggested_checks": checks,
                "to_verify": [f"核实 {obj} 各信号是否指向同一过程问题"] + checks[:2],
                "needs_human_review": True,
                "demo": any(m.get("demo") for m in use),
            }
            # copy useful numeric fields from members for drawer
            for key in ("mean", "lsl", "usl", "margin", "share", "count", "min", "max", "cpk", "low", "high"):
                if risk.get(key) is not None:
                    continue
                for m in use:
                    if m.get(key) is not None:
                        risk[key] = m.get(key)
                        break
            merged.append(risk)
            continue
        # yield or other themes: if multiple, still merge per object+theme
        use = members
        kinds = [m.get("kind") for m in use]
        kind = sorted(kinds, key=_kind_rank)[0] if kinds else "潜在风险"
        level = sorted((m.get("level") or "medium" for m in use), key=_level_rank)[0]
        points = []
        seen_ev = set()
        for m in use:
            for p in m.get("evidence_points") or evidence_points_for_signal(m, summary):
                key = (p.get("label"), p.get("value"))
                if key in seen_ev:
                    continue
                seen_ev.add(key)
                points.append(p)
        title = use[0].get("title") if len(use) == 1 else "当前窗口检验合格结果存在已发生或目标偏差信号"
        if any(m.get("risk_type") == "fail_records" for m in use) and len(use) == 1:
            title = use[0]["title"]
        rule_checks: list[str] = []
        for m in use:
            for c in m.get("suggested_checks") or []:
                if c and c not in rule_checks:
                    rule_checks.append(c)
        merged.append(
            {
                "title": title,
                "object": obj,
                "check_item": use[0].get("check_item") or "检验合格判定",
                "risk_type": use[0].get("risk_type"),
                "rule_label": use[0].get("rule_label") or TYPE_LABEL.get(str(use[0].get("risk_type") or ""), "质量信号"),
                "level": level,
                "kind": kind,
                "phenomenon": " ".join(str(m.get("phenomenon") or "") for m in use if m.get("phenomenon")).strip(),
                "evidence_points": points,
                "evidence": evidence_sentence(points),
                "signals": use,
                "current": use[0].get("current"),
                "baseline": use[0].get("baseline"),
                "sample_size": use[0].get("sample_size"),
                "fail_qty": use[0].get("fail_qty") if use[0].get("fail_qty") is not None else summary.get("fail_qty"),
                "impact": "已发生的不合格或目标偏差需要按记录核实，不能只用合格率高低代替原因判断。" if theme == "yield" else "属于统计规则提示的异常线索，需结合分组与现场记录进一步确认。",
                "suggested_checks": rule_checks or _specific_checks(obj, [str(m.get("risk_type") or "") for m in use], theme),
                "to_verify": list(dict.fromkeys(v for m in use for v in (m.get("to_verify") or []) if v)) or ["确认不合格判定口径，并与过程裕量信号分开看待"],
                "needs_human_review": True,
                "demo": any(m.get("demo") for m in use),
            }
        )

    merged.sort(key=lambda r: (_kind_rank(r.get("kind")), _level_rank(r.get("level"))))
    return merged


def _vs_target_phrase(rate: Any, target: Any) -> str:
    """合格率与质量目标的关系：高于就写高于，低于才写相差，不用中性的「差异」。"""
    if rate is None or target is None:
        return ""
    try:
        rate_f = float(rate)
        target_f = float(target)
    except (TypeError, ValueError):
        return ""
    target_txt = f"{round(target_f * 100, 2)}%"
    if rate_f > target_f + 1e-12:
        return f"高于质量目标 {target_txt}"
    if rate_f < target_f - 1e-12:
        gap = round((target_f - rate_f) * 100, 2)
        return f"低于质量目标 {target_txt}，相差 {gap} 个百分点"
    return f"达到质量目标 {target_txt}"


def _risk_evidence_map(risk: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for point in risk.get("evidence_points") or []:
        if isinstance(point, dict) and point.get("label") and point.get("value") not in (None, ""):
            out[str(point["label"])] = point.get("value")
    for sig in risk.get("signals") or []:
        if not isinstance(sig, dict):
            continue
        if sig.get("share") is not None and "靠近规格下限占比" not in out:
            try:
                share = float(sig["share"])
                out["靠近规格下限占比"] = f"{round(share * 100, 2)}%" if share <= 1 else f"{round(share, 2)}%"
            except (TypeError, ValueError):
                out["靠近规格下限占比"] = sig["share"]
        if sig.get("cpk") is not None and "估算 Cpk" not in out:
            out["估算 Cpk"] = sig["cpk"]
        if sig.get("count") is not None and "离群数量" not in out:
            out["离群数量"] = sig["count"]
        if sig.get("margin") is not None and "距下限裕量" not in out:
            out["距下限裕量"] = sig["margin"]
    return out


def _process_risk_score(risk: dict[str, Any]) -> tuple:
    types = {str(s.get("risk_type") or s.get("type") or "") for s in (risk.get("signals") or []) if isinstance(s, dict)}
    if risk.get("risk_type"):
        types.add(str(risk.get("risk_type")))
    ev = _risk_evidence_map(risk)
    share_score = 3 if ("靠近规格下限占比" in ev or "near_spec_limit_share" in types) else 0
    cpk_score = 2 if ("估算 Cpk" in ev or "low_cpk" in types) else 0
    return (share_score + cpk_score + len(types), share_score, cpk_score)


def _lead_process_risk(risks: list[dict[str, Any]]) -> dict[str, Any] | None:
    potential = [r for r in risks or [] if r.get("kind") == "潜在风险"]
    if not potential:
        return None
    return sorted(potential, key=_process_risk_score, reverse=True)[0]


def _key_facts_phrase(risk: dict[str, Any]) -> str:
    ev = _risk_evidence_map(risk)
    bits: list[str] = []
    share = ev.get("靠近规格下限占比")
    cpk = ev.get("估算 Cpk")
    if share:
        bits.append(f"约 {share} 的测量值靠近规格下限")
    if cpk is not None and len(bits) < 2:
        bits.append(f"估算 Cpk 为 {cpk}")
    if not bits:
        count = ev.get("离群数量")
        if count is not None:
            bits.append(f"识别到 {count} 个离群值")
        margin = ev.get("距下限裕量")
        if margin is not None and len(bits) < 2:
            bits.append(f"均值距规格下限的裕量为 {margin}")
    return "，".join(bits)


def _has_unavailable_equipment(risk: dict[str, Any]) -> bool:
    if any(isinstance(s, dict) and s.get("risk_type") == "equipment_unavailable" for s in (risk.get("signals") or [])):
        return True
    text = f"{risk.get('title') or ''} {risk.get('phenomenon') or ''}"
    return "设备差异暂无法判断" in text or "缺少可用的设备字段" in text or "缺少可用设备字段" in text


def fallback_executive(summary: dict[str, Any], coverage: dict[str, Any], risks: list[dict[str, Any]]) -> list[str]:
    """写给质量工程师的 1–2 段业务简报，只下判断，不堆全量指标。"""
    qty = summary.get("qty") or summary.get("inspected_qty") or 0
    rate = summary.get("yield_rate")
    if rate is None:
        rate = summary.get("inspection_pass_rate")
    fail_qty = int(summary.get("fail_qty") or 0)
    target = summary.get("target_yield")
    rate_txt = "—" if rate is None else f"{round(float(rate) * 100, 2)}%"
    paras: list[str] = []
    if not qty:
        paras.append("当前分析窗口内没有可纳入的检验记录，质量状况暂无法判断，不能据此认为没有风险。")
        return paras[:2]

    first = f"本窗口纳入 {qty} 条拉力/推力检验记录，检验合格率 {rate_txt}"
    vs = _vs_target_phrase(rate, target)
    if vs:
        first += f"，{vs}"
    first += "。"
    if fail_qty:
        first += f"其中有 {fail_qty} 条不合格，属于已发生异常，应先核对原始判定记录。"
    first += "该合格率是检验口径，不是产线生产良率。"
    cov_class = (coverage or {}).get("class") or (coverage or {}).get("coverage_class")
    if cov_class == "partial":
        first += "当前只覆盖部分数据，结论不能推广到整个所选时间窗口。"
    elif cov_class == "mock":
        first += "当前为模拟演示数据，不能当作现场真实结果。"
    paras.append(first)

    occurred = [r for r in risks if r.get("kind") == "已发生异常"]
    potential = [r for r in risks if r.get("kind") == "潜在风险"]
    unknown = [r for r in risks if r.get("kind") == "暂无法判断"]
    if potential:
        objects = [str(r.get("object") or "").strip() for r in potential if r.get("object") and r.get("object") not in {"当前分析窗口", "未标明对象"}]
        objects = list(dict.fromkeys(objects))
        lead = _lead_process_risk(potential) or potential[0]
        lead_obj = lead.get("object") or "主要检验项"
        key = _key_facts_phrase(lead)
        if len(objects) >= 2:
            second = f"过程上看，{'、'.join(objects)} 的测量分布都偏近规格，过程裕量偏紧。其中 {lead_obj} 更突出"
        else:
            second = f"过程上看，{lead_obj} 的测量分布偏近规格，过程裕量偏紧"
        if key:
            second += f"，{key}"
        second += "。"
        others = [r for r in potential if (r.get("object") or "") not in {lead_obj, "", "当前分析窗口"}]
        other_names = [str(r.get("object")) for r in others if r.get("object")]
        if other_names:
            second += f"{'、'.join(other_names)} 也有同类迹象。"
        for r in others + [lead]:
            if _has_unavailable_equipment(r):
                second += f"{r.get('object')} 因缺少设备字段，设备对比暂无法判断。"
        second += "这些是待核实的过程风险，根因还需对照现场记录确认；也不能因为还没有看到明显的趋势变化，就判断没有风险。"
        paras.append(second)
    elif occurred or fail_qty:
        paras.append("当前更需要先核实已发生的不合格记录。其余过程风险暂未形成可发布的判断，但不能据此认为没有风险。")
    elif unknown:
        paras.append("现有样本还不足以判断潜在过程风险，暂无法判断，不能据此认为没有风险。")
    else:
        paras.append("现有样本尚未形成可发布的潜在风险判断，暂无法判断，不能据此认为没有风险。")
    return paras[:2]


def fallback_recommendations(risks: list[dict[str, Any]]) -> dict[str, list[str]]:
    priority: list[str] = []
    objects: list[str] = []
    methods: list[str] = []
    missing: list[str] = []
    for risk in risks or []:
        if risk.get("kind") in {"已发生异常", "潜在风险"}:
            title = str(risk.get("title") or "").strip()
            obj = str(risk.get("object") or "").strip()
            if title:
                if obj and obj not in {"当前分析窗口", "未标明对象"} and not title.startswith(obj):
                    priority.append(f"优先核查 {obj}：{title}")
                else:
                    priority.append(f"优先核查：{title}")
            if obj and obj not in {"当前分析窗口", "未标明对象"}:
                objects.append(obj)
            for item in risk.get("suggested_checks") or []:
                if item and item not in VAGUE_RECS:
                    methods.append(item)
        if risk.get("kind") == "暂无法判断":
            missing.extend(risk.get("suggested_checks") or [])
    def uniq(items: list[str]) -> list[str]:
        return list(dict.fromkeys(x.strip() for x in items if x and x.strip() and x not in VAGUE_RECS))

    methods = uniq(methods)
    if not methods:
        methods = ["根据已归并的信号核对规格、离群/近限样本及对应设备或产品，而不是笼统自行调查"]
    return {
        "priority": uniq(priority)[:2],
        "investigate_objects": uniq(objects)[:6],
        "methods": methods[:5],
        "missing_data": uniq(missing)[:5],
    }


def parse_llm_report(text: str) -> dict[str, Any] | None:
    if not text or not str(text).strip():
        return None
    raw = str(text).strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    if "executive" in data:
        data["executive"] = normalize_executive(data.get("executive"))
    return data


def normalize_executive(value) -> list[str]:
    """把模型输出规范成 1–2 段完整句子，避免把字符串按字符切开。"""
    if not value:
        return []
    if isinstance(value, str):
        parts = [p.strip() for p in re.split(r"\n+", value) if p.strip()]
        return parts[:2]
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
            elif isinstance(item, dict):
                text = str(item.get("text") or item.get("content") or item.get("paragraph") or "").strip()
                if text:
                    parts.append(text)
        return parts[:2]
    return []


def executive_is_incomplete(executive, metrics: dict | None = None) -> bool:
    paras = normalize_executive(executive) if not isinstance(executive, list) else [str(p).strip() for p in executive if str(p).strip()]
    text = "".join(paras)
    compact = re.sub(r"\s+", "", text)
    if len(compact) < 40:
        return True
    if any(len(p) < 8 for p in paras):
        return True
    metrics = metrics or {}
    qty = metrics.get("inspected_qty") or metrics.get("qty")
    if qty is not None and str(int(qty)) not in text and "检验合格率" not in text:
        return True
    return False



def is_mechanical_title(title: str | None) -> bool:
    text = str(title or "")
    if text.count("且") >= 3 or text.count("，且") >= 2:
        return True
    if text.count("；") >= 3 and "过程裕量" not in text:
        return True
    inner = re.search(r"（([^）]+)）|\(([^)]+)\)", text)
    if inner:
        body = inner.group(1) or inner.group(2) or ""
        if body.count("、") >= 2 or body.count("，") >= 2:
            return True
    return False


def apply_refinements(risks: list[dict[str, Any]], refinements: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not refinements:
        return risks
    by_obj = {str(r.get("object") or ""): r for r in risks}
    for item in refinements:
        if not isinstance(item, dict):
            continue
        obj = str(item.get("object") or "")
        target = by_obj.get(obj)
        if not target:
            continue
        title = str(item.get("title") or "").strip()
        judgment = str(item.get("judgment") or "").strip()
        # 不允许用润色结果覆盖或编造数字：若标题/判断里出现与证据不符的新数字，则忽略该条
        evidence_blob = json.dumps(target.get("evidence_points") or [], ensure_ascii=False) + str(target.get("evidence") or "")
        blob_nums = set(re.findall(r"\d+(?:\.\d+)?", evidence_blob))
        candidate = title + " " + judgment
        new_nums = set(re.findall(r"\d+(?:\.\d+)?", candidate))
        if new_nums and not new_nums.issubset(blob_nums | {""}):
            # allow integers already in title/object like BS250G?
            leftover = {n for n in new_nums if n not in blob_nums and n not in re.findall(r"\d+", obj + str(target.get("title") or ""))}
            if leftover:
                continue
        if title and len(title) <= 80 and not is_mechanical_title(title):
            target["title"] = title
        if judgment and len(judgment) <= 400 and not is_mechanical_title(judgment):
            target["phenomenon"] = judgment
    return risks


def _contains_template(text: str) -> bool:
    return any(m in (text or "") for m in _TEMPLATE_MARKERS)


def _extract_numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", text or "")


def quality_check(
    *,
    executive: list[str],
    metrics: dict[str, Any],
    risks: list[dict[str, Any]],
    recommendations: dict[str, list[str]] | list[str] | None,
    limitations: list[str],
) -> dict[str, Any]:
    issues: list[str] = []
    fixes: list[str] = []
    exec_text = "\n".join(executive or [])

    # 重复段落
    seen = set()
    deduped_exec: list[str] = []
    for para in executive or []:
        key = re.sub(r"\s+", "", para or "")
        if not key or key in seen:
            issues.append("核心结论存在重复段落")
            fixes.append("removed_duplicate_paragraph")
            continue
        seen.add(key)
        deduped_exec.append(para)
    executive = deduped_exec[:2]

    # 限制说明只保留一份
    uniq_limits: list[str] = []
    for line in limitations or []:
        text = str(line or "").strip()
        if not text:
            continue
        if any(text == u or text in u or u in text for u in uniq_limits):
            issues.append("限制说明重复")
            fixes.append("deduped_limitations")
            continue
        uniq_limits.append(text)

    # 模板腔调
    if _contains_template(exec_text):
        issues.append("核心结论仍是规则标题的模板拼接")

    # 数值一致性：正文中的检验数量、合格率、不合格数应与指标一致
    qty = metrics.get("inspected_qty")
    rate = metrics.get("inspection_pass_rate")
    fail_qty = metrics.get("fail_qty")
    if qty is not None and re.search(r"共检验\s*(\d+)\s*条", exec_text):
        found = int(re.search(r"共检验\s*(\d+)\s*条", exec_text).group(1))
        if found != int(qty):
            issues.append(f"正文检验数量 {found} 与指标 {qty} 不一致")
            executive = [re.sub(r"共检验\s*\d+\s*条", f"共检验 {int(qty)} 条", p) for p in executive]
            fixes.append("aligned_inspected_qty")
    if qty is not None and re.search(r"纳入\s*(\d+)\s*条", exec_text):
        found = int(re.search(r"纳入\s*(\d+)\s*条", exec_text).group(1))
        if found != int(qty):
            issues.append(f"正文纳入数量 {found} 与指标 {qty} 不一致")
            executive = [re.sub(r"纳入\s*\d+\s*条", f"纳入 {int(qty)} 条", p) for p in executive]
            fixes.append("aligned_inspected_qty")
    if rate is not None:
        m = re.search(r"检验合格率\s*(\d+(?:\.\d+)?)%", exec_text)
        if m:
            text_rate = float(m.group(1))
            expected = round(float(rate) * 100, 2)
            if abs(text_rate - expected) > 0.05:
                issues.append(f"正文检验合格率 {text_rate}% 与指标 {expected}% 不一致")
                executive = [re.sub(r"检验合格率\s*\d+(?:\.\d+)?%", f"检验合格率 {expected}%", p) for p in executive]
                fixes.append("aligned_pass_rate")
    if fail_qty is not None:
        m = re.search(r"不合格\s*(\d+)\s*条", exec_text)
        if m and int(m.group(1)) != int(fail_qty):
            issues.append("正文不合格数量与指标不一致")
            executive = [re.sub(r"不合格\s*\d+\s*条", f"不合格 {int(fail_qty)} 条", p) for p in executive]
            fixes.append("aligned_fail_qty")

    # 机械标题：把“且A且B且C”还原为归并后的综合标题
    for risk in risks or []:
        if is_mechanical_title(risk.get("title")):
            types = [str(s.get("risk_type") or "") for s in (risk.get("signals") or [])]
            obj = risk.get("object") or "当前分析窗口"
            fixed = _process_title(obj, types) if risk.get("risk_type") == "process_margin" or "process_margin" in types or any(tp in PROCESS_MARGIN_TYPES or tp in UNAVAILABLE_TYPES for tp in types) else (risk.get("object") or "") + "综合质量信号"
            issues.append(f"风险标题机械拼接：{risk.get('title')}")
            risk["title"] = fixed
            fixes.append("rewrote_mechanical_title")

    # 证据完整性
    for risk in risks or []:
        if risk.get("kind") in {"已发生异常", "潜在风险"}:
            points = risk.get("evidence_points") or []
            ev = str(risk.get("evidence") or "")
            if not points and not re.search(r"\d", ev):
                issues.append(f"风险「{risk.get('title')}」缺少数值证据")

    # 建议可操作性
    if isinstance(recommendations, dict):
        rec_blob = " ".join(str(x) for group in recommendations.values() for x in (group or []))
        rec_list = [x for group in recommendations.values() for x in (group or [])]
    else:
        rec_blob = " ".join(recommendations or [])
        rec_list = list(recommendations or [])
    if rec_list and all(str(x) in VAGUE_RECS for x in rec_list):
        issues.append("建议措施过于空泛")
        recommendations = fallback_recommendations(risks)
        fixes.append("replaced_vague_recommendations")
    if "请自行调查" in rec_blob:
        issues.append("建议中出现让用户自行调查的空泛表述")

    # 禁止「无风险」
    if re.search(r"(?<!不)(?<!不能解释为)(?<!写成)(?<!认为没有)(?<!判断没有)无风险", exec_text) and "不能解释为无风险" not in exec_text and "不能写成无风险" not in exec_text and "严禁写成「无风险」" not in exec_text and "不能据此认为没有风险" not in exec_text and "就判断没有风险" not in exec_text:
        if "无风险" in exec_text and "不能" not in exec_text and "暂无法判断" not in exec_text and "没有风险" not in exec_text:
            issues.append("结论疑似写成无风险")

    # 业务腔调：禁止 DEMO / 过程台词 / 误导差矩 / 执行摘要堆满数字
    jargon_hits = [m for m in _PROCESS_JARGON if m in exec_text]
    if jargon_hits:
        issues.append("核心结论含有系统过程用语：" + "、".join(jargon_hits))
    rate = metrics.get("inspection_pass_rate") if rate is None else rate
    target = metrics.get("target_yield")
    if rate is not None and target is not None:
        try:
            above = float(rate) > float(target) + 1e-12
        except (TypeError, ValueError):
            above = False
        if above and (re.search(r"与.{0,16}质量目标.{0,24}差异", exec_text) or "目标差异" in exec_text or re.search(r"差异为\s*[\d.]+\s*个百分点", exec_text)):
            issues.append("把高于质量目标误写成差异")
    if _executive_stacks_metrics(exec_text, risks):
        issues.append("核心结论逐项罗列了各对象的离群或过程能力数字")
    if executive_is_incomplete(executive, metrics):
        issues.append("核心结论不完整或被截断")

    if any(
        key in " ".join(issues)
        for key in ("系统过程用语", "误写成差异", "逐项罗列", "模板拼接", "DEMO", "不完整或被截断")
    ) or "DEMO" in exec_text:
        summary = {
            "qty": metrics.get("inspected_qty") or metrics.get("qty"),
            "yield_rate": metrics.get("inspection_pass_rate") or metrics.get("yield_rate"),
            "fail_qty": metrics.get("fail_qty"),
            "target_yield": metrics.get("target_yield"),
        }
        cov_class = "partial" if any("部分数据" in str(x) or "不能推广" in str(x) for x in (uniq_limits or limitations or [])) else ""
        rewritten = fallback_executive(summary, {"class": cov_class}, risks or [])
        if rewritten:
            executive = rewritten[:2]
            fixes.append("rewrote_executive_as_brief")

    # 建议标点：去掉「。：」生硬拼接
    recommendations = _sanitize_recommendations(recommendations)

    return {
        "issues": list(dict.fromkeys(issues)),
        "fixes": list(dict.fromkeys(fixes)),
        "passed": _executive_is_brief(executive, metrics, risks) and not any("缺少数值证据" in i or "过于空泛" in i for i in issues),
        "executive": executive,
        "limitations": uniq_limits,
        "recommendations": recommendations,
    }


def _executive_stacks_metrics(text: str, risks: list[dict[str, Any]] | None) -> bool:
    process = [r for r in (risks or []) if r.get("kind") == "潜在风险" and (r.get("object") or "") not in {"", "当前分析窗口", "未标明对象"}]
    if len(process) < 2:
        return False
    dumped = 0
    for risk in process:
        obj = re.escape(str(risk.get("object")))
        if not obj:
            continue
        window = re.search(obj + r".{0,80}", text)
        chunk = window.group(0) if window else ""
        hits = len(re.findall(r"离群|Cpk|近限|靠近规格下限|距下限裕量", chunk))
        if hits >= 2:
            dumped += 1
    return dumped >= 2 and (text.count("离群") + len(re.findall(r"Cpk", text, re.I))) >= 4


def _executive_is_brief(executive, metrics: dict, risks: list | None) -> bool:
    if executive_is_incomplete(executive, metrics):
        return False
    text = "\n".join(executive or []) if isinstance(executive, list) else str(executive or "")
    if "DEMO" in text or any(m in text for m in _PROCESS_JARGON):
        return False
    if _executive_stacks_metrics(text, risks):
        return False
    rate = (metrics or {}).get("inspection_pass_rate")
    target = (metrics or {}).get("target_yield")
    try:
        above = rate is not None and target is not None and float(rate) > float(target) + 1e-12
    except (TypeError, ValueError):
        above = False
    if above and (re.search(r"与.{0,16}质量目标.{0,24}差异", text) or "目标差异" in text or re.search(r"差异为\s*[\d.]+\s*个百分点", text)):
        return False
    return True


def _coerce_recommendation_item(item):
    if isinstance(item, dict):
        return item
    if not isinstance(item, str):
        return item
    text = item.strip()
    if text.startswith("{") and any(k in text for k in ("methods", "missing_data", "priority", "method")):
        try:
            obj = ast.literal_eval(text)
            if isinstance(obj, dict):
                return obj
        except (ValueError, SyntaxError):
            pass
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
    return text


def _sanitize_recommendations(recommendations):
    def clean_text(value: str) -> str:
        text = re.sub(r"。[：:]", "。", str(value or ""))
        return text.replace("。：", "。")

    def clean_item(item):
        item = _coerce_recommendation_item(item)
        if isinstance(item, str):
            return clean_text(item)
        if isinstance(item, dict):
            out = dict(item)
            for key, val in list(out.items()):
                if isinstance(val, str):
                    out[key] = clean_text(val)
                elif isinstance(val, list):
                    out[key] = [clean_text(x) if isinstance(x, str) else x for x in val]
            return out
        return item

    if isinstance(recommendations, dict):
        methods_out: list = []
        missing_out = [clean_item(x) for x in (recommendations.get("missing_data") or [])]
        for item in recommendations.get("methods") or []:
            obj = clean_item(item)
            if isinstance(obj, dict) and (obj.get("methods") or obj.get("method") or obj.get("missing_data")):
                vals = obj.get("methods") or obj.get("method") or []
                if isinstance(vals, str):
                    vals = [vals]
                methods_out.extend(clean_text(x) if isinstance(x, str) else x for x in vals if x)
                for miss in obj.get("missing_data") or []:
                    if miss and miss not in missing_out:
                        missing_out.append(clean_text(miss) if isinstance(miss, str) else miss)
            else:
                methods_out.append(obj)
        out = {k: [clean_item(x) for x in (v or [])] for k, v in recommendations.items()}
        out["methods"] = methods_out
        out["missing_data"] = missing_out
        return out
    if isinstance(recommendations, list):
        return [clean_item(x) for x in recommendations]
    return recommendations


COMPOSE_SYSTEM_PROMPT = """你是质量分析助手，要把已经算好的指标和归并后的风险，写成给质量工程师或质量主管看的业务简报，不是工艺结论签发人，也不是系统说明书。
必须遵守：
1. 不得编造、改写或估算输入中没有的数字；只能使用给定数值。详细数字留在指标和风险表，不要在核心结论里把每个对象的离群、近限、Cpk、分组差全部报一遍。
2. executive 必须是 1 至 2 段通顺的业务简报。第一段写已发生的情况与检验口径：样本规模、不合格事实、合格率与质量目标的真实关系、检验合格率不是产线生产良率、部分数据不能推广。第二段写过程判断：主要风险是什么、应先看哪一项；多个检验项同属过程裕量偏紧时，指出最突出的一项，只带该对象最关键的 1 至 2 个数据，其余对象一笔带过。
3. 合格率高于质量目标时必须写「高于质量目标」，禁止用中性的「差异」或「目标差异」让人误以为是差矩问题。只有合格率低于目标时，才写低于及相差多少个百分点。
4. 严禁在核心结论、风险标题和建议中出现：DEMO、规则命中、工具名称、「测量信号主要集中在」「不应拆成」「不是机器学习预测」「统计/规则信号」「未命中额外规则」「独立事故」。不要连珠炮写「不是 A、不是 B、也不是 C」。必要提醒用业务语言点一句，例如根因尚待核实，也不能因为还没看到趋势变化就判断没有风险。
5. 严格区分已发生异常、潜在风险、预测结果、待验证原因。数据不足必须写「暂无法判断」，严禁写成「无风险」。
6. 风险标题用自然中文，例如「BS250G 过程裕量偏紧」，不要写成「对象+过程裕量风险（离群、近下限、过程能力与分组差异）」这种括号清单。
7. 建议必须具体到对象、方法和需要核对的数据，语句通顺，不要出现「。：」这类生硬拼接，也不要建议用户重复已经做过的调查。
8. 不要输出思维链、Markdown 标题、HTML/JavaScript，也不要重复粘贴免责声明。
9. 只输出 JSON，字段为 executive（1 至 2 段业务结论）、recommendations（priority/investigate_objects/methods/missing_data）、risk_refinements（可选，按 object 精炼标题与 judgment）。
"""
