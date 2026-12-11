from __future__ import annotations

import asyncio
import copy
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.envelope import fail, ok
from app.config import get_settings
from app.constants import COPILOT_DISCLAIMER, QUALITY_YIELD_NOTE, SCENARIO_LED, SCENARIO_SMT, normalize_scenario
from app.core.auth import (
    PERM_ANALYSIS_RUN,
    AuthUser,
    ensure_scenario_access,
    get_current_user,
    require_perm,
)
from app.core.agent.analyze import run_analysis
from app.core.quality.cases import get_case, list_cases
from app.core.quality.loader import (
    OVERVIEW_MAX_PAGES_PER_TYPE,
    REAL_MAX_PAGES_PER_TYPE,
    default_quality_window,
    load_records,
    provider_for,
    record_load_scope,
)
from app.core.agent.jobs import cancel_job, get_job, get_job_obj, respond_job, retry_job, start_job, wait_job_events
from app.core.quality.compute import analyze_measurements
from app.core.quality.coverage import classify_coverage
from app.core.quality.tools import (
    compare_quality_metrics,
    get_defect_distribution,
    get_yield_summary,
    get_yield_trend,
    group_quality_metrics,
    evaluate_quality_rules,
)
from app.core.providers.http_cache import get_http_cache, make_cache_key
from app.db.analyses import get_analysis, list_analyses, save_analysis

router = APIRouter(tags=["quality"])


def _filters(process: str | None, line: str | None, product: str | None, machine: str | None, batch: str | None) -> dict[str, Any]:
    data = {}
    if process:
        data["process"] = process
    if line:
        data["line"] = line
    if product:
        data["product"] = product
    if machine:
        data["machine"] = machine
    if batch:
        data["batch"] = batch
    return data


def _source_from_tools(*tools) -> tuple[str, str]:
    for tool in tools:
        if tool and tool.source:
            return tool.source, tool.source_label
    settings = get_settings()
    return settings.source_code, settings.source_label


@router.get("/quality/cases")
def quality_cases():
    return ok({"records": list_cases()}, message="两个演示案例，数据均为演示/模拟或在真实 LED 上叠加演示批次", disclaimer=COPILOT_DISCLAIMER)


def _overview_cache_key(
    scenario: str,
    start_time: str | None,
    end_time: str | None,
    filters: dict[str, Any],
    case_id: str | None,
    sample: str,
) -> str:
    return make_cache_key(
        "GET",
        "local://quality/overview",
        params={
            "scenario": scenario,
            "start_time": start_time or "",
            "end_time": end_time or "",
            "filters": json.dumps(filters or {}, sort_keys=True, default=str, ensure_ascii=False),
            "case_id": case_id or "",
            "sample": sample,
        },
    )


def _attach_last_analysis(data: dict[str, Any]) -> dict[str, Any]:
    last = list_analyses(limit=1)
    data["last_analysis"] = last[0] if last else None
    return data


