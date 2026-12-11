"""质量分析 Agent：按中间结果动态选择工具并迭代，而不是固定生成报告。"""

from __future__ import annotations

from datetime import datetime

import contextvars
import re
import time
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.config import get_settings
from app.constants import (
    COPILOT_DISCLAIMER,
    DEMO_RULE_DISCLAIMER,
    OPERATOR_YIELD_NOTE,
    QUALITY_YIELD_NOTE,
    normalize_scenario,
)
from app.core.agent.intent import build_chat_reply, classify_user_intent
from app.core.agent.llm_client import LLMClientError, chat_completion
from app.core.agent.report_quality import (
    COMPOSE_SYSTEM_PROMPT,
    apply_refinements,
    collect_signals,
    fallback_executive,
    normalize_executive,
    executive_is_incomplete,
    fallback_recommendations,
    merge_signals,
    parse_llm_report,
    quality_check,
)
from app.core.quality.coverage import classify_coverage
from app.core.quality.loader import REAL_MAX_PAGES_PER_TYPE, provider_for, record_load_scope
from app.core.quality.tools import run_tool
from app.core.quality.types import ToolResult
from app.timeutil import to_shanghai_iso

MAX_STEPS = 12
TIMEOUT_SEC = 120.0

_CTX_PROVIDER: contextvars.ContextVar[Any] = contextvars.ContextVar("qa_provider", default=None)
_CTX_PROGRESS: contextvars.ContextVar[Any] = contextvars.ContextVar("qa_progress", default=None)
_CTX_EVENT: contextvars.ContextVar[Any] = contextvars.ContextVar("qa_event", default=None)
_CTX_CANCEL: contextvars.ContextVar[Any] = contextvars.ContextVar("qa_cancel", default=None)

_TECHNICAL_RE = re.compile(
    r"(GetFGYieldRate|fail_qty|pass_qty|reported_total|coverage_class|SYSTEM_PROMPT|"
    r"接口声明总量约?\s*\d+|最多\s*\d+\s*页/工序|incomplete)",
    re.I,
)

SYSTEM_PROMPT = COMPOSE_SYSTEM_PROMPT


INTENT_KEYWORDS = {
    "equipment": ("对比不同设备", "设备质量表现", "各设备", "机台对比", "设备对比"),
    "trend": ("质量趋势", "拉力", "推力", "测量值", "过程波动", "指标偏移"),
    "yield_drop": ("良率下降", "合格率下降", "下降原因"),
    "batch": ("异常产品", "批次", "排查异常"),
    "risk": ("潜在质量风险", "识别潜在", "质量风险"),
    "overview": ("近期生产质量", "分析近期", "总体质量"),
}


def _intents(task: str) -> set[str]:
    text_ = task or ""
    found: set[str] = set()
    for name, keys in INTENT_KEYWORDS.items():
        if any(key in text_ for key in keys):
            found.add(name)
    return found


def _measurement_findings(state: AnalyzeState) -> list[dict[str, Any]]:
    payload = (state.get("results") or {}).get("analyze_measurement_process") or {}
    data = payload.get("data") or {}
    return list(data.get("findings") or [])


class AnalyzeState(TypedDict, total=False):
    scenario: str
    task: str
    start_time: str
    end_time: str
    filters: dict[str, Any]
    case_id: str
    steps: int
    started_at: float
    calls: list[dict[str, Any]]
    results: dict[str, Any]
    next_tool: str
    next_args: dict[str, Any]
    stop_reason: str
    evidence_sufficient: bool
    llm_used: bool
    degraded: bool
    degrade_reason: str
    diagnosis: str
    recommendations: list[str]
    hypotheses: list[str]
    risks: list[dict[str, Any]]
    knowledge: list[dict[str, Any]]
    categories: list[str]
    provider: Any
    report: dict[str, Any]
    model_note: str
    cancelled: bool
    progress_cb: Any
    cancel_event: Any
    thread_id: str
    prior_headline: str


def _call_key(name: str, args: dict[str, Any]) -> str:
    group = args.get("group_by") or args.get("dimension") or args.get("compare") or ""
    return f"{name}:{group}"


def _called(state: AnalyzeState, name: str, extra: str = "") -> bool:
    suffix = f":{extra}" if extra else ""
    for item in state.get("calls") or []:
        key = _call_key(item.get("tool") or "", item.get("arguments") or {})
        if extra and key == f"{name}{suffix}":
            return True
        if not extra and (item.get("tool") == name):
            return True
    return False


def _categories(state: AnalyzeState) -> set[str]:
    rules = (state.get("results") or {}).get("evaluate_quality_rules") or {}
    data = (rules.get("data") or rules) if isinstance(rules, dict) else {}
    if isinstance(rules, dict) and "data" in rules:
        data = rules["data"]
    cats = set(data.get("categories") or [])
    for hit in data.get("hits") or []:
        if hit.get("category"):
            cats.add(hit["category"])
    return cats


