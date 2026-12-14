"""定时巡检确定性 Workflow 引擎：固定采集必查数据 + 按信号条件深挖 + 单次 LLM 归因总结（失败无缝降级）。"""

from __future__ import annotations

import json
import time
from typing import Any

from app.config import get_settings
from app.constants import COPILOT_DISCLAIMER, DEMO_RULE_DISCLAIMER, normalize_scenario
from app.core.agent.llm_client import LLMClientError, chat_completion_turn
from app.core.agent.memory import (
    estimate_tokens,
    format_memories_for_prompt,
    retrieve_long_term_memories,
    search_historical_risks,
)
from app.core.agent.tool_schemas import compact_tool_result_for_llm
from app.core.quality.loader import REAL_MAX_PAGES_PER_TYPE, provider_for, record_load_scope
from app.core.quality.tools import run_tool
from app.timeutil import to_shanghai_iso

PATROL_SYNTHESIS_SYSTEM_PROMPT = """你是制造现场的「自动质量巡检汇总助手（Quality AI Copilot）」，当前处于**确定性巡检工作流**的最终报告撰写阶段。

本轮巡检所需的全部 MOM 实测数据、规则预警、过程漂移、ML 预测、历史风险台账与工艺 SOP 已经由工作流采集完毕，严禁编造任何未出现在输入 JSON 中的数字、机台、批次或结论。

请输出一页纸干货中文巡检报告，严格遵守：
1. 第一行：`报告标题：<6~22字紧扣本轮巡检结果的正式中文标题>`
2. 正文控制在 **300～500 字**，用 `##` 分 2～3 个紧凑小节（如 `## 巡检总览与定性`、`## 重点异常与漂移对象`、`## 历史风险延续与排查对照`），每节不超过 3 条要点；
3. 首句直接给本轮巡检定性（如「结论：总体抽检平稳，但检出 2 台机台过程漂移需重点复核」或「结论：当前窗口总体受控，无新增高风险异常」）；
4. 明确区分「已发生不合格」「过程漂移/潜在风险」「历史未闭环延续风险」与「待现场验证假设」；
5. 检验合格率为抽检口径，不能写成「产线生产良率」；现场未做机台数采，严禁建议调整超声/键合力/程序号等机台设定参数；
6. 正文禁绝 `P15`、`P50`、`spec_low`、`lsl=`、`EWMA z=`、`coverage_class`、`fail_qty`、`DEMO` 等内部术语；
7. 末尾：`## 建议措施`（3～4 条 `- ` 开头、按优先级 P1→P3 排序的可执行现场动作，不夹带免责括注）。"""


def _build_initial_patrol_plan(scenario: str) -> dict[str, Any]:
    scene_zh = "SMT 演示" if scenario == "smt" else "LED 封装"
    return {
        "title": f"{scene_zh}标准巡检工作流",
        "goal": "按固定口径采集必查指标、按异常信号定向下钻，并对照历史风险台账输出巡检报告。",
        "mode": "workflow",
        "approved": True,
        "assumptions": [],
        "user_constraints": "",
        "steps": [
            {"id": "patrol_1", "title": "采集窗口总体合格率与预警规则", "status": "in_progress"},
            {"id": "patrol_2", "title": "扫描过程波动与 ML 漂移预警", "status": "pending"},
            {"id": "patrol_3", "title": "按异常信号定向下钻核查", "status": "pending"},
            {"id": "patrol_4", "title": "对照历史风险台账与参考 SOP", "status": "pending"},
            {"id": "patrol_5", "title": "归并风险并生成巡检结论", "status": "pending"},
        ],
    }


def _set_plan_step(plan: dict[str, Any], step_id: str, status: str, *, note: str | None = None) -> dict[str, Any]:
    steps = []
    for st in plan.get("steps") or []:
        row = dict(st)
        if row.get("id") == step_id:
            row["status"] = status
            if note is not None:
                row["note"] = note[:120]
        steps.append(row)
    return {**plan, "steps": steps}


