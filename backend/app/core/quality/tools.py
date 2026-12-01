"""P0 质量分析工具。返回结构化结果，禁止编造查询数据。"""

from __future__ import annotations

from typing import Any, Callable

from app.constants import COPILOT_DISCLAIMER, QUALITY_YIELD_NOTE, SCENARIO_LED, SCENARIO_SMT, normalize_scenario
from app.core.knowledge.search import search_knowledge
from app.core.providers.base import get_provider
from app.core.quality.compute import (
    TARGET_YIELD,
    analyze_measurements,
    compare_groups,
    compare_windows,
    defect_distribution,
    detect_trend_anomalies,
    group_metrics,
    previous_window,
    trend_points,
    yield_stats,
)
from app.core.quality.coverage import classify_coverage
from app.core.quality.loader import load_records, time_range_meta
from app.core.quality.types import ToolResult
from app.core.rules.engine import evaluate_quality_rules as _eval_rules


def _quality_label(source: str, source_label: str, sample_size: int, truncated: bool, connected: bool) -> str:
    if not connected:
        return "unavailable"
    if sample_size == 0:
        return "empty"
    if truncated:
        return "incomplete"
    return "ok"


def _base(
    tool: str,
    loaded,
    filters: dict[str, Any],
    start: str | None,
    end: str | None,
    message: str | None = None,
    gaps: list[str] | None = None,
) -> dict[str, Any]:
    extras = dict(loaded.extras or {})
    extras.setdefault("window_start_shanghai", time_range_meta(start, end).get("start_shanghai"))
    extras.setdefault("window_end_shanghai", time_range_meta(start, end).get("end_shanghai"))
    coverage = classify_coverage(
        source=loaded.source,
        connected=loaded.connected,
        sample_size=len(loaded.records or []),
        extras=extras,
        message=loaded.message,
    )
    return dict(
        tool=tool,
        source=loaded.source,
        source_label=loaded.source_label,
        filters=filters or {},
        time_range=time_range_meta(start, end),
        sample_size=len(loaded.records or []),
        data_quality=_quality_label(
            loaded.source,
            loaded.source_label,
            len(loaded.records or []),
            bool(extras.get("truncated") or extras.get("sampled")),
            loaded.connected,
        ),
        coverage_class=coverage["class"],
        coverage_label=coverage["label"],
        coverage_summary=coverage["summary"],
        gaps=list(gaps if gaps is not None else (loaded.gaps or [])),
        message=message if message is not None else (loaded.message or ""),
        available=bool(loaded.connected),
    )


def get_yield_summary(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    provider=None,
) -> ToolResult:
    scenario = normalize_scenario(scenario)
    filters = filters or {}
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    stats = yield_stats(loaded.records)
    target = TARGET_YIELD.get(scenario)
    data = {
        **stats,
        "target_yield": target,
        "delta_to_target": None if stats["yield_rate"] is None or target is None else round(stats["yield_rate"] - target, 4),
        "yield_note": QUALITY_YIELD_NOTE,
        "disclaimer": COPILOT_DISCLAIMER,
    }
    msg = loaded.message
    if stats["qty"]:
        pct = round((stats["yield_rate"] or 0) * 100, 2)
        msg = f"窗口内检验 {stats['qty']} 条，合格率 {pct}%（检验口径，非正式工厂良率服务）"
    return ToolResult(**_base("get_yield_summary", loaded, filters, start_time, end_time, message=msg), data=data)


def get_yield_trend(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    grain: str = "day",
    provider=None,
) -> ToolResult:
    filters = filters or {}
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    points = trend_points(loaded.records, grain=grain)
    return ToolResult(
        **_base(
            "get_yield_trend",
            loaded,
            {**filters, "grain": grain},
            start_time,
            end_time,
            message=f"已生成 {len(points)} 个趋势点（程序计算）",
        ),
        data={"points": points, "grain": grain, "yield_note": QUALITY_YIELD_NOTE},
    )


def get_defect_distribution(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    provider=None,
) -> ToolResult:
    filters = filters or {}
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    items = defect_distribution(loaded.records)
    return ToolResult(
        **_base(
            "get_defect_distribution",
            loaded,
            filters,
            start_time,
            end_time,
            message="已统计不良类型分布" if items else "窗口内无不良或缺少不良类型字段",
        ),
        data={"defects": items, "fail_qty": sum(d["qty"] for d in items)},
    )


def group_quality_metrics(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    group_by: str = "equipment",
    provider=None,
) -> ToolResult:
    filters = filters or {}
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    groups = group_metrics(loaded.records, group_by)
    return ToolResult(
        **_base(
            "group_quality_metrics",
            loaded,
            {**filters, "group_by": group_by},
            start_time,
            end_time,
            message=f"已按 {group_by} 分组，共 {len(groups)} 组",
        ),
        data={"group_by": group_by, "groups": groups},
    )