def decide_next_tool(state: AnalyzeState) -> tuple[str | None, dict[str, Any], str]:
    """基于中间结果选择下一工具。不同异常会走不同路径，不默认跑完全部工具。"""
    common = {
        "scenario": state["scenario"],
        "start_time": state.get("start_time"),
        "end_time": state.get("end_time"),
        "filters": state.get("filters") or {},
    }
    if not _called(state, "get_yield_summary"):
        return "get_yield_summary", common, "先获取总体质量数据"
    if not _called(state, "evaluate_quality_rules"):
        return "evaluate_quality_rules", common, "根据总体结果执行质量规则"
    cats = _categories(state)
    # 若同时命中多种规则，按主导假设选择路径，避免每次都跑完全部工具。
    material_focus = "material_lot" in cats or ("yield_drop" in cats and not (cats & {"equipment", "defect_concentration"}))
    equipment_focus = bool(cats & {"equipment", "defect_concentration"}) and "material_lot" not in cats

    if equipment_focus:
        if not _called(state, "get_defect_distribution"):
            return "get_defect_distribution", common, "规则提示不良或设备集中，先看不良分布"
        if not _called(state, "group_quality_metrics", "equipment"):
            return "group_quality_metrics", {**common, "group_by": "equipment"}, "按设备分组定位异常范围"
        if not _called(state, "compare_quality_metrics"):
            return "compare_quality_metrics", {**common, "dimension": "equipment", "compare": "peers"}, "对比同类设备"

    if material_focus or (cats & {"yield_drop", "trend"} and not equipment_focus):
        if not _called(state, "get_yield_trend"):
            return "get_yield_trend", common, "规则提示良率下降或物料批次异常，查询趋势"
        if not _called(state, "detect_trend_anomaly"):
            return "detect_trend_anomaly", common, "用统计规则识别下降或偏移（非 ML 预测）"

    if "material_lot" in cats:
        if not _called(state, "group_quality_metrics", "batch"):
            return "group_quality_metrics", {**common, "group_by": "batch"}, "按批次分组验证物料假设"
        if not _called(state, "get_batch_trace"):
            return "get_batch_trace", common, "对异常批次做有限过站/配粉追溯"

    if cats and not _called(state, "search_quality_knowledge"):
        query_bits = list(cats)
        query_bits.append(str(state.get("task") or ""))
        for hit in ((state.get("results") or {}).get("evaluate_quality_rules", {}).get("data") or {}).get("hits") or []:
            query_bits.append(hit.get("name") or "")
        return (
            "search_quality_knowledge",
            {**common, "query": " ".join(x for x in query_bits if x), "keywords": list(cats)},
            "检索场景知识以辅助排查假设，仅作参考，不作为当前根因",
        )

    # 仅当规则明确指向工艺偏移时才查询工艺参数（通常会返回数据不具备）
    if "process_shift" in cats and not _called(state, "get_process_parameters"):
        return "get_process_parameters", common, "核对工艺参数是否具备"

    # 规则未命中时，按用户任务选择不同调查路径，避免所有问题都走同一套工具。
    intents = _intents(str(state.get("task") or ""))
    if not cats:
        if "equipment" in intents:
            if not _called(state, "group_quality_metrics", "equipment"):
                return "group_quality_metrics", {**common, "group_by": "equipment"}, "按任务对比不同设备的质量表现"
            if not _called(state, "compare_quality_metrics"):
                return "compare_quality_metrics", {**common, "dimension": "equipment", "compare": "peers"}, "对比同类设备检验表现"
        if "batch" in intents:
            if not _called(state, "group_quality_metrics", "product"):
                return "group_quality_metrics", {**common, "group_by": "product"}, "按产品分组排查异常对象"
            if not _called(state, "group_quality_metrics", "batch"):
                return "group_quality_metrics", {**common, "group_by": "batch"}, "按批次分组排查异常对象"
            if not _called(state, "get_batch_trace"):
                return "get_batch_trace", common, "对异常批次做有限追溯"
        if "yield_drop" in intents or "trend" in intents:
            if not _called(state, "get_yield_trend"):
                return "get_yield_trend", common, "按任务查看检验合格率或测量相关趋势"
            if not _called(state, "detect_trend_anomaly"):
                return "detect_trend_anomaly", common, "用统计规则识别下降或偏移（非 ML 预测）"

    # 即使合格率为 100% 或未命中不良规则，只要可能有测量值就做过程分析。
    if not _called(state, "analyze_measurement_process"):
        return (
            "analyze_measurement_process",
            common,
            "在合格率之外分析测量值趋势、波动、离群、设备或产品差异与规格裕量；缺字段则明确暂无法判断",
        )

    meas_findings = _measurement_findings(state)
    actionable = [f for f in meas_findings if f.get("kind") in {"已发生异常", "潜在风险"}]
    fail_qty = int((((state.get("results") or {}).get("get_yield_summary") or {}).get("data") or {}).get("fail_qty") or 0)
    needs_followup = bool(actionable or fail_qty or cats)

    if any(f.get("type") == "machine_name_difference" for f in meas_findings) and not _called(state, "group_quality_metrics", "equipment"):
        return "group_quality_metrics", {**common, "group_by": "equipment"}, "测量值显示设备差异，按设备分组补充证据"
    if any(f.get("type") == "part_model_difference" for f in meas_findings) and not _called(state, "group_quality_metrics", "product"):
        return "group_quality_metrics", {**common, "group_by": "product"}, "测量值显示产品差异，按产品分组补充证据"

    # 发现潜在风险或已发生不合格后，先用剩余相关工具继续调查，而不是结束并建议用户自行调查。
    if needs_followup:
        if not _called(state, "get_yield_trend"):
            return "get_yield_trend", common, "已发现质量信号，继续查看检验合格率或过程相关趋势"
        if not _called(state, "detect_trend_anomaly"):
            return "detect_trend_anomaly", common, "用统计规则识别下降或偏移（非 ML 预测）"
        if fail_qty and not _called(state, "get_defect_distribution"):
            return "get_defect_distribution", common, "已出现不合格记录，查看不良类型分布以缩小范围"
        if fail_qty and not _called(state, "get_batch_trace"):
            return "get_batch_trace", common, "对不合格相关批次做有限追溯，不编造缺失链路"
        if any(f.get("type") == "machine_name_difference" for f in meas_findings) and not _called(state, "compare_quality_metrics"):
            return "compare_quality_metrics", {**common, "dimension": "equipment", "compare": "peers"}, "对比同类设备，验证测量值差异是否孤立"

    if needs_followup and not _called(state, "search_quality_knowledge"):
        query_bits = [f.get("title") or f.get("type") or "" for f in meas_findings[:6]] or list(cats)
        query_bits.append(str(state.get("task") or ""))
        return (
            "search_quality_knowledge",
            {**common, "query": " ".join(x for x in query_bits if x), "keywords": list(intents or cats or {"process"})},
            "检索场景知识以辅助解释已发现的信号，仅作参考，不作为当前根因",
        )

    return None, {}, "已完成当前任务必要的工具调查"


def node_start(state: AnalyzeState) -> AnalyzeState:
    state["steps"] = 0
    state["started_at"] = time.monotonic()
    state["calls"] = []
    state["results"] = {}
    state["categories"] = []
    state["stop_reason"] = ""
    state["evidence_sufficient"] = False
    return state


def node_decide(state: AnalyzeState) -> AnalyzeState:
    cancel_event = _CTX_CANCEL.get() or state.get("cancel_event")
    if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
        state["next_tool"] = ""
        state["next_args"] = {}
        state["stop_reason"] = "分析已取消"
        state["evidence_sufficient"] = False
        state["cancelled"] = True
        return state
    elapsed = time.monotonic() - float(state.get("started_at") or time.monotonic())
    if elapsed >= TIMEOUT_SEC:
        state["next_tool"] = ""
        state["next_args"] = {}
        state["stop_reason"] = f"已达到执行超时（{int(TIMEOUT_SEC)} 秒）"
        state["evidence_sufficient"] = bool(state.get("calls"))
        return state
    if int(state.get("steps") or 0) >= MAX_STEPS:
        state["next_tool"] = ""
        state["next_args"] = {}
        state["stop_reason"] = f"已达到最大工具次数（{MAX_STEPS}）"
        state["evidence_sufficient"] = True
        return state
    name, args, reason = decide_next_tool(state)
    state["next_tool"] = name or ""
    state["next_args"] = args
    if not name:
        state["stop_reason"] = reason
        state["evidence_sufficient"] = True
    else:
        state["stop_reason"] = reason
    return state


def _route(state: AnalyzeState) -> str:
    return "execute" if state.get("next_tool") else "compose"