@router.get("/quality/overview")
def quality_overview(
    scenario: str = Query(SCENARIO_LED),
    start_time: str | None = None,
    end_time: str | None = None,
    process: str | None = None,
    line: str | None = None,
    product: str | None = None,
    machine: str | None = None,
    batch: str | None = None,
    case_id: str | None = None,
    sample: str = Query("overview", description="overview=工作台首屏抽样；full=按所选窗口做更完整分页扫描"),
):
    case = get_case(case_id) if case_id else None
    if case:
        scenario = case["scenario"]
        start_time = start_time or case["start_time"]
        end_time = end_time or case["end_time"]
    scenario = normalize_scenario(scenario)
    if scenario not in {SCENARIO_LED, SCENARIO_SMT}:
        return fail(f"质量分析工作台支持 led / smt 场景，当前为 {scenario}", status_code=400)
    if not start_time and not end_time and not case:
        start_time, end_time = default_quality_window(scenario)
    filters = _filters(process, line, product, machine, batch)
    if case:
        filters = {**(case.get("filters") or {}), **filters}
    sample_mode = "full" if str(sample).strip().lower() == "full" else "overview"
    max_pages = REAL_MAX_PAGES_PER_TYPE if sample_mode == "full" else OVERVIEW_MAX_PAGES_PER_TYPE
    cache_key = _overview_cache_key(scenario, start_time, end_time, filters, case_id, sample_mode)
    cache = get_http_cache()
    hit = cache.get(cache_key)
    if hit is not None and isinstance(hit.value, dict) and hit.value.get("ok"):
        body = copy.deepcopy(hit.value)
        if isinstance(body.get("data"), dict):
            _attach_last_analysis(body["data"])
        meta = hit.as_meta(cached=True)
        body["cached"] = True
        body["cache_ttl_sec"] = meta.get("cache_ttl_sec")
        body["cached_at"] = meta.get("cached_at")
        return body

    grain = "hour" if scenario == SCENARIO_SMT else "day"
    provider = provider_for(case_id=case_id, force_mock=(scenario == SCENARIO_SMT))
    kw = dict(start_time=start_time, end_time=end_time, filters=filters, provider=provider)
    with record_load_scope(max_pages=max_pages):
        loaded = load_records(scenario, **kw)
        summary = get_yield_summary(scenario, **kw)
        trend = get_yield_trend(scenario, grain=grain, **kw)
        defects = get_defect_distribution(scenario, **kw)
        by_process = group_quality_metrics(scenario, group_by="process", **kw)
        by_equipment = group_quality_metrics(scenario, group_by="equipment", **kw)
        compare = compare_quality_metrics(scenario, dimension="equipment", **kw)
        rules = evaluate_quality_rules(scenario, **kw)
    source, label = _source_from_tools(summary)
    risks = []
    for hit_rule in (rules.data or {}).get("hits") or []:
        risks.append(
            {
                "object": hit_rule.get("name"),
                "risk_type": hit_rule.get("risk_type"),
                "level": hit_rule.get("level"),
                "kind": hit_rule.get("kind"),
                "phenomenon": hit_rule.get("message"),
                "triggered_rules": [hit_rule.get("id")],
                "suggested_checks": [hit_rule.get("recommendation")] if hit_rule.get("recommendation") else [],
                "demo": True,
            }
        )
    extras = loaded.extras or {}
    truncated = bool(extras.get("truncated"))
    sampled = bool(extras.get("sampled") or (truncated and sample_mode == "overview"))
    coverage = classify_coverage(
        source=summary.source,
        connected=loaded.connected,
        sample_size=len(loaded.records or []),
        extras=extras,
        message=loaded.message,
    )
    measurements = analyze_measurements(loaded.records or [])
    data = {
        "scenario": scenario,
        "case_id": case_id,
        "start_time": start_time,
        "end_time": end_time,
        "start_time_shanghai": (summary.time_range or {}).get("start_shanghai"),
        "end_time_shanghai": (summary.time_range or {}).get("end_shanghai"),
        "filters": filters,
        "summary": summary.as_dict(),
        "trend": trend.as_dict(),
        "defects": defects.as_dict(),
        "by_process": by_process.as_dict(),
        "by_equipment": by_equipment.as_dict(),
        "compare": compare.as_dict(),
        "rules": rules.as_dict(),
        "risks": risks,
        "yield_note": QUALITY_YIELD_NOTE,
        "scene_data_source": source,
        "scene_data_source_label": label,
        "truncated": truncated,
        "sampled": sampled,
        "reported_total": extras.get("reported_total"),
        "pages_per_type": extras.get("pages_per_type") or max_pages,
        "sample_mode": sample_mode,
        "coverage": coverage,
        "measurements": measurements,
        "included_time_min_shanghai": extras.get("included_time_min_shanghai"),
        "included_time_max_shanghai": extras.get("included_time_max_shanghai"),
    }
    gaps = []
    for item in (summary, trend, defects, rules):
        for g in item.gaps:
            if g not in gaps:
                gaps.append(g)
    for g in loaded.gaps or []:
        if g not in gaps:
            gaps.append(g)
    _attach_last_analysis(data)
    settings = get_settings()
    body = ok(
        data,
        message=summary.message,
        gaps=gaps,
        extra={
            "data_source": source,
            "data_source_label": label,
            "cached": False,
            "cache_ttl_sec": settings.cache_ttl_sec,
            "cached_at": None,
        },
        disclaimer=COPILOT_DISCLAIMER + QUALITY_YIELD_NOTE,
    )
    # 只缓存成功结果；失败响应不得写入。
    if loaded.connected or source == "mock":
        cache.set(cache_key, copy.deepcopy(body), settings.cache_ttl_sec)
    return body