def compare_quality_metrics(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    dimension: str = "equipment",
    compare: str = "peers",
    provider=None,
) -> ToolResult:
    filters = filters or {}
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    if compare == "previous_window":
        prev_start, prev_end = previous_window(start_time, end_time)
        baseline = []
        if prev_start and prev_end:
            baseline = load_records(
                scenario, start_time=prev_start, end_time=prev_end, filters=filters, provider=provider
            ).records
        data = {"mode": "previous_window", **compare_windows(loaded.records, baseline)}
        if prev_start:
            data["baseline_time_range"] = time_range_meta(prev_start, prev_end)
        message = "已对比上一同等时长窗口"
    else:
        data = {"mode": "peers", **compare_groups(loaded.records, dimension)}
        message = f"已按 {dimension} 与同类对象对比"
    return ToolResult(
        **_base(
            "compare_quality_metrics",
            loaded,
            {**filters, "dimension": dimension, "compare": compare},
            start_time,
            end_time,
            message=message,
        ),
        data=data,
    )


def get_batch_trace(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    batch: str | None = None,
    provider=None,
) -> ToolResult:
    """有限追溯：复用已核实的过站与配粉对齐，不编造完整物料图谱。"""
    scenario = normalize_scenario(scenario)
    filters = dict(filters or {})
    provider = provider or get_provider()
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    groups = group_metrics(loaded.records, "batch")
    target = batch or filters.get("batch")
    if not target and groups:
        scored = [g for g in groups if g["name"] != "未标注" and g["qty"] >= 5]
        if scored:
            target = min(scored, key=lambda g: (g["yield_rate"] if g["yield_rate"] is not None else 1, -g["machine_count"]))["name"]
    subset = [r for r in loaded.records if (r.get("batch_no") or r.get("material_lot")) == target] if target else []
    gaps = list(loaded.gaps or [])
    gaps.append("本工具只复用已核实的条码过站与配粉对齐，不是完整前后工序/物料批次图谱")
    tracking_summary = {"steps_found": 0, "missing_pc": 0, "example_count": 0, "material_lots": []}
    powder_summary = {"matched": False, "message": "未查询配粉"}
    lots: set[str] = set()
    if target and scenario == SCENARIO_LED and subset:
        example = subset[:3]
        tracking_summary["example_count"] = len(example)
        for rec in example:
            barcode = rec.get("barcode")
            if not barcode:
                continue
            tr = provider.get_process_tracking(str(barcode))
            steps = tr.records or []
            tracking_summary["steps_found"] += len(steps)
            if not any(s.get("step_code") == "PC" for s in steps):
                tracking_summary["missing_pc"] += 1
            for step in steps:
                if step.get("material_lot"):
                    lots.add(str(step["material_lot"]))
            raw_powder = provider.get_powder_details(rec.get("wo_no"))
            powder_summary = {
                "matched": bool(raw_powder.get("matched")),
                "message": raw_powder.get("message"),
                "item_count": len(raw_powder.get("items") or []),
                "max_rel_dev": (raw_powder.get("features") or {}).get("powder_max_rel_dev"),
            }
    tracking_summary["material_lots"] = sorted(lots)
    data = {
        "batch": target,
        "batch_metrics": next((g for g in groups if g["name"] == target), None),
        "groups": groups[:15],
        "tracking": tracking_summary,
        "powder": powder_summary,
        "limitation": "追溯能力有限，不能据此宣称已完成完整批次图谱分析",
    }
    if not target:
        gaps.append("窗口内没有可识别的物料/检验批次")
    message = f"已对批次 {target} 做有限过站/配粉追溯" if target else "未找到可追溯批次"
    return ToolResult(
        **_base("get_batch_trace", loaded, {**filters, "batch": target}, start_time, end_time, message=message, gaps=gaps),
        data=data,
    )


def get_process_parameters(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    provider=None,
) -> ToolResult:
    scenario = normalize_scenario(scenario)
    filters = filters or {}
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    if scenario == SCENARIO_LED:
        reason = "现场焊线/固晶机台未做数采，没有超声、键合力、时间、线弧、程序号等设定参数，本工具返回数据不具备。过站中的胶材参数仅作单条对照，不是机台设定值。"
    else:
        reason = "SMT 无已核实的 SPI 测量或炉温等工艺参数接口，模拟检验表不含设定参数，本工具返回数据不具备。"
    base = _base("get_process_parameters", loaded, filters, start_time, end_time, message=reason, gaps=list(loaded.gaps or []) + [reason])
    base["available"] = False
    return ToolResult(**base, data={"status": "数据不具备", "reason": reason, "parameters": []})


def detect_trend_anomaly(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    grain: str = "day",
    provider=None,
) -> ToolResult:
    filters = filters or {}
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    points = trend_points(loaded.records, grain=grain)
    detected = detect_trend_anomalies(points)
    detected["disclaimer"] = "以上为统计规则预警，不是已经验证的机器学习预测，也没有虚构预测概率。"
    return ToolResult(
        **_base("detect_trend_anomaly", loaded, {**filters, "grain": grain}, start_time, end_time, message=detected["message"]),
        data={**detected, "points": points, "grain": grain},
    )