def run_patrol_workflow(
    *,
    scenario: str,
    task: str = "",
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    provider=None,
    progress_cb=None,
    event_cb=None,
    cancel_event=None,
    thread_id: str,
    ml_radar: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """执行确定性定时巡检 Workflow。保证必查项零遗漏、耗时可控，并保留完整审计轨迹。"""
    from app.core.agent.analyze import (
        _build_report,
        _build_risks,
        _categories,
        _compose_template,
        _coverage_from_state,
        _sanitize_public_text,
    )
    from app.core.agent.report_quality import (
        fallback_executive,
        fallback_recommendations,
        quality_check,
    )
    from app.core.agent.tool_agent import (
        _arg_summary,
        _clean_report_prose,
        _formal_fallback_title,
        _parse_report_markdown,
        _tool_label,
    )

    norm_scenario = normalize_scenario(scenario)
    active_provider = provider if provider is not None else provider_for(force_mock=(norm_scenario == "smt"))
    started_at = time.monotonic()
    effective_task = (task or "").strip() or "按标准口径执行质量巡检并识别潜在风险"
    base_filters = dict(filters or {})

    current_plan = _build_initial_patrol_plan(norm_scenario)
    calls: list[dict[str, Any]] = []
    results_map: dict[str, Any] = {}
    categories: list[str] = []
    knowledge_items: list[dict[str, Any]] = []
    historical_risks_data: dict[str, Any] | None = None
    ml_outcome: dict[str, Any] | None = None
    cancelled = False

    def _is_cancelled() -> bool:
        return bool(cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)())

    def _emit_event(event_type: str, data: dict[str, Any]) -> None:
        if callable(event_cb):
            try:
                event_cb(event_type, data)
            except Exception:
                pass

    def _emit_plan() -> None:
        _emit_event("plan_update", dict(current_plan))

    def _emit_progress(current_tool: str, msg: str) -> None:
        if not callable(progress_cb):
            return
        try:
            progress_cb(
                {
                    "status": "running",
                    "steps": len(calls),
                    "current_tool": current_tool,
                    "message": msg,
                    "tool_names": [c.get("tool") for c in calls],
                    "plan": current_plan,
                    "calls": [
                        {
                            "step": c.get("step"),
                            "tool": c.get("tool"),
                            "label": c.get("label") or _tool_label(str(c.get("tool") or "")),
                            "arg_summary": c.get("arg_summary") or "",
                            "reason": c.get("reason"),
                            "message": c.get("message"),
                            "source_label": c.get("source_label"),
                            "sample_size": c.get("sample_size"),
                            "data_quality": c.get("data_quality"),
                            "duration_ms": c.get("duration_ms"),
                            "status": "done",
                        }
                        for c in calls
                    ],
                }
            )
        except Exception:
            pass

    def _run_data_tool(tool_name: str, extra_args: dict[str, Any] | None = None, *, reason: str) -> dict[str, Any]:
        raw_args = dict(extra_args or {})
        step_no = len(calls) + 1
        label = _tool_label(tool_name)
        summary_arg = _arg_summary(tool_name, raw_args)
        _emit_progress(tool_name, f"巡检工作流：{label}")
        _emit_event(
            "tool_start",
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": summary_arg,
                "arguments": raw_args,
                "round": 1,
                "reason": reason,
            },
        )
        t0 = time.monotonic()
        tool_kwargs: dict[str, Any] = {
            "scenario": norm_scenario,
            "start_time": start_time,
            "end_time": end_time,
            "filters": {**base_filters, **{k: v for k, v in raw_args.items() if k in {"machine", "product", "batch", "process", "line"} and v}},
        }
        for key in ("grain", "group_by", "dimension", "compare", "query", "keywords"):
            if key in raw_args and raw_args[key] is not None:
                tool_kwargs[key] = raw_args[key]
        try:
            res = run_tool(tool_name, provider=active_provider, **tool_kwargs)
            payload = res.as_dict()
            compact_text = compact_tool_result_for_llm(tool_name, res)
        except Exception as exc:  # noqa: BLE001
            payload = {
                "tool_name": tool_name,
                "available": False,
                "data_quality": "unavailable",
                "source": getattr(active_provider, "source", "mock"),
                "source_label": getattr(active_provider, "source_label", "模拟 MOM"),
                "message": f"工具执行异常：{exc.__class__.__name__}",
                "gaps": [f"{tool_name} 调用异常"],
                "data": {},
            }
            compact_text = json.dumps({"tool": tool_name, "available": False, "message": payload["message"]}, ensure_ascii=False)
        duration_ms = int((time.monotonic() - t0) * 1000)

        store_key = tool_name
        if tool_name == "group_quality_metrics":
            store_key = f"group_quality_metrics:{raw_args.get('group_by') or 'equipment'}"
        results_map[store_key] = payload
        if store_key != tool_name and tool_name not in results_map:
            results_map[tool_name] = payload

        if tool_name == "evaluate_quality_rules":
            for cat in (payload.get("data") or {}).get("categories") or []:
                if cat not in categories:
                    categories.append(cat)
            for hit in (payload.get("data") or {}).get("hits") or []:
                if hit.get("category") and hit["category"] not in categories:
                    categories.append(hit["category"])
        if tool_name == "search_quality_knowledge":
            for item in (payload.get("data") or {}).get("items") or []:
                if item not in knowledge_items:
                    knowledge_items.append(item)

        calls.append(
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": summary_arg,
                "arguments": raw_args,
                "reason": reason,
                "source": payload.get("source"),
                "source_label": payload.get("source_label"),
                "sample_size": payload.get("sample_size"),
                "data_quality": payload.get("data_quality"),
                "available": payload.get("available"),
                "message": payload.get("message"),
                "gaps": payload.get("gaps") or [],
                "duration_ms": duration_ms,
                "result": payload,
                "_compact": compact_text,
            }
        )
        _emit_event(
            "tool_end",
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": summary_arg,
                "status": "done" if payload.get("available", True) else "unavailable",
                "message": payload.get("message") or "",
                "source_label": payload.get("source_label") or "",
                "sample_size": payload.get("sample_size"),
                "duration_ms": duration_ms,
            },
        )
        return payload

    def _run_ml_scan() -> dict[str, Any] | None:
        step_no = len(calls) + 1
        label = _tool_label("predict_quality_ml")
        _emit_progress("predict_quality_ml", f"巡检工作流：{label}")
        _emit_event(
            "tool_start",
            {
                "step": step_no,
                "tool": "predict_quality_ml",
                "label": label,
                "arg_summary": "全厂过程漂移扫描",
                "arguments": {"top_k": 8},
                "round": 1,
                "reason": "定时巡检必查：扫描高风险与过程漂移机台",
            },
        )
        t0 = time.monotonic()
        try:
            from app.core.ml.process_ml import run_live_ml_forecast, summarize_ml_forecast_status

            fc = run_live_ml_forecast(top_k=8)
            st = summarize_ml_forecast_status(fc)
            recs = fc.get("records") or []
            outcome: dict[str, Any] = {
                "ok": st["available"],
                "model_available": st["model_available"],
                "data_status": st["data_status"],
                "data_status_label": st["data_status_label"],
                "data_status_message": st["data_status_message"],
                "is_stale": st["is_stale"],
                "can_ingest_as_new_risk": st["can_ingest_as_new_risk"],
                "snapshot_fetched_at": fc.get("snapshot_fetched_at"),
                "latest_record_time": fc.get("latest_record_time"),
                "stale_excluded_machines": int(fc.get("stale_excluded_machines") or 0),
                "total_machines": fc.get("total_machines", 0),
                "high_risk_count": fc.get("high_risk_count", 0),
                "active_high_risk_count": fc.get("active_high_risk_count", fc.get("high_risk_count", 0)),
                "dismissed_recent_count": fc.get("dismissed_recent_count", 0),
                "medium_risk_count": fc.get("medium_risk_count", 0),
                "top_alerts": [
                    {
                        "equip_id": r.get("equip_id"),
                        "check_item": r.get("check_item"),
                        "part_model": r.get("part_model"),
                        "sample_count": r.get("sample_count"),
                        "latest_f_min": r.get("latest_f_min"),
                        "spec_low": r.get("spec_low"),
                        "pred_next_fmin_p50": r.get("pred_next_fmin_p50"),
                        "pred_next_fmin_p15": r.get("pred_next_fmin_p15"),
                        "model_used": r.get("model_used"),
                        "risk_score": r.get("risk_score"),
                        "risk_level": r.get("risk_level"),
                        "risk_level_label": r.get("risk_level_label"),
                        "cusum_lower": r.get("cusum_lower"),
                        "signals": (r.get("signals") or [])[:3],
                        "is_recent_dismissed": bool(r.get("is_recent_dismissed")),
                    }
                    for r in recs[:8]
                ],
            }
            results_map["predict_quality_ml"] = outcome
            if st["data_status"] == "fresh":
                msg = f"监控 {outcome['total_machines']} 台次，活跃高风险 {outcome['active_high_risk_count']} 台、关注漂移 {outcome['medium_risk_count']} 台"
            elif st["data_status"] == "stale":
                msg = f"历史快照已过期（{outcome['snapshot_fetched_at'] or outcome['latest_record_time'] or '时间未知'}），仅作参考，不作为新增风险入账"
            else:
                msg = st["data_status_message"] or f"过程预测状态：{st['data_status_label']}"
            avail = st["available"]
            data_quality = st["data_quality"]
            gaps = st["gaps"]
            sample_size = outcome["total_machines"]
        except Exception as exc:  # noqa: BLE001
            from app.core.ml.real_dataset import sanitize_error_message

            safe_err = sanitize_error_message(exc)
            outcome = {
                "ok": False,
                "data_status": "unavailable",
                "is_stale": False,
                "can_ingest_as_new_risk": False,
                "message": f"机器学习漂移扫描暂不可用：{safe_err}",
                "top_alerts": [],
            }
            msg = outcome["message"]
            avail = False
            data_quality = "unavailable"
            gaps = [msg]
            sample_size = 0
        duration_ms = int((time.monotonic() - t0) * 1000)
        calls.append(
            {
                "step": step_no,
                "tool": "predict_quality_ml",
                "label": label,
                "arg_summary": "全厂过程漂移扫描",
                "arguments": {"top_k": 8},
                "reason": "定时巡检必查：扫描高风险与过程漂移机台",
                "source": "real_ml",
                "source_label": "真实 MOM 预测与漂移模型",
                "sample_size": sample_size,
                "data_quality": data_quality,
                "available": avail,
                "message": msg,
                "gaps": gaps,
                "duration_ms": duration_ms,
                "result": outcome,
                "_compact": json.dumps(outcome, ensure_ascii=False, default=str),
            }
        )
        _emit_event(
            "tool_end",
            {
                "step": step_no,
                "tool": "predict_quality_ml",
                "label": label,
                "arg_summary": "全厂过程漂移扫描",
                "status": "done" if avail else "unavailable",
                "message": msg,
                "source_label": "真实 MOM 预测与漂移模型",
                "sample_size": sample_size,
                "duration_ms": duration_ms,
            },
        )
        return outcome

    def _run_historical_risks() -> dict[str, Any]:
        step_no = len(calls) + 1
        label = _tool_label("search_historical_risks")
        _emit_progress("search_historical_risks", f"巡检工作流：{label}")
        _emit_event(
            "tool_start",
            {
                "step": step_no,
                "tool": "search_historical_risks",
                "label": label,
                "arg_summary": "近期待处理/跟踪风险",
                "arguments": {"scenario": norm_scenario, "limit": 8},
                "round": 1,
                "reason": "对照历史风险台账以识别延续或升级风险",
            },
        )
        t0 = time.monotonic()
        try:
            out = search_historical_risks(scenario=norm_scenario, limit=8)
            msg = f"命中 {out.get('count', 0)} 条历史风险记录"
            avail = True
        except Exception as exc:  # noqa: BLE001
            out = {"count": 0, "records": [], "message": f"历史风险查询异常：{exc.__class__.__name__}"}
            msg = out["message"]
            avail = False
        duration_ms = int((time.monotonic() - t0) * 1000)
        calls.append(
            {
                "step": step_no,
                "tool": "search_historical_risks",
                "label": label,
                "arg_summary": "近期待处理/跟踪风险",
                "arguments": {"scenario": norm_scenario, "limit": 8},
                "reason": "对照历史风险台账以识别延续或升级风险",
                "source": "memory",
                "source_label": "风险事件台账",
                "sample_size": out.get("count", 0),
                "data_quality": "ok" if avail else "unavailable",
                "available": avail,
                "message": msg,
                "gaps": [],
                "duration_ms": duration_ms,
                "result": out,
                "_compact": json.dumps(out, ensure_ascii=False, default=str),
            }
        )
        _emit_event(
            "tool_end",
            {
                "step": step_no,
                "tool": "search_historical_risks",
                "label": label,
                "arg_summary": "近期待处理/跟踪风险",
                "status": "done" if avail else "unavailable",
                "message": msg,
                "source_label": "风险事件台账",
                "sample_size": out.get("count", 0),
                "duration_ms": duration_ms,
            },
        )
        return out

    recalled_memories = retrieve_long_term_memories(
        query=effective_task,
        scenario=norm_scenario,
        limit=10,
        team_only=True,
    )

    _emit_plan()
    _emit_event("status", {"stage": "thinking", "message": "巡检工作流：正在采集窗口基础质量数据…"})

    with record_load_scope(max_pages=REAL_MAX_PAGES_PER_TYPE, cancel_event=cancel_event):
        # Stage 1: Core Baseline
        summary_res = _run_data_tool("get_yield_summary", reason="定时巡检必查：核对窗口抽检总量、合格率与数据覆盖")
        if _is_cancelled():
            cancelled = True
        if not cancelled:
            _run_data_tool("evaluate_quality_rules", reason="定时巡检必查：执行质量预警规则检查")
        current_plan = _set_plan_step(current_plan, "patrol_1", "done")
        current_plan = _set_plan_step(current_plan, "patrol_2", "in_progress")
        _emit_plan()

        # Stage 2: Measurement Process + LED ML Drift Scan
        if not cancelled:
            if _is_cancelled():
                cancelled = True
            else:
                _run_data_tool("analyze_measurement_process", reason="定时巡检必查：检查连续测量值波动、离群与距下限裕量")
        if not cancelled and norm_scenario == "led":
            if _is_cancelled():
                cancelled = True
            else:
                ml_outcome = _run_ml_scan()
        current_plan = _set_plan_step(current_plan, "patrol_2", "done")
        current_plan = _set_plan_step(current_plan, "patrol_3", "in_progress")
        _emit_plan()

        # Stage 3: Signal-Driven Deterministic Deep Dive
        cats = set(categories)
        summary_data = (summary_res.get("data") or {}) if isinstance(summary_res, dict) else {}
        fail_qty = int(summary_data.get("fail_qty") or 0)
        meas_findings = list(((results_map.get("analyze_measurement_process") or {}).get("data") or {}).get("findings") or [])
        ml_alerts = (
            list((ml_outcome or {}).get("top_alerts") or [])
            if (ml_outcome and ml_outcome.get("ok") and ml_outcome.get("can_ingest_as_new_risk"))
            else []
        )
        radar_triggered = list((ml_radar or {}).get("triggered_machines") or []) if isinstance(ml_radar, dict) else []

        deep_dive_notes: list[str] = []
        need_equip = bool(
            (cats & {"equipment", "defect_concentration"})
            or fail_qty > 0
            or any(f.get("kind") in {"equipment_diff", "equipment_shift", "margin_tight"} for f in meas_findings)
            or radar_triggered
            or any(a.get("risk_level") == "high" and not a.get("is_recent_dismissed") for a in ml_alerts)
        )
        need_trend = bool((cats & {"yield_drop", "trend", "material_lot"}) or fail_qty > 0)
        need_batch = bool("material_lot" in cats)

        if not cancelled:
            if need_equip and not _is_cancelled():
                _run_data_tool("group_quality_metrics", {"group_by": "equipment"}, reason="按设备分组核查异常集中度")
                deep_dive_notes.append("设备分组")
                if fail_qty > 0 and not _is_cancelled():
                    _run_data_tool("get_defect_distribution", reason="统计主要不合格类型分布")
                    deep_dive_notes.append("不良分布")
            if need_trend and not _is_cancelled():
                grain = "hour" if norm_scenario == "smt" else "day"
                _run_data_tool("get_yield_trend", {"grain": grain}, reason="查看窗口合格率时间趋势")
                _run_data_tool("detect_trend_anomaly", {"grain": grain}, reason="统计检验趋势偏移")
                deep_dive_notes.append("趋势偏移")
            if need_batch and not _is_cancelled():
                _run_data_tool("group_quality_metrics", {"group_by": "batch"}, reason="按批次分组核查物料异常假设")
                _run_data_tool("get_batch_trace", reason="对异常批次做有限过站与配粉追溯")
                deep_dive_notes.append("批次追溯")
            if _is_cancelled():
                cancelled = True

        if deep_dive_notes:
            current_plan = _set_plan_step(current_plan, "patrol_3", "done", note=f"已下钻：{'、'.join(deep_dive_notes)}")
        else:
            current_plan = _set_plan_step(current_plan, "patrol_3", "skipped", note="当前无显著不合格或设备集中信号，跳过下钻")
        current_plan = _set_plan_step(current_plan, "patrol_4", "in_progress")
        _emit_plan()

        # Stage 4: Historical Risk Ledger + Knowledge SOP
        if not cancelled and not _is_cancelled():
            historical_risks_data = _run_historical_risks()
            has_signals = bool(cats or meas_findings or radar_triggered or any(a.get("risk_level") in {"high", "medium"} for a in ml_alerts))
            if has_signals and not _is_cancelled():
                q_bits = list(cats) + [str(f.get("title") or "") for f in meas_findings[:2]]
                if norm_scenario == "led":
                    q_bits.append("拉力 推力 过程漂移 排查")
                else:
                    q_bits.append("SMT 贴片 焊接 不良 排查")
                _run_data_tool(
                    "search_quality_knowledge",
                    {"query": " ".join(x for x in q_bits if x).strip(), "keywords": list(cats)},
                    reason="检索对应工艺排查 SOP 作为巡检建议参考",
                )
        if _is_cancelled():
            cancelled = True
        current_plan = _set_plan_step(current_plan, "patrol_4", "done")
        current_plan = _set_plan_step(current_plan, "patrol_5", "in_progress")
        _emit_plan()

    # Stage 5: Deterministic Risk Assembly + Single-Shot LLM Synthesis
    state: dict[str, Any] = {
        "scenario": norm_scenario,
        "task": effective_task,
        "start_time": start_time or "",
        "end_time": end_time or "",
        "filters": base_filters,
        "case_id": "",
        "steps": len(calls),
        "calls": calls,
        "results": results_map,
        "stop_reason": "分析已取消" if cancelled else "确定性巡检工作流已完成全部必查与定向下钻步骤",
        "evidence_sufficient": not cancelled,
        "categories": categories,
        "knowledge": knowledge_items,
        "cancelled": cancelled,
        "thread_id": thread_id,
    }
    state["risks"] = _build_risks(state)

    if (
        ml_outcome
        and ml_outcome.get("ok")
        and ml_outcome.get("can_ingest_as_new_risk")
        and (ml_outcome.get("top_alerts") or [])
    ):
        ml_risks: list[dict[str, Any]] = []
        for al in (ml_outcome.get("top_alerts") or [])[:5]:
            if al.get("is_recent_dismissed"):
                continue
            lvl = al.get("risk_level") or "medium"
            if lvl not in {"high", "medium"}:
                continue
            sev = "high" if lvl == "high" else "medium"
            sigs = [str(s) for s in (al.get("signals") or []) if s]
            p15_val = al.get("pred_next_fmin_p15")
            fallback_ev = (
                f"下卡保守下界 {p15_val}g（LSL {al.get('spec_low')}g）"
                if p15_val is not None
                else f"最近最弱点 {al.get('latest_f_min')}g（LSL {al.get('spec_low')}g）"
            )
            ml_risks.append(
                {
                    "title": f"{al.get('equip_id')}（{al.get('check_item')}）{al.get('risk_level_label') or '过程漂移风险'}",
                    "object": str(al.get("equip_id") or ""),
                    "check_item": str(al.get("check_item") or ""),
                    "kind": "潜在风险",
                    "level": sev,
                    "severity": sev,
                    "severity_label": "高" if sev == "high" else "中",
                    "rule_label": "过程预测与漂移预警",
                    "evidence": "；".join(sigs[:2]) if sigs else fallback_ev,
                    "signals": sigs,
                    "evidence_source": "过程预测与漂移模型",
                }
            )
        existing_objs = {str(r.get("object") or "").lower() for r in state["risks"]}
        for mr in ml_risks:
            if str(mr.get("object") or "").lower() not in existing_objs:
                state["risks"].append(mr)

    coverage = _coverage_from_state(state)
    summary = (results_map.get("get_yield_summary") or {}).get("data") or {}
    groups = fallback_recommendations(state["risks"])
    _tpl_diag, template_recs, hypotheses = _compose_template(state)

    settings = get_settings()
    llm_used = False
    degraded = False
    degrade_reason = ""
    final_content = ""
    prompt_tokens_est = 0

    if not cancelled and settings.llm_api_key and settings.llm_base_url and settings.llm_model:
        _emit_event("status", {"stage": "composing", "message": "巡检工作流：正在基于实测证据生成巡检报告…"})
        evidence_bundle = {
            "scenario": norm_scenario,
            "instruction": effective_task,
            "time_window_shanghai": {
                "start": to_shanghai_iso(start_time) if start_time else "",
                "end": to_shanghai_iso(end_time) if end_time else "",
            },
            "ml_radar": ml_radar,
            "tool_evidence": [
                {"tool": c["tool"], "label": c["label"], "summary": c.get("_compact") or c.get("message")}
                for c in calls
            ],
            "merged_risks": state["risks"][:8],
            "historical_risks": (historical_risks_data or {}).get("records", [])[:6],
        }
        sys_parts = [PATROL_SYNTHESIS_SYSTEM_PROMPT]
        mem_block = format_memories_for_prompt(recalled_memories)
        if mem_block:
            sys_parts.append(mem_block)
        user_msg = (
            "以下是本轮确定性巡检工作流采集的全部实测证据包，请直接据此撰写简洁、准确的巡检报告：\n"
            + json.dumps(evidence_bundle, ensure_ascii=False, default=str)
        )
        llm_messages = [
            {"role": "system", "content": "\n\n".join(sys_parts)},
            {"role": "user", "content": user_msg},
        ]
        prompt_tokens_est = sum(estimate_tokens(m["content"]) for m in llm_messages)
        try:
            turn = chat_completion_turn(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                messages=llm_messages,
                tools=None,
                temperature=0.2,
                max_tokens=settings.llm_max_output_tokens,
                on_delta=lambda piece: _emit_event("token", {"delta": piece}),
                cancel_event=cancel_event,
            )
            final_content = (turn.get("content") or "").strip()
            if final_content:
                llm_used = True
            else:
                degraded = True
                degrade_reason = "巡检总结模型返回空内容，已使用确定性规则报告。"
        except LLMClientError as exc:
            degraded = True
            degrade_reason = f"巡检总结模型调用失败（{exc}），已降级为确定性规则报告。"
        except Exception as exc:  # noqa: BLE001
            degraded = True
            degrade_reason = f"巡检总结模型调用异常（{exc.__class__.__name__}），已降级为确定性规则报告。"
    elif not cancelled:
        degraded = True
        degrade_reason = "未配置大模型参数，巡检报告由确定性规则与统计工作流直接生成。"

    llm_title = ""
    dynamic_sections: list[dict[str, str]] = []
    body_markdown_clean = ""
    if llm_used and final_content:
        parsed_doc = _parse_report_markdown(final_content)
        llm_title = parsed_doc["title"]
        parsed_paras = parsed_doc["executive"]
        llm_recs = parsed_doc["recommendations"]
        body_markdown_raw = parsed_doc["body_markdown"]
        dynamic_sections = [
            {
                "heading": _clean_report_prose(_sanitize_public_text(sec["heading"])),
                "markdown": _clean_report_prose(_sanitize_public_text(sec["markdown"])),
            }
            for sec in (parsed_doc["sections"] or [])
            if (sec.get("markdown") or "").strip()
        ]
        body_markdown_clean = _clean_report_prose(_sanitize_public_text(body_markdown_raw)) if body_markdown_raw else ""
        exec_paras = [_clean_report_prose(_sanitize_public_text(p)) for p in parsed_paras if _sanitize_public_text(p)]
        if not exec_paras:
            exec_paras = fallback_executive(summary, coverage, state["risks"])
        if llm_recs:
            clean_recs = [
                _clean_report_prose(_sanitize_public_text(r))
                for r in llm_recs
                if _clean_report_prose(_sanitize_public_text(r))
            ]
            if clean_recs:
                groups["methods"] = clean_recs[:5]
    else:
        exec_paras = fallback_executive(summary, coverage, state["risks"])

    state["executive"] = exec_paras[:2]
    state["diagnosis"] = _sanitize_public_text("\n\n".join(exec_paras[:2]))
    state["recommendations"] = list(groups.get("methods") or template_recs)
    state["recommendation_groups"] = groups
    state["hypotheses"] = hypotheses
    state["llm_used"] = llm_used
    state["degraded"] = degraded
    state["degrade_reason"] = degrade_reason
    state["model_note"] = (
        "由确定性巡检工作流按固定口径采集数据并经单次大模型汇总撰写；所有数值与风险均来自实测计算。"
        if llm_used
        else "由确定性巡检工作流按固定口径采集数据并直接由程序归并生成。"
    )

    report = _build_report(state)
    if ml_outcome and not ml_outcome.get("can_ingest_as_new_risk"):
        ml_lim = (
            ml_outcome.get("data_status_message")
            or ml_outcome.get("message")
            or "过程预测快照非新鲜有效状态，历史告警未计入本轮新增风险。"
        )
        lims = list(report.get("limitations") or [])
        if ml_lim not in lims:
            lims.append(ml_lim)
            report["limitations"] = lims
            if isinstance(report.get("conclusion"), dict):
                report["conclusion"]["limitations"] = lims
    formal_title = llm_title or _formal_fallback_title(norm_scenario, effective_task)
    if isinstance(report.get("header"), dict):
        report["header"]["name"] = formal_title
        if not report["header"].get("data_source"):
            report["header"]["data_source"] = getattr(active_provider, "source_label", "") or "真实 MOM（只读）"
            report["header"]["data_source_code"] = getattr(active_provider, "source", "") or "real"
        st_sh = to_shanghai_iso(start_time) if start_time else ""
        et_sh = to_shanghai_iso(end_time) if end_time else ""
        if st_sh and et_sh:
            report["header"]["time_range_label"] = f"{st_sh[:16].replace('T', ' ')} 至 {et_sh[:16].replace('T', ' ')}"
    if body_markdown_clean:
        report["body_markdown"] = body_markdown_clean
    if dynamic_sections:
        report["sections"] = dynamic_sections

    checked = quality_check(
        executive=list((report.get("summary") or {}).get("executive") or exec_paras[:2]),
        metrics=report.get("metrics") or {},
        risks=report.get("risks") or [],
        recommendations=report.get("recommendation_groups") or groups,
        limitations=list(report.get("limitations") or []),
    )
    if checked.get("executive"):
        report["summary"]["executive"] = checked["executive"]
        report["summary"]["narrative"] = "\n".join(checked["executive"])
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
    report["quality_check"] = {
        "issues": checked.get("issues") or [],
        "fixes": checked.get("fixes") or [],
        "passed": bool(checked.get("passed")),
    }

    if not cancelled:
        current_plan = _set_plan_step(current_plan, "patrol_5", "done")
        _emit_plan()

    public_calls = [{k: v for k, v in c.items() if k != "_compact"} for c in calls]
    return {
        "response_type": "report",
        "agent_mode": "patrol_workflow",
        "plan_mode": False,
        "plan": current_plan,
        "trace_metrics": {
            "duration_ms": int((time.monotonic() - started_at) * 1000),
            "prompt_tokens_est": prompt_tokens_est,
            "output_tokens_est": estimate_tokens(state["diagnosis"] or final_content or ""),
            "context_compacted": False,
        },
        "thread_id": thread_id,
        "scenario": norm_scenario,
        "task": effective_task,
        "case_id": None,
        "start_time": start_time or "",
        "end_time": end_time or "",
        "start_time_shanghai": to_shanghai_iso(start_time),
        "end_time_shanghai": to_shanghai_iso(end_time),
        "filters": base_filters,
        "tool_calls": public_calls,
        "tool_names": [c.get("tool") for c in public_calls],
        "steps": len(public_calls),
        "stop_reason": state["stop_reason"],
        "evidence_sufficient": not cancelled,
        "diagnosis": state["diagnosis"],
        "recommendations": state["recommendations"],
        "hypotheses": hypotheses,
        "risks": state["risks"],
        "knowledge": knowledge_items,
        "recalled_memories": [
            {
                "id": m.get("id"),
                "category": m.get("category"),
                "category_label": m.get("category_label"),
                "content": m.get("content"),
            }
            for m in recalled_memories
        ],
        "used_skills": [],
        "categories": categories or list(_categories(state)),
        "llm_used": llm_used,
        "degraded": degraded,
        "degrade_reason": degrade_reason,
        "disclaimer": COPILOT_DISCLAIMER,
        "rule_disclaimer": DEMO_RULE_DISCLAIMER,
        "report": report,
        "coverage": report.get("coverage"),
        "model_note": state["model_note"],
        "cancelled": cancelled,
    }