class AnalyzeRequest(BaseModel):
    scenario: str = SCENARIO_LED
    task: str = ""
    start_time: str | None = None
    end_time: str | None = None
    process: str | None = None
    line: str | None = None
    product: str | None = None
    machine: str | None = None
    batch: str | None = None
    case_id: str | None = None
    filters: dict[str, Any] | None = None
    async_mode: bool = False
    follow_up_of: int | None = None
    conversation_id: str | None = None
    thread_id: str | None = None
    skill_name: str | None = None
    plan_mode: bool = False


def _analyze_request_payload(req: AnalyzeRequest) -> dict[str, Any] | Any:
    case = get_case(req.case_id) if req.case_id else None
    scenario = normalize_scenario(case["scenario"] if case else req.scenario)
    if scenario not in {SCENARIO_LED, SCENARIO_SMT}:
        return fail(f"自动分析支持 led / smt 场景，当前为 {scenario}", status_code=400)
    start_time = req.start_time or (case or {}).get("start_time")
    end_time = req.end_time or (case or {}).get("end_time")
    if start_time and end_time:
        from app.timeutil import parse_utc

        s_dt = parse_utc(start_time)
        e_dt = parse_utc(end_time)
        if s_dt and e_dt and s_dt > e_dt:
            return fail("开始时间不能晚于结束时间，请重新选择时间窗口", status_code=400)
    filters = {**((case or {}).get("filters") or {}), **(req.filters or {})}
    filters.update(_filters(req.process, req.line, req.product, req.machine, req.batch))
    raw_task = (req.task or "").strip()
    display_task = raw_task or (case or {}).get("task") or "请分析该时间窗口的质量风险"
    from app.core.agent.intent import classify_user_intent

    intent_mode, _intent_subtype = classify_user_intent(
        raw_task,
        case_id=req.case_id,
        filters=filters,
    )
    task = display_task
    if intent_mode != "chat" and req.follow_up_of:
        previous = get_analysis(int(req.follow_up_of))
        if previous and previous.get("task"):
            task = f"在前一次分析（#{req.follow_up_of}）基础上继续：{task}"
    from app.db import copilot as conv_store

    conversation_id = req.conversation_id
    thread_id = req.thread_id
    assistant_message_id = None
    if conversation_id:
        conv = conv_store.get_conversation(conversation_id)
        if conv:
            thread_id = thread_id or conv.get("thread_id")
            conv_store.add_message(conversation_id, role="user", text=display_task)
            assistant_message_id = conv_store.add_message(
                conversation_id, role="assistant", text="", status="queued"
            )["id"]
    return {
        "scenario": scenario,
        "task": task,
        "raw_task": raw_task,
        "intent_mode": intent_mode,
        "start_time": start_time,
        "end_time": end_time,
        "filters": filters,
        "case_id": req.case_id,
        "force_mock": scenario == SCENARIO_SMT,
        "provider": provider_for(case_id=req.case_id, force_mock=(scenario == SCENARIO_SMT)),
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "skill_name": (req.skill_name or "").strip().lower() or None,
        "plan_mode": bool(req.plan_mode),
        "assistant_message_id": assistant_message_id,
    }


def _assert_job_owner(job: dict[str, Any] | None, user: AuthUser) -> dict[str, Any]:
    if not job:
        raise HTTPException(status_code=404, detail="分析任务不存在")
    if user.auth_enabled and not user.is_admin:
        owner = job.get("owner_user_id")
        if owner and owner != user.id:
            raise HTTPException(status_code=403, detail="无权访问他人的分析任务")
    return job