def node_execute(state: AnalyzeState) -> AnalyzeState:
    from app.core.agent.tool_agent import _arg_summary, _tool_label

    name = state.get("next_tool") or ""
    args = dict(state.get("next_args") or {})
    provider = _CTX_PROVIDER.get() or state.get("provider")
    ev_cb = _CTX_EVENT.get()
    step_no = int(state.get("steps") or 0) + 1
    label = _tool_label(name)
    arg_sum = _arg_summary(name, args)
    if callable(ev_cb):
        try:
            ev_cb(
                "tool_start",
                {
                    "step": step_no,
                    "tool": name,
                    "label": label,
                    "arg_summary": arg_sum,
                    "reason": state.get("stop_reason") or "",
                },
            )
        except Exception:
            pass
    t0 = time.monotonic()
    if provider is not None:
        args["provider"] = provider
    result = run_tool(name, **{k: v for k, v in args.items() if v is not None})
    duration_ms = int((time.monotonic() - t0) * 1000)
    payload = result.as_dict()
    state.setdefault("calls", []).append(
        {
            "step": step_no,
            "tool": name,
            "label": label,
            "arg_summary": arg_sum,
            "arguments": {k: v for k, v in args.items() if k not in {"provider"} and v not in (None, "")},
            "reason": state.get("stop_reason") or "",
            "source": result.source,
            "source_label": result.source_label,
            "sample_size": result.sample_size,
            "data_quality": result.data_quality,
            "available": result.available,
            "message": result.message,
            "gaps": result.gaps,
            "duration_ms": duration_ms,
            "result": payload,
        }
    )
    if callable(ev_cb):
        try:
            ev_cb(
                "tool_end",
                {
                    "step": step_no,
                    "tool": name,
                    "label": label,
                    "arg_summary": arg_sum,
                    "status": "done" if result.available else "unavailable",
                    "message": result.message,
                    "sample_size": result.sample_size,
                    "source_label": result.source_label,
                    "data_quality": result.data_quality,
                    "duration_ms": duration_ms,
                    "reason": state.get("stop_reason") or "",
                },
            )
        except Exception:
            pass
    state.setdefault("results", {})[name if name != "group_quality_metrics" else f"group_quality_metrics:{args.get('group_by') or ''}"] = payload
    # 也保留最后一次同名工具
    state["results"][name] = payload
    state["steps"] = int(state.get("steps") or 0) + 1
    if name == "evaluate_quality_rules":
        state["categories"] = list((result.data or {}).get("categories") or [])
    if name == "search_quality_knowledge":
        state["knowledge"] = list((result.data or {}).get("knowledge") or [])
    cb = _CTX_PROGRESS.get() or state.get("progress_cb")
    if callable(cb):
        try:
            cb(
                {
                    "status": "running",
                    "steps": state.get("steps"),
                    "current_tool": name,
                    "message": result.message,
                    "tool_names": [c.get("tool") for c in (state.get("calls") or [])],
                    "calls": [
                        {k: v for k, v in c.items() if k != "result"}
                        for c in (state.get("calls") or [])
                    ],
                }
            )
        except Exception:
            pass
    return state


def _coverage_from_state(state: AnalyzeState) -> dict[str, Any]:
    summary_tool = (state.get("results") or {}).get("get_yield_summary") or {}
    extras = ((summary_tool.get("result") if False else summary_tool) or {})
    # ToolResult.as_dict 把 extras 放在 loaded 侧；这里用 coverage 字段与 gaps。
    source = summary_tool.get("source") or ""
    connected = bool(summary_tool.get("available", True)) if summary_tool else False
    sample_size = int(summary_tool.get("sample_size") or 0)
    # 回填 window 到 details
    coverage = classify_coverage(
        source=source or "none",
        connected=connected if summary_tool else False,
        sample_size=sample_size,
        extras={
            "truncated": summary_tool.get("data_quality") == "incomplete",
            "sampled": summary_tool.get("data_quality") == "incomplete",
            "window_start_shanghai": (summary_tool.get("time_range") or {}).get("start_shanghai"),
            "window_end_shanghai": (summary_tool.get("time_range") or {}).get("end_shanghai"),
        },
        message=summary_tool.get("coverage_summary") or summary_tool.get("message"),
    )
    if summary_tool.get("coverage_class"):
        coverage["class"] = summary_tool.get("coverage_class")
        coverage["label"] = summary_tool.get("coverage_label") or coverage["label"]
        coverage["summary"] = summary_tool.get("coverage_summary") or coverage["summary"]
        coverage["can_generalize"] = coverage["class"] == "complete"
    return coverage



_RISK_TYPE_LABEL = {
    "outlier": "测量值离群",
    "near_spec_limit": "接近规格限值",
    "near_spec_limit_share": "接近规格限值的样本占比偏高",
    "yield_decline": "合格率下降",
    "measurement_drop": "测量值下降趋势",
    "distribution_shift": "分布下移",
    "volatility_increase": "波动增大",
    "low_cpk": "过程能力偏低",
    "machine_name_difference": "设备测量值差异",
    "part_model_difference": "产品测量值差异",
    "insufficient_evidence": "证据不足",
    "no_threshold_signal": "未达阈值信号",
}


