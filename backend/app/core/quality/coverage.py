"""面向质量人员的数据覆盖分类。禁止把不完整样本推广到整个时间窗口。"""

from __future__ import annotations

from typing import Any

from app.timeutil import to_shanghai_iso

COVERAGE_LABELS = {
    "complete": "完整数据",
    "partial": "部分数据",
    "mock": "模拟数据",
    "unavailable": "数据不可用",
}


def classify_coverage(
    *,
    source: str,
    connected: bool,
    sample_size: int,
    extras: dict[str, Any] | None = None,
    message: str | None = None,
) -> dict[str, Any]:
    extras = extras or {}
    truncated = bool(extras.get("truncated"))
    sampled = bool(extras.get("sampled"))
    included_start = extras.get("included_time_min_shanghai") or to_shanghai_iso(extras.get("included_time_min"))
    included_end = extras.get("included_time_max_shanghai") or to_shanghai_iso(extras.get("included_time_max"))
    window_start = extras.get("window_start_shanghai")
    window_end = extras.get("window_end_shanghai")
    reported_total = extras.get("reported_total")
    sampling_strategy = extras.get("sampling_strategy") or "sequential"
    time_coverage_ratio = extras.get("time_coverage_ratio")
    details = {
        "truncated": truncated,
        "sampled": sampled,
        "sampling_strategy": sampling_strategy,
        "requested_hours": extras.get("requested_hours"),
        "covered_hours": extras.get("covered_hours"),
        "time_coverage_ratio": time_coverage_ratio,
        "reported_total": reported_total,
        "sample_size": sample_size,
        "pages_per_type": extras.get("pages_per_type"),
        "pages_by_type": extras.get("pages_by_type"),
        "sort_observed": extras.get("sort_observed"),
        "duplicates_removed": extras.get("duplicates_removed") or 0,
        "server_time_filter": extras.get("server_time_filter") or "unverified_not_used",
        "included_time_min_shanghai": included_start,
        "included_time_max_shanghai": included_end,
        "window_start_shanghai": window_start,
        "window_end_shanghai": window_end,
        "field_notes": extras.get("field_notes") or [],
    }
    if not connected:
        return {
            "class": "unavailable",
            "label": COVERAGE_LABELS["unavailable"],
            "can_generalize": False,
            "summary": message or "当前无法读取检验数据，分析暂不可用。",
            "details": details,
        }
    if source == "mock" or source == "knowledge":
        if source == "knowledge":
            return {
                "class": "complete",
                "label": COVERAGE_LABELS["complete"],
                "can_generalize": False,
                "summary": "检索的是演示知识，不是工厂正式 SOP。",
                "details": details,
            }
        return {
            "class": "mock",
            "label": COVERAGE_LABELS["mock"],
            "can_generalize": False,
            "summary": "当前为明确标注的模拟/演示数据，不能当作现场真实生产结果，也不得推广到实际产线。",
            "details": details,
        }
    span = ""
    if included_start or included_end:
        ratio_txt = f"（覆盖所选窗口时间跨度约 {round(float(time_coverage_ratio) * 100)}%）" if time_coverage_ratio is not None else ""
        span = f"本次实际纳入样本的检验时间约 {included_start or '—'} 至 {included_end or '—'}（上海时间）{ratio_txt}。"
    if sample_size == 0:
        return {
            "class": "partial",
            "label": COVERAGE_LABELS["partial"],
            "can_generalize": False,
            "summary": "当前窗口没有纳入有效检验记录。接口未使用未核实的服务端时间过滤，可能是窗口内确无数据，也可能因分页未覆盖到该时段。",
            "details": details,
        }
    if truncated or sampled:
        strat_txt = "已采用跨时段均匀分页抽样后在本地筛选。" if sampling_strategy == "time_strided" else "按检验时间从新到旧分页后在本地筛选。"
        return {
            "class": "partial",
            "label": COVERAGE_LABELS["partial"],
            "can_generalize": False,
            "summary": (
                "部分数据：拉力接口未核实服务端时间过滤，"
                + strat_txt
                + span
                + "不能把该样本的合格率或风险结论推广到整个所选时间窗口。"
            ),
            "details": details,
        }
    return {
        "class": "complete",
        "label": COVERAGE_LABELS["complete"],
        "can_generalize": True,
        "summary": (
            "就本次接口可见记录而言，已拉完全部分页并在本地完成时间筛选。"
            + span
            + "结论仍是检验抽检口径，不是产线生产良率。"
        ),
        "details": details,
    }