@router.post("/agent/analyze")
def analyze(req: AnalyzeRequest, user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN))):
    prepared = _analyze_request_payload(req)
    if not isinstance(prepared, dict) or "scenario" not in prepared:
        return prepared
    ensure_scenario_access(user, prepared["scenario"])
    if user.auth_enabled:
        if prepared.get("conversation_id"):
            from app.db import copilot as conv_store

            conv = conv_store.get_conversation(prepared["conversation_id"])
            if conv and not user.is_admin and conv.get("owner_user_id") not in {None, user.id}:
                return fail("无权在他人会话中发起分析", status_code=403)
        prepared["owner_user_id"] = user.id
        prepared["user_context"] = user.as_public_dict()
    if req.async_mode:
        job = start_job(prepared)
        if prepared.get("assistant_message_id") and job.get("job_id"):
            from app.db import copilot as conv_store

            conv_store.update_message(prepared["assistant_message_id"], job_id=job["job_id"])
        return ok(job, message="正在回复" if prepared.get("intent_mode") == "chat" else "分析已开始", disclaimer=COPILOT_DISCLAIMER)
    result = run_analysis(
        scenario=prepared["scenario"],
        task=prepared.get("task") or "",
        raw_task=prepared.get("raw_task"),
        start_time=prepared.get("start_time"),
        end_time=prepared.get("end_time"),
        filters=prepared.get("filters") or {},
        case_id=prepared.get("case_id"),
        provider=prepared.get("provider"),
        thread_id=prepared.get("thread_id"),
        conversation_id=prepared.get("conversation_id"),
        skill_name=prepared.get("skill_name"),
        plan_mode=bool(prepared.get("plan_mode")),
        user_context=prepared.get("user_context"),
    )
    if result.get("response_type") == "chat":
        if prepared.get("conversation_id"):
            from app.core.agent.intent import maybe_update_conversation_title
            from app.db import copilot as conv_store

            conv_store.update_message(
                prepared["assistant_message_id"],
                status="completed",
                result=result,
                text=result.get("reply") or "",
            ) if prepared.get("assistant_message_id") else None
            maybe_update_conversation_title(
                prepared["conversation_id"],
                user_text=str(prepared.get("raw_task") or prepared.get("task") or ""),
                assistant_text=str(result.get("reply") or ""),
                scenario=prepared["scenario"],
                response_type="chat",
                background=False,
            )
        from app.core.agent.memory import maybe_extract_memories_after_turn

        maybe_extract_memories_after_turn(
            user_text=str(prepared.get("raw_task") or prepared.get("task") or ""),
            assistant_text=str(result.get("reply") or ""),
            scenario=prepared["scenario"],
            conversation_id=prepared.get("conversation_id"),
            tool_names=list(result.get("tool_names") or []),
            background=True,
        )
        return ok(
            result,
            message="回复完成",
            disclaimer=COPILOT_DISCLAIMER,
        )
    source = "mock"
    label = "模拟 MOM"
    for call in result.get("tool_calls") or []:
        if call.get("source"):
            source = call["source"]
            label = call.get("source_label") or label
            break
    saved = save_analysis(
        result,
        source=source,
        source_label=label,
        owner_user_id=user.id if user.auth_enabled else None,
    )
    if prepared.get("conversation_id"):
        from app.core.agent.intent import maybe_update_conversation_title
        from app.db import copilot as conv_store

        conv_store.update_message(
            prepared["assistant_message_id"],
            status="completed",
            analysis_id=saved.get("analysis_id"),
            result=saved,
            text=((saved.get("report") or {}).get("summary") or {}).get("headline") or saved.get("diagnosis") or "",
        ) if prepared.get("assistant_message_id") else None
        conv_store.ingest_analysis_risks(saved, conversation_id=prepared["conversation_id"])
        maybe_update_conversation_title(
            prepared["conversation_id"],
            user_text=str(prepared.get("raw_task") or prepared.get("task") or ""),
            assistant_text=str(saved.get("diagnosis") or ""),
            scenario=prepared["scenario"],
            response_type="report",
            preferred_title=str((((saved.get("report") or {}).get("header") or {}).get("name")) or ""),
            background=False,
        )
    from app.core.agent.memory import maybe_extract_memories_after_turn

    maybe_extract_memories_after_turn(
        user_text=str(prepared.get("raw_task") or prepared.get("task") or ""),
        assistant_text=str(saved.get("diagnosis") or ""),
        scenario=prepared["scenario"],
        conversation_id=prepared.get("conversation_id"),
        tool_names=list(saved.get("tool_names") or []),
        background=True,
    )
    return ok(
        saved,
        message="分析完成" if not saved.get("degraded") else saved.get("degrade_reason") or "已降级",
        extra={"data_source": source, "data_source_label": label},
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.get("/analyses")
def analyses(limit: int = 20, user: AuthUser = Depends(get_current_user)):
    rows = list_analyses(limit=limit)
    if user.auth_enabled and not user.is_admin:
        rows = [r for r in rows if user.can_access_scenario(r.get("scenario"))]
    return ok({"records": rows}, disclaimer=COPILOT_DISCLAIMER)


@router.get("/analyses/{analysis_id}")
def analysis_detail(analysis_id: int, user: AuthUser = Depends(get_current_user)):
    row = get_analysis(analysis_id)
    if not row:
        return fail("分析记录不存在", status_code=404)
    ensure_scenario_access(user, row.get("scenario"))
    if user.auth_enabled and not user.is_admin:
        owner = row.get("owner_user_id")
        if owner and owner != user.id:
            return fail("无权查看他人的私有分析报告", status_code=403)
    return ok(
        row,
        extra={"data_source": row.get("source"), "data_source_label": row.get("source_label")},
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.get("/agent/jobs/{job_id}")
def analysis_job(job_id: str, user: AuthUser = Depends(get_current_user)):
    job = _assert_job_owner(get_job(job_id), user)
    return ok(job, message=job.get("progress", {}).get("message") or job["status"], disclaimer=COPILOT_DISCLAIMER)


@router.get("/agent/jobs/{job_id}/stream")
async def analysis_job_stream(job_id: str, request: Request, after: int = 0, user: AuthUser = Depends(get_current_user)):
    job = get_job(job_id)
    if not job:
        return fail("分析任务不存在", status_code=404)
    _assert_job_owner(job, user)
    last_id_hdr = request.headers.get("last-event-id")
    seq = after
    if last_id_hdr and str(last_id_hdr).isdigit():
        seq = max(seq, int(last_id_hdr))

    async def event_gen():
        nonlocal seq
        while True:
            if await request.is_disconnected():
                break
            events, finished = await asyncio.to_thread(wait_job_events, job_id, seq, 12.0)
            if not events:
                if finished:
                    break
                yield ": keepalive\n\n"
                continue
            for ev in events:
                seq = int(ev.get("seq") or seq)
                ev_type = str(ev.get("type") or "message")
                payload = json.dumps(ev.get("data") or {}, ensure_ascii=False, default=str)
                yield f"id: {seq}\nevent: {ev_type}\ndata: {payload}\n\n"
            if finished:
                break

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


class JobRespondRequest(BaseModel):
    interaction_id: str | None = None
    decision: str = "reply"  # reply | approve | reject
    selected_option: str | None = None
    text: str = ""


@router.post("/agent/jobs/{job_id}/respond")
def analysis_job_respond(job_id: str, req: JobRespondRequest, user: AuthUser = Depends(get_current_user)):
    _assert_job_owner(get_job(job_id), user)
    job, err = respond_job(job_id, req.model_dump())
    if job is None:
        return fail(err or "分析任务不存在", status_code=404)
    if err:
        return fail(err, status_code=409)
    return ok(job, message="已收到你的确认，正在继续处理", disclaimer=COPILOT_DISCLAIMER)


@router.post("/agent/jobs/{job_id}/cancel")
def analysis_job_cancel(job_id: str, user: AuthUser = Depends(get_current_user)):
    _assert_job_owner(get_job(job_id), user)
    job = cancel_job(job_id)
    if not job:
        return fail("分析任务不存在", status_code=404)
    return ok(job, message="已请求取消", disclaimer=COPILOT_DISCLAIMER)


@router.post("/agent/jobs/{job_id}/retry")
def analysis_job_retry(job_id: str, user: AuthUser = Depends(get_current_user)):
    _assert_job_owner(get_job(job_id), user)
    job = retry_job(job_id)
    if not job:
        return fail("分析任务不存在", status_code=404)
    return ok(job, message="已重新开始分析", disclaimer=COPILOT_DISCLAIMER)