def _pct_text(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return f"{round(float(value) * 100, 2)}%"
    except (TypeError, ValueError):
        return None


def _num_text(value: Any, digits: int = 3) -> str | None:
    if value is None:
        return None
    try:
        return f"{round(float(value), digits)}"
    except (TypeError, ValueError):
        return str(value)


def _rule_label(risk_type: Any) -> str:
    key = str(risk_type or "")
    return _RISK_TYPE_LABEL.get(key, key)


def _distinct_object(title: str | None, *candidates: Any) -> str:
    title_s = str(title or "").strip()
    cleaned: list[str] = []
    for item in candidates:
        text = str(item or "").strip()
        if not text or text in cleaned:
            continue
        if title_s and text == title_s:
            continue
        cleaned.append(text)
    if cleaned:
        return cleaned[0]
    return "未标明对象"


def _evidence_points_for_risk(risk: dict[str, Any], summary: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    summary = summary or {}
    points: list[dict[str, Any]] = []

    def add(label: str, value: Any, *, raw: Any = None) -> None:
        if value is None or value == "" or value == "—":
            return
        text = str(value)
        # never use a restatement of the title as evidence
        if text == str(risk.get("title") or "").strip():
            return
        if text == str(risk.get("phenomenon") or "").strip() and raw is None:
            return
        points.append({"label": label, "value": text, "raw": raw})

    rate = risk.get("current") if risk.get("current") is not None else summary.get("yield_rate")
    target = risk.get("baseline") if risk.get("baseline") is not None else summary.get("target_yield")
    qty = risk.get("sample_size") if risk.get("sample_size") is not None else summary.get("qty")
    add("当前检验合格率", _pct_text(rate), raw=rate)
    add("质量目标", _pct_text(target), raw=target)
    if rate is not None and target is not None:
        try:
            add("目标差异", f"{round((float(rate) - float(target)) * 100, 2)} 个百分点")
        except (TypeError, ValueError):
            pass
    add("样本数量", qty, raw=qty)
    add("均值", _num_text(risk.get("mean")), raw=risk.get("mean"))
    add("规格下限", _num_text(risk.get("lsl")), raw=risk.get("lsl"))
    add("规格上限", _num_text(risk.get("usl")), raw=risk.get("usl"))
    add("距下限裕量", _num_text(risk.get("margin")), raw=risk.get("margin"))
    if risk.get("share") is not None:
        add("靠近规格下限占比", _pct_text(risk.get("share")), raw=risk.get("share"))
    add("离群数量", risk.get("count"), raw=risk.get("count"))
    if risk.get("min") is not None and risk.get("max") is not None:
        add("离群极值", f"{risk.get('min')} ~ {risk.get('max')}")
    add("估算 Cpk", _num_text(risk.get("cpk"), 3), raw=risk.get("cpk"))
    if risk.get("cpk") is not None:
        add("说明", "Cpk 为统计估算，非正式工厂报告")
    add("下降斜率", None if risk.get("slope_per_hour") is None else f"{risk.get('slope_per_hour')} / 小时")
    add("前期均值", _num_text(risk.get("early_mean")), raw=risk.get("early_mean"))
    add("后期均值", _num_text(risk.get("late_mean")), raw=risk.get("late_mean"))
    add("前期标准差", _num_text(risk.get("early_std")), raw=risk.get("early_std"))
    add("后期标准差", _num_text(risk.get("late_std")), raw=risk.get("late_std"))
    low, high = risk.get("low") or {}, risk.get("high") or {}
    if low or high:
        lname, hname = low.get("name"), high.get("name")
        if lname and high.get("mean") is not None:
            add("分组对比", f"{lname} 均值 {low.get('mean')}，{hname} 均值 {high.get('mean')}，相差 {round(float(high.get('mean') or 0) - float(low.get('mean') or 0), 4)}")
    add("实际查询范围", risk.get("window_label"))
    if not points and risk.get("evidence") and str(risk.get("evidence")) != str(risk.get("title") or ""):
        # keep a non-duplicative textual fact if no numbers exist
        text = str(risk.get("evidence"))
        if text != str(risk.get("phenomenon") or ""):
            add("数据证据", text)
    return points


def _evidence_sentence(points: list[dict[str, Any]]) -> str:
    return "；".join(f"{p['label']} {p['value']}" for p in points if p.get("label") and p.get("value"))


def _chart_has_data(spec: dict[str, Any] | None) -> bool:
    if not spec or spec.get("type") == "defect_pareto_empty":
        return False
    if spec.get("points"):
        return any(p.get("yield_rate") is not None or p.get("value") is not None for p in spec["points"])
    if spec.get("defects"):
        return any((d.get("qty") or 0) > 0 for d in spec["defects"])
    if spec.get("bins"):
        return any((b.get("qty") or 0) > 0 for b in spec["bins"])
    if spec.get("groups"):
        return any(g.get("mean") is not None or g.get("yield_rate") is not None or g.get("qty") for g in spec["groups"])
    if spec.get("boxes") or spec.get("boxplots"):
        return True
    if any(spec.get(k) is not None for k in ("mean", "p10", "p90", "lsl", "usl")):
        return True
    return False


def _group_recommendations(risks: list[dict[str, Any]], recs: list[str]) -> dict[str, list[str]]:
    def uniq(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            text = str(item or "").strip()
            if not text or text in seen:
                continue
            seen.add(text)
            out.append(text)
        return out

    priority, objects, methods, missing = [], [], [], []
    for risk in risks:
        kind = risk.get("kind")
        if kind in {"已发生异常", "潜在风险"} and str(risk.get("level") or "") == "high":
            label = risk.get("title") or ""
            obj = risk.get("object")
            if obj and obj not in {label, "未标明对象"}:
                label = f"{label}（{obj}）"
            if label:
                priority.append(label)
        obj = risk.get("object")
        if obj and obj not in {"未标明对象", "当前分析窗口", "测量值过程"}:
            objects.append(str(obj))
        for check in risk.get("suggested_checks") or []:
            text = str(check).strip()
            if not text:
                continue
            if any(token in text for token in ("补充", "覆盖", "字段", "数据不足", "扩大数据")):
                missing.append(text)
            else:
                methods.append(text)
    for text in recs or []:
        methods.append(text)
    return {
        "priority": uniq(priority),
        "investigate_objects": uniq(objects),
        "methods": uniq(methods),
        "missing_data": uniq(missing),
    }


def _report_header(state: AnalyzeState, coverage: dict[str, Any]) -> dict[str, Any]:
    from app.timeutil import SHANGHAI

    summary_tool = (state.get("results") or {}).get("get_yield_summary") or {}
    time_range = summary_tool.get("time_range") or {}
    start = time_range.get("start_shanghai") or time_range.get("start") or state.get("start_time")
    end = time_range.get("end_shanghai") or time_range.get("end") or state.get("end_time")
    range_label = " — ".join([p for p in [start, end] if p]) if start or end else ""
    scenario = state.get("scenario") or ""
    scene = {"led": "LED 封装", "smt": "SMT 演示"}.get(str(scenario), str(scenario) or "—")
    task = (state.get("task") or "").strip()
    name = task if task and len(task) <= 40 else "质量分析报告"
    completed = datetime.now(SHANGHAI).strftime("%Y-%m-%d %H:%M")
    return {
        "name": name,
        "scene": scene,
        "scenario": scenario,
        "time_range_start": start,
        "time_range_end": end,
        "time_range_label": range_label,
        "data_source": summary_tool.get("source_label") or state.get("source_label") or "",
        "data_source_code": summary_tool.get("source") or "",
        "completeness": coverage.get("label") or "",
        "completeness_class": coverage.get("class") or "",
        "completed_at": completed,
        "sample_size": summary_tool.get("sample_size") or ((summary_tool.get("data") or {}).get("qty")),
    }


def _metric_items(metrics: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    def add(key: str, label: str, value: Any, *, kind: str = "number", hint: str | None = None) -> None:
        if value is None or value == "":
            return
        items.append({"key": key, "label": label, "value": value, "kind": kind, "hint": hint})

    add("inspected_qty", "检验数量", metrics.get("inspected_qty"))
    add("inspection_pass_rate", "检验合格率", metrics.get("inspection_pass_rate"), kind="rate")
    add("fail_qty", "不合格数量", metrics.get("fail_qty"))
    add("high_risk_count", "高风险数量", metrics.get("high_risk_count"))
    add("watch_risk_count", "待关注风险数量", metrics.get("watch_risk_count"))
    if metrics.get("vs_target") is not None:
        add("vs_target", "相对目标", metrics.get("vs_target"), kind="pp", hint="与质量目标的百分点差")
    return items


def _build_risks(state: AnalyzeState) -> list[dict[str, Any]]:
    """规则与工具只提供信号；此处归并为面向报告的综合风险，并保留各信号证据。"""
    signals = collect_signals(state)
    state["signals"] = signals
    summary = ((state.get("results") or {}).get("get_yield_summary") or {}).get("data") or {}
    return merge_signals(signals, summary)


def _sanitize_public_text(text: str) -> str:
    if not text:
        return ""
    cleaned = _TECHNICAL_RE.sub("", text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _compose_template(state: AnalyzeState) -> tuple[str, list[str], list[str]]:
    recs: list[str] = []
    hypotheses: list[str] = []
    summary = ((state.get("results") or {}).get("get_yield_summary") or {}).get("data") or {}
    qty = summary.get("qty") or 0
    rate = summary.get("yield_rate")
    rate_txt = "—" if rate is None else f"{round(rate * 100, 2)}%"
    coverage = _coverage_from_state(state)
    risks = state.get("risks") or []
    occurred = [r for r in risks if r.get("kind") == "已发生异常"]
    potential = [r for r in risks if r.get("kind") == "潜在风险"]
    unknown = [r for r in risks if r.get("kind") == "暂无法判断"]
    parts: list[str] = []
    if not qty:
        parts.append("当前分析窗口内没有可纳入的检验记录，质量状况暂无法判断，不能解释为无风险。")
    else:
        parts.append(f"本窗口样本共检验 {qty} 条，检验合格率 {rate_txt}。这是抽检口径的检验合格率，不是产线生产良率。")
        if coverage.get("class") == "partial":
            parts.append("当前为部分数据，结论不能推广到整个所选时间窗口。")
        if coverage.get("class") == "mock":
            parts.append("当前为模拟演示数据，不能当作现场真实结果。")
        if occurred:
            parts.append("已发生异常：" + "；".join((r.get("title") or r.get("object") or "") for r in occurred[:3]) + "。")
        else:
            parts.append("在当前样本中未列出已发生的质量异常，但不排除未覆盖时段仍有问题。")
        if potential:
            parts.append("潜在风险：" + "；".join((r.get("title") or r.get("object") or "") for r in potential[:3]) + "。")
        elif unknown:
            parts.append("潜在风险暂无法判断，不能解释为无风险。")
        else:
            parts.append("未形成可发布的潜在风险清单，仍不能写成无风险。")
    for risk in risks:
        recs.extend(risk.get("suggested_checks") or [])
    cats = _categories(state)
    if "equipment" in cats or "defect_concentration" in cats:
        hypotheses.append("待验证原因：异常可能与特定设备或不良类型集中有关，需对照分组结果，不能直接认定为根因。")
    if "material_lot" in cats or "yield_drop" in cats:
        hypotheses.append("待验证原因：异常可能与物料批次或阶段合格率下降有关，追溯能力有限，需进一步核实。")
    recs = list(dict.fromkeys(r for r in recs if r))
    return _sanitize_public_text(" ".join(parts)), recs, hypotheses


def _llm_payload(state: AnalyzeState) -> dict[str, Any]:
    summaries = []
    for call in state.get("calls") or []:
        result = call.get("result") or {}
        # 重新构造 ToolResult 汇总，确保不含条码列表
        try:
            tr = ToolResult(
                tool=call.get("tool") or "",
                source=call.get("source") or "",
                source_label=call.get("source_label") or "",
                filters=call.get("arguments") or {},
                time_range=result.get("time_range") or {},
                sample_size=int(call.get("sample_size") or 0),
                data_quality=call.get("data_quality") or "",
                gaps=list(call.get("gaps") or []),
                message=call.get("message") or "",
                data=result.get("data") or {},
                available=bool(call.get("available", True)),
            )
            summaries.append({"reason": call.get("reason"), **tr.llm_summary()})
        except Exception:
            summaries.append(
                {
                    "tool": call.get("tool"),
                    "message": call.get("message"),
                    "sample_size": call.get("sample_size"),
                    "data_quality": call.get("data_quality"),
                }
            )
    return {
        "scenario": state.get("scenario"),
        "task": state.get("task"),
        "stop_reason": state.get("stop_reason"),
        "tool_summaries": summaries,
        "risks": state.get("risks") or [],
        "disclaimers": [COPILOT_DISCLAIMER, DEMO_RULE_DISCLAIMER, QUALITY_YIELD_NOTE],
    }


def _human_metrics(state: AnalyzeState) -> dict[str, Any]:
    summary = ((state.get("results") or {}).get("get_yield_summary") or {}).get("data") or {}
    meas = ((state.get("results") or {}).get("analyze_measurement_process") or {}).get("data") or {}
    series = []
    for item in meas.get("series") or []:
        series.append(
            {
                "name": item.get("label"),
                "n": item.get("n"),
                "mean": item.get("mean"),
                "std": item.get("std"),
                "margin_to_lsl": item.get("margin_to_lsl"),
                "cpk": (item.get("capability") or {}).get("cpk"),
            }
        )
    risks = [r for r in (state.get("risks") or []) if r.get("kind") in {"已发生异常", "潜在风险"}]
    high = len([r for r in risks if str(r.get("level") or "") == "high"])
    watch = len(risks)
    target = summary.get("target_yield")
    rate = summary.get("yield_rate")
    vs_target = None
    if rate is not None and target is not None:
        try:
            vs_target = round((float(rate) - float(target)) * 100, 2)
        except (TypeError, ValueError):
            vs_target = None
    return {
        "inspected_qty": summary.get("qty"),
        "pass_qty": summary.get("pass_qty"),
        "fail_qty": summary.get("fail_qty"),
        "inspection_pass_rate": summary.get("yield_rate"),
        "inspection_pass_rate_label": "检验合格率",
        "target_yield": target,
        "vs_target": vs_target,
        "risk_count": watch,
        "high_risk_count": high,
        "watch_risk_count": watch,
        "yield_note": OPERATOR_YIELD_NOTE,
        "measurement_indicators": series,
        "items": [],  # filled in _build_report after risks are final
    }


def _investigation(state: AnalyzeState) -> list[dict[str, Any]]:
    items = []
    calls = state.get("calls") or []
    for idx, call in enumerate(calls):
        more = idx < len(calls) - 1
        quality = call.get("coverage_label") or {
            "ok": "完整数据",
            "incomplete": "部分数据",
            "empty": "部分数据",
            "unavailable": "数据不可用",
        }.get(call.get("data_quality") or "", call.get("data_quality") or "—")
        items.append(
            {
                "step": call.get("step"),
                "tool": call.get("tool"),
                "reason": call.get("reason"),
                "query": call.get("arguments") or {},
                "message": call.get("message"),
                "result_summary": call.get("message"),
                "evidence": call.get("message"),
                "source_label": call.get("source_label"),
                "sample_size": call.get("sample_size"),
                "coverage_label": quality,
                "needs_more": more,
                "data_insufficient": call.get("data_quality") in {"incomplete", "empty", "unavailable"}
                or (call.get("coverage_class") in {"partial", "unavailable", "mock"}),
                "gaps": call.get("gaps") or [],
                "available": call.get("available"),
            }
        )
    return items



def _rank_findings(risks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    order = {"已发生异常": 0, "潜在风险": 1, "暂无法判断": 2}
    sev = {"high": 0, "medium": 1, "low": 2}
    items = []
    for risk in risks or []:
        item = dict(risk)
        if not item.get("check_item"):
            item["check_item"] = risk.get("check_item") or risk.get("risk_type") or ""
        items.append(item)
    items.sort(key=lambda r: (order.get(r.get("kind") or "", 9), sev.get(str(r.get("level") or "medium"), 1)))
    return items


def _build_report(state: AnalyzeState) -> dict[str, Any]:
    coverage = _coverage_from_state(state)
    metrics = _human_metrics(state)
    risks = _rank_findings(state.get("risks") or [])
    occurred = [r for r in risks if r.get("kind") == "已发生异常"]
    potential = [r for r in risks if r.get("kind") == "潜在风险"]
    unknown = [r for r in risks if r.get("kind") == "暂无法判断"]
    summary = ((state.get("results") or {}).get("get_yield_summary") or {}).get("data") or {}
    rate = summary.get("yield_rate")
    rate_txt = "—" if rate is None else f"{round(rate * 100, 2)}%"
    qty = summary.get("qty") or 0
    if not qty:
        status = "当前窗口没有可纳入的检验记录，质量状况暂无法判断。"
        top_issue = "数据不足，暂无法判断"
        headline = "数据不足，暂无法判断"
    else:
        status = f"当前样本共检验 {qty} 条，检验合格率 {rate_txt}。该指标是拉力/推力等检验口径，不是产线生产良率。"
        if coverage.get("class") == "partial":
            status += "当前为部分数据，不能把该合格率推广到整个所选时间窗口。"
        if coverage.get("class") == "mock":
            status += "当前为模拟演示数据，不能当作现场真实结果。"
        top = (occurred or potential or unknown or [{}])[0]
        top_issue = top.get("title") or top.get("phenomenon") or "请查看分析局限"
        headline = top_issue if (occurred or potential) else f"检验合格率 {rate_txt}，请关注过程裕量"
    if occurred:
        occurred_txt = "发现已发生的质量异常：" + "；".join((r.get("title") or r.get("phenomenon") or "") for r in occurred[:3])
    else:
        occurred_txt = "在当前样本中未列出已发生的质量异常，但不排除未覆盖时段仍有问题。"
    if potential:
        potential_txt = "识别到潜在质量风险：" + "；".join((r.get("title") or r.get("phenomenon") or "") for r in potential[:3])
    elif unknown:
        potential_txt = "潜在风险暂无法判断，不能解释为无风险。"
    else:
        potential_txt = "未形成可发布的潜在风险清单，仍不能写成无风险。"
    operator_limits = []
    if not qty:
        operator_limits.append("当前窗口没有可纳入的检验记录。")
    elif coverage.get("class") == "partial":
        operator_limits.append("当前为部分数据，结论不能推广到整个所选时间窗口。")
    elif coverage.get("class") == "mock":
        operator_limits.append("当前为模拟演示数据，不能当作现场真实结果。")
    operator_limits.append(OPERATOR_YIELD_NOTE)
    if state.get("cancelled"):
        operator_limits.append("分析在完成前被取消，结论可能不完整。")
    technical_limits = []
    if coverage.get("summary"):
        technical_limits.append(coverage["summary"])
    technical_limits.append(QUALITY_YIELD_NOTE)
    if state.get("degrade_reason"):
        technical_limits.append(state["degrade_reason"])
    charts = []
    trend = ((state.get("results") or {}).get("get_yield_trend") or {}).get("data") or {}
    if trend.get("points"):
        charts.append({"type": "yield_trend", "title": "检验合格率趋势", "points": trend.get("points")})
    defects = ((state.get("results") or {}).get("get_defect_distribution") or {}).get("data") or {}
    if defects.get("defects"):
        charts.append({"type": "defect_pareto", "title": "不良类型分布", "defects": defects.get("defects")})
    elif _called(state, "get_defect_distribution"):
        charts.append({"type": "defect_pareto_empty", "title": "不良类型分布", "message": "当前样本没有不良记录，不展示空白柏拉图。"})
    meas = ((state.get("results") or {}).get("analyze_measurement_process") or {}).get("data") or {}
    for chart in meas.get("charts") or []:
        charts.append(chart)
    for key, title in (
        ("group_quality_metrics:equipment", "设备对比"),
        ("group_quality_metrics", "分组对比"),
        ("group_quality_metrics:product", "产品对比"),
        ("compare_quality_metrics", "对象对比"),
    ):
        payload = (state.get("results") or {}).get(key) or {}
        groups = (payload.get("data") or {}).get("groups") or (payload.get("data") or {}).get("current")
        if groups:
            charts.append({"type": "group_compare", "title": title, "groups": (payload.get("data") or {}).get("groups")})
            break
    findings_all = risks
    findings = [r for r in findings_all if r.get("kind") in {"已发生异常", "潜在风险"}][:5]
    if not findings:
        findings = findings_all[:3]
    evidence = _investigation(state)
    recs = (state.get("recommendations") or [])[:8]
    exec_paras = normalize_executive(state.get("executive") or [])
    if executive_is_incomplete(exec_paras, {"inspected_qty": summary.get("qty") or summary.get("inspected_qty"), "qty": summary.get("qty")}):
        exec_paras = []
    if not exec_paras:
        diagnosis = _sanitize_public_text(state.get("diagnosis") or "")
        if diagnosis:
            exec_paras = [part.strip() for part in diagnosis.split("\n") if part.strip()][:2]
            if len(exec_paras) == 1 and len(diagnosis) > 80:
                # 尝试按句号拆成两段
                sentences = [s.strip() for s in diagnosis.replace("。", "。\n").split("\n") if s.strip()]
                if len(sentences) >= 2:
                    exec_paras = ["".join(sentences[: max(1, len(sentences)//2)]), "".join(sentences[max(1, len(sentences)//2):])]
        if not exec_paras:
            exec_paras = fallback_executive(summary, coverage, findings_all)
    exec_paras = exec_paras[:2]
    # 重要限制只在核心结论中用一句提示，完整说明只放 limitations，避免重复粘贴覆盖说明。
    if coverage.get("class") == "partial" and exec_paras and "部分数据" not in exec_paras[0] and "不能推广" not in exec_paras[0]:
        exec_paras[0] = exec_paras[0].rstrip("。") + "。当前为部分数据，结论只适用于实际纳入的样本。"
    if coverage.get("class") == "mock" and exec_paras and "模拟" not in exec_paras[0]:
        exec_paras[0] = exec_paras[0].rstrip("。") + "。当前为模拟演示数据，不能当作现场真实结果。"
    summary_block = {
        "headline": headline,
        "narrative": chr(10).join(exec_paras[:2]),
        "executive": exec_paras[:2],
        "quality_status": exec_paras[0] if exec_paras else status,
        "occurred_anomalies": occurred_txt,
        "potential_risks": potential_txt,
        "top_issue": top_issue,
    }
    header = _report_header(state, coverage)
    metrics["items"] = _metric_items(metrics)
    charts = [c for c in charts if _chart_has_data(c)]
    grouped = state.get("recommendation_groups") or fallback_recommendations(findings_all)
    if recs and not grouped.get("methods"):
        grouped["methods"] = recs
    return {
        "summary": summary_block,
        "conclusion": {**summary_block, "limitations": operator_limits, "narrative": summary_block["narrative"]},
        "header": header,
        "metrics": metrics,
        "findings": findings,
        "risks": findings_all,
        "signals": state.get("signals") or [],
        "charts": charts,
        "evidence": evidence,
        "recommendations": recs or grouped.get("methods") or [],
        "recommendation_groups": grouped,
        "limitations": operator_limits,
        "investigation": evidence,
        "tool_runs": evidence,
        "coverage": coverage,
        "model_note": state.get("model_note") or "",
        "hypotheses": state.get("hypotheses") or [],
        "details": {
            "coverage": coverage,
            "yield_note": QUALITY_YIELD_NOTE,
            "model_note": state.get("model_note") or "",
            "limitations": technical_limits,
            "findings_all": findings_all,
            "signals": state.get("signals") or [],
            "hypotheses": state.get("hypotheses") or [],
            "stop_reason": state.get("stop_reason"),
            "steps": state.get("steps") or 0,
            "disclaimer": COPILOT_DISCLAIMER,
            "rule_disclaimer": DEMO_RULE_DISCLAIMER,
        },
    }


def node_compose(state: AnalyzeState) -> AnalyzeState:
    import json

    state["risks"] = _build_risks(state)
    coverage = _coverage_from_state(state)
    summary = ((state.get("results") or {}).get("get_yield_summary") or {}).get("data") or {}
    exec_paras = fallback_executive(summary, coverage, state.get("risks") or [])
    groups = fallback_recommendations(state.get("risks") or [])
    recs = list(groups.get("methods") or [])
    _template_diagnosis, template_recs, hypotheses = _compose_template(state)
    settings = get_settings()
    state["llm_used"] = False
    state["degraded"] = True
    state["degrade_reason"] = ""
    payload = _llm_payload(state)
    payload["metrics"] = {
        "inspected_qty": summary.get("qty"),
        "inspection_pass_rate": summary.get("yield_rate"),
        "fail_qty": summary.get("fail_qty"),
        "target_yield": summary.get("target_yield"),
    }
    payload["coverage"] = {"class": coverage.get("class"), "label": coverage.get("label")}
    payload["merged_risks"] = [
        {
            "object": r.get("object"),
            "title": r.get("title"),
            "kind": r.get("kind"),
            "level": r.get("level"),
            "judgment": r.get("phenomenon"),
            "evidence_points": r.get("evidence_points") or [],
            "signal_types": [s.get("risk_type") or s.get("type") for s in (r.get("signals") or [])],
        }
        for r in (state.get("risks") or [])
    ]
    # 不要把长免责声明再塞给模型去复述
    payload.pop("disclaimers", None)
    if settings.llm_api_key and settings.llm_base_url and settings.llm_model:
        try:
            text = chat_completion(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": "请写出面向质量工程师的 1 至 2 段业务简报，只输出 JSON，不要发明数字。核心结论先写发生了什么和应先看哪里，不要逐项罗列各对象的全部离群、近限和 Cpk；高于质量目标必须写高于，不要写成差异；禁止出现 DEMO、规则命中、机器学习预测等系统用语：\n"
                        + json.dumps(payload, ensure_ascii=False, default=str),
                    },
                ],
            )
            parsed = parse_llm_report(text or "")
            if parsed:
                llm_exec = normalize_executive(parsed.get("executive"))
                if llm_exec and not executive_is_incomplete(llm_exec, payload.get("metrics") or {}):
                    exec_paras = llm_exec[:2]
                rec_in = parsed.get("recommendations")
                if isinstance(rec_in, dict):
                    groups = {**groups, **{k: v for k, v in rec_in.items() if isinstance(v, list)}}
                    recs = list(groups.get("methods") or recs)
                elif isinstance(rec_in, list) and rec_in:
                    recs = [str(x) for x in rec_in if x]
                    groups["methods"] = recs
                state["risks"] = apply_refinements(state.get("risks") or [], parsed.get("risk_refinements") or parsed.get("risks"))
                state["llm_used"] = True
                state["degraded"] = False
                state["model_note"] = "结论由模型根据归并后的工具信号与数值撰写，数字与证据来自工具计算，不是对规则条目的逐条润色。"
            elif text and text.strip() and "{" not in text:
                exec_paras = [_sanitize_public_text(text.strip())]
                state["llm_used"] = True
                state["degraded"] = False
                state["model_note"] = "结论由模型根据工具信号撰写；若未输出结构化字段，已只采纳说明文字。"
            else:
                state["degrade_reason"] = "模型说明未形成可用结构化结论，已使用归并后的程序结论。"
        except LLMClientError as exc:
            state["degrade_reason"] = f"模型说明未写入（调用失败：{exc}），结论仍以归并后的工具信号为准。"
        except Exception as exc:  # noqa: BLE001
            state["degrade_reason"] = f"模型说明未写入（{exc.__class__.__name__}），结论仍以归并后的工具信号为准。"
    else:
        state["degrade_reason"] = "未配置模型说明，结论由归并后的工具信号生成。"
    if not state.get("model_note"):
        state["model_note"] = "说明文字由程序根据归并后的工具信号生成，不是机器学习预测。"
    state["executive"] = exec_paras[:2]
    state["diagnosis"] = _sanitize_public_text("\n\n".join(exec_paras[:2]))
    state["recommendations"] = recs or template_recs
    state["recommendation_groups"] = groups
    state["hypotheses"] = hypotheses
    report = _build_report(state)
    checked = quality_check(
        executive=list((report.get("summary") or {}).get("executive") or exec_paras[:2]),
        metrics=report.get("metrics") or {},
        risks=report.get("risks") or [],
        recommendations=report.get("recommendation_groups") or groups,
        limitations=list(report.get("limitations") or []),
    )
    if checked.get("executive"):
        report["summary"]["executive"] = checked["executive"]
        report["summary"]["narrative"] = chr(10).join(checked["executive"])
        report["conclusion"]["executive"] = checked["executive"]
        report["conclusion"]["narrative"] = report["summary"]["narrative"]
        state["executive"] = checked["executive"]
        state["diagnosis"] = report["summary"]["narrative"]
    if checked.get("limitations") is not None:
        report["limitations"] = checked["limitations"]
        report["conclusion"]["limitations"] = checked["limitations"]
    if isinstance(checked.get("recommendations"), dict):
        report["recommendation_groups"] = checked["recommendations"]
        report["recommendations"] = checked["recommendations"].get("methods") or report.get("recommendations") or []
        state["recommendation_groups"] = checked["recommendations"]
    report["quality_check"] = {
        "issues": checked.get("issues") or [],
        "fixes": checked.get("fixes") or [],
        "passed": bool(checked.get("passed")),
    }
    state["report"] = report
    return state


def build_analyze_graph(checkpointer=None):
    graph = StateGraph(AnalyzeState)
    graph.add_node("start", node_start)
    graph.add_node("decide", node_decide)
    graph.add_node("execute", node_execute)
    graph.add_node("compose", node_compose)
    graph.add_edge(START, "start")
    graph.add_edge("start", "decide")
    graph.add_conditional_edges("decide", _route, {"execute": "execute", "compose": "compose"})
    graph.add_edge("execute", "decide")
    graph.add_edge("compose", END)
    return graph.compile(checkpointer=checkpointer)


_GRAPH = None


def reset_analyze_graph() -> None:
    global _GRAPH
    _GRAPH = None


def get_analyze_graph():
    global _GRAPH
    if _GRAPH is None:
        from app.core.agent.checkpoint import get_checkpointer
        _GRAPH = build_analyze_graph(checkpointer=get_checkpointer())
    return _GRAPH


def run_analysis(
    *,
    scenario: str,
    task: str = "",
    raw_task: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    case_id: str | None = None,
    provider=None,
    progress_cb=None,
    event_cb=None,
    hitl_cb=None,
    cancel_event=None,
    thread_id: str | None = None,
    conversation_id: str | None = None,
    skill_name: str | None = None,
    plan_mode: bool = False,
    force_analysis: bool = False,
    user_context: dict[str, Any] | None = None,
    patrol_mode: bool = False,
    ml_radar: dict[str, Any] | None = None,
) -> dict[str, Any]:
    import logging
    import uuid

    tid = thread_id or uuid.uuid4().hex
    norm_scenario = normalize_scenario(scenario)
    intent_text = raw_task if raw_task is not None else task
    settings = get_settings()

    # 定时巡检收口为确定性 Patrol Workflow：固定采集必查数据 + 按信号定向下钻 + 单次 LLM 汇总（失败自动降级）。
    if patrol_mode and not case_id:
        from app.core.agent.patrol import run_patrol_workflow

        return run_patrol_workflow(
            scenario=norm_scenario,
            task=(intent_text or task or "").strip(),
            start_time=start_time,
            end_time=end_time,
            filters=filters,
            provider=provider,
            progress_cb=progress_cb,
            event_cb=event_cb,
            cancel_event=cancel_event,
            thread_id=tid,
            ml_radar=ml_radar,
        )

    # 交互式对话且已配置 LLM 时，优先走真正的 OpenAI Tool-Calling Agent；失败自动降级回规则图。
    fallback_note = ""
    use_tool_calling = bool(
        settings.llm_api_key
        and settings.llm_base_url
        and settings.llm_model
        and not force_analysis
        and not case_id
        and (intent_text or "").strip()
    )
    if use_tool_calling:
        try:
            from app.core.agent.tool_agent import run_tool_calling_agent

            return run_tool_calling_agent(
                scenario=norm_scenario,
                task=(intent_text or "").strip(),
                start_time=start_time,
                end_time=end_time,
                filters=filters,
                case_id=case_id,
                provider=provider,
                progress_cb=progress_cb,
                event_cb=event_cb,
                hitl_cb=hitl_cb,
                cancel_event=cancel_event,
                allow_memory_write=not force_analysis,
                skill_name=skill_name,
                plan_mode=bool(plan_mode),
                thread_id=tid,
                conversation_id=conversation_id,
                user_context=user_context,
                patrol_mode=patrol_mode,
            )
        except LLMClientError as exc:
            logging.getLogger(__name__).warning("Tool-Calling Agent 调用失败，自动降级：%s", exc)
            fallback_note = f"模型工具调用失败（{exc}），已降级为内置规则模式。"
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).warning("Tool-Calling Agent 异常，自动降级：%s", exc)
            fallback_note = f"模型工具调用异常（{exc.__class__.__name__}），已降级为内置规则模式。"

    mode, subtype = classify_user_intent(
        intent_text,
        case_id=case_id,
        filters=filters,
        force_analysis=force_analysis,
    )
    if mode == "chat":
        reply = build_chat_reply(
            scenario=norm_scenario,
            task=(intent_text or "").strip(),
            subtype=subtype,
            thread_id=tid,
        )
        reply.update(
            {
                "agent_mode": "deterministic_fallback",
                "start_time": start_time or "",
                "end_time": end_time or "",
                "start_time_shanghai": to_shanghai_iso(start_time),
                "end_time_shanghai": to_shanghai_iso(end_time),
                "filters": filters or {},
                "disclaimer": COPILOT_DISCLAIMER,
                "rule_disclaimer": "",
            }
        )
        if fallback_note:
            reply["degraded"] = True
            reply["degrade_reason"] = fallback_note
        return reply

    graph = get_analyze_graph()
    tokens = (
        _CTX_PROVIDER.set(provider if provider is not None else provider_for(case_id=case_id)),
        _CTX_PROGRESS.set(progress_cb),
        _CTX_EVENT.set(event_cb),
        _CTX_CANCEL.set(cancel_event),
    )
    state: AnalyzeState = {
        "scenario": norm_scenario,
        "task": task or "请分析该时间窗口的质量风险",
        "start_time": start_time or "",
        "end_time": end_time or "",
        "filters": filters or {},
        "case_id": case_id or "",
        "thread_id": tid,
    }
    try:
        with record_load_scope(max_pages=REAL_MAX_PAGES_PER_TYPE, cancel_event=cancel_event):
            result = graph.invoke(state, config={"configurable": {"thread_id": tid}})
    finally:
        _CTX_PROVIDER.reset(tokens[0])
        _CTX_PROGRESS.reset(tokens[1])
        _CTX_EVENT.reset(tokens[2])
        _CTX_CANCEL.reset(tokens[3])
    calls = result.get("calls") or []
    return {
        "response_type": "report",
        "agent_mode": "deterministic_graph",
        "thread_id": tid,
        "scenario": result.get("scenario"),
        "task": result.get("task"),
        "case_id": result.get("case_id") or None,
        "start_time": result.get("start_time"),
        "end_time": result.get("end_time"),
        "start_time_shanghai": to_shanghai_iso(result.get("start_time")),
        "end_time_shanghai": to_shanghai_iso(result.get("end_time")),
        "filters": result.get("filters") or {},
        "tool_calls": [
            {k: v for k, v in c.items() if k != "result"} | {"result": c.get("result")}
            for c in calls
        ],
        "tool_names": [c.get("tool") for c in calls],
        "steps": result.get("steps") or 0,
        "stop_reason": result.get("stop_reason"),
        "evidence_sufficient": bool(result.get("evidence_sufficient")),
        "diagnosis": result.get("diagnosis"),
        "recommendations": result.get("recommendations") or [],
        "hypotheses": result.get("hypotheses") or [],
        "risks": result.get("risks") or [],
        "knowledge": result.get("knowledge") or [],
        "categories": result.get("categories") or list(_categories(result)),
        "llm_used": bool(result.get("llm_used")),
        "degraded": bool(result.get("degraded")),
        "degrade_reason": result.get("degrade_reason"),
        "disclaimer": COPILOT_DISCLAIMER,
        "rule_disclaimer": DEMO_RULE_DISCLAIMER,
        "report": result.get("report") or {},
        "coverage": (result.get("report") or {}).get("coverage"),
        "model_note": result.get("model_note"),
        "cancelled": bool(result.get("cancelled")),
    }