def evaluate_quality_rules(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    provider=None,
    precomputed: dict[str, Any] | None = None,
) -> ToolResult:
    scenario = normalize_scenario(scenario)
    filters = filters or {}
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    context = precomputed or {}
    if "summary" not in context:
        context["summary"] = yield_stats(loaded.records)
        context["summary"]["target_yield"] = TARGET_YIELD.get(scenario)
    if "trend_points" not in context:
        grain = "hour" if scenario == SCENARIO_SMT else "day"
        context["trend_points"] = trend_points(loaded.records, grain=grain)
        context["trend"] = detect_trend_anomalies(context["trend_points"])
    if "defects" not in context:
        context["defects"] = defect_distribution(loaded.records)
    if "equipment" not in context:
        context["equipment"] = compare_groups(loaded.records, "equipment")
    if "batches" not in context:
        context["batches"] = group_metrics(loaded.records, "batch")
    if "products" not in context:
        context["products"] = group_metrics(loaded.records, "product")
    evaluated = _eval_rules(scenario, context)
    message = evaluated.get("message") or f"已执行 DEMO 规则，命中 {len(evaluated.get('hits') or [])} 条"
    return ToolResult(
        **_base("evaluate_quality_rules", loaded, filters, start_time, end_time, message=message),
        data=evaluated,
    )



def analyze_measurement_process(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    provider=None,
) -> ToolResult:
    """分析测量值趋势、波动、离群、设备/产品差异、规格裕量与过程能力。缺字段则暂无法判断。"""
    scenario = normalize_scenario(scenario)
    filters = filters or {}
    loaded = load_records(scenario, start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    analysis = analyze_measurements(loaded.records or [])
    gaps = list(loaded.gaps or [])
    if not analysis.get("available"):
        gaps.append(analysis.get("message") or "缺少连续测量值，过程分析暂无法判断")
    msg = analysis.get("message") or loaded.message
    return ToolResult(
        **_base("analyze_measurement_process", loaded, filters, start_time, end_time, message=msg, gaps=gaps),
        data=analysis,
    )


def search_quality_knowledge(
    scenario: str,
    *,
    query: str = "",
    rules: list[str] | None = None,
    keywords: list[str] | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    provider=None,
) -> ToolResult:
    scenario = normalize_scenario(scenario)
    hits = search_knowledge(scenario=scenario, query=query, rules=rules, keywords=keywords, top_k=6)
    has_user = any((h.get("source") == "user_upload") for h in hits)
    source_label = "场景知识（含用户上传，仅供参考）" if has_user else "DEMO 场景知识（不是工厂正式 SOP）"
    message = "已检索场景知识，一般经验不得直接认定为当前根因"
    if has_user:
        message = "已检索场景知识（含用户上传文档），仅作参考，不得直接认定为当前根因"
    return ToolResult(
        tool="search_quality_knowledge",
        source="knowledge",
        source_label=source_label,
        filters={"query": query, "scenario": scenario},
        time_range=time_range_meta(start_time, end_time),
        sample_size=len(hits),
        data_quality="ok" if hits else "empty",
        gaps=[],
        available=True,
        message=message,
        data={
            "knowledge": [
                {
                    "chunk_id": h.get("chunk_id"),
                    "doc_id": h.get("doc_id"),
                    "rel_path": h.get("rel_path"),
                    "title": h.get("title"),
                    "kind": h.get("kind"),
                    "scenario": h.get("scenario"),
                    "source": h.get("source"),
                    "source_label": h.get("source_label"),
                    "snippet": h.get("snippet"),
                    "disclaimer": h.get("disclaimer"),
                    "page": h.get("page"),
                    "table_id": h.get("table_id") or None,
                    "figure_id": h.get("figure_id") or None,
                    "table_summary": h.get("table_summary") or None,
                    "figure_caption": h.get("figure_caption") or None,
                    "preview_url": h.get("preview_url") or None,
                    "media_kind": h.get("media_kind"),
                }
                for h in hits
            ]
        },
    )


TOOL_FUNCS: dict[str, Callable[..., ToolResult]] = {
    "get_yield_summary": get_yield_summary,
    "get_yield_trend": get_yield_trend,
    "get_defect_distribution": get_defect_distribution,
    "group_quality_metrics": group_quality_metrics,
    "compare_quality_metrics": compare_quality_metrics,
    "get_batch_trace": get_batch_trace,
    "get_process_parameters": get_process_parameters,
    "detect_trend_anomaly": detect_trend_anomaly,
    "evaluate_quality_rules": evaluate_quality_rules,
    "search_quality_knowledge": search_quality_knowledge,
    "analyze_measurement_process": analyze_measurement_process,
}


def run_tool(name: str, **kwargs: Any) -> ToolResult:
    if name not in TOOL_FUNCS:
        return ToolResult(
            tool=name,
            source="none",
            source_label="未知工具",
            filters=kwargs,
            time_range={},
            sample_size=0,
            data_quality="unavailable",
            available=False,
            message=f"未知工具 {name}，未执行",
            gaps=["未知工具"],
        )
    return TOOL_FUNCS[name](**kwargs)
