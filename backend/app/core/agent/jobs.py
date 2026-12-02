"""内存中的异步分析任务（支持 SSE 流式推送、取消、重试与 HITL 人工介入暂停/恢复）。不写 MOM。"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from app.constants import COPILOT_DISCLAIMER
from app.core.agent.analyze import run_analysis
from app.core.quality.loader import provider_for
from app.db.analyses import save_analysis
from app.db import copilot as conv_store

logger = logging.getLogger(__name__)

MAX_JOBS_IN_MEMORY = 128
JOB_RETENTION_SEC = 3600.0
HITL_WAIT_TIMEOUT_SEC = 600.0


@dataclass
class AnalysisJob:
    id: str
    request: dict[str, Any]
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    result: dict[str, Any] | None = None
    error: str = ""
    progress: dict[str, Any] = field(default_factory=dict)
    analysis_id: int | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    cond: threading.Condition = field(default_factory=threading.Condition)
    finished: bool = False
    pending_interaction: dict[str, Any] | None = None
    hitl_event: threading.Event = field(default_factory=threading.Event)
    hitl_response: dict[str, Any] | None = None


_JOBS: dict[str, AnalysisJob] = {}
_LOCK = threading.Lock()


def _prune_jobs_locked() -> None:
    """清理过期的已结束任务，防止内存无限增长；绝不淘汰运行中或等待人工确认的任务。"""
    now = time.time()
    finished_jobs = [
        (jid, j)
        for jid, j in _JOBS.items()
        if j.finished and j.status in {"completed", "failed", "cancelled"}
    ]
    for jid, j in finished_jobs:
        if now - j.updated_at > JOB_RETENTION_SEC:
            _JOBS.pop(jid, None)
    if len(_JOBS) > MAX_JOBS_IN_MEMORY:
        removable = sorted(
            [
                (jid, j)
                for jid, j in _JOBS.items()
                if j.finished and j.status in {"completed", "failed", "cancelled"}
            ],
            key=lambda kv: kv[1].updated_at,
        )
        for jid, _ in removable[: max(0, len(_JOBS) - MAX_JOBS_IN_MEMORY)]:
            _JOBS.pop(jid, None)


def _push_event(job: AnalysisJob, event_type: str, data: dict[str, Any]) -> None:
    with job.cond:
        seq = len(job.events) + 1
        job.events.append({"seq": seq, "type": event_type, "data": data})
        job.cond.notify_all()


def get_job_obj(job_id: str) -> AnalysisJob | None:
    with _LOCK:
        return _JOBS.get(job_id)


def wait_job_events(job_id: str, after_seq: int = 0, timeout: float = 15.0) -> tuple[list[dict[str, Any]], bool]:
    """阻塞等待新的 SSE 事件，返回 (新事件列表, 任务是否已结束)。"""
    job = get_job_obj(job_id)
    if not job:
        return [], True
    with job.cond:
        if len(job.events) <= after_seq and not job.finished:
            job.cond.wait(timeout=timeout)
        new_events = list(job.events[after_seq:])
        done = job.finished and (after_seq + len(new_events) >= len(job.events))
        return new_events, done


def _public(job: AnalysisJob) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "status": job.status,
        "analysis_id": job.analysis_id,
        "error": job.error,
        "progress": job.progress,
        "task": (job.request or {}).get("task"),
        "scenario": (job.request or {}).get("scenario"),
        "intent_mode": (job.request or {}).get("intent_mode") or "analysis",
        "pending_interaction": job.pending_interaction,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "result": job.result,
        "disclaimer": COPILOT_DISCLAIMER,
    }


def get_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        return _public(job) if job else None


def cancel_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return None
        if job.status in {"completed", "failed", "cancelled"}:
            return _public(job)
        job.cancel_event.set()
        job.hitl_event.set()  # 若正处于 HITL 等待，立刻唤醒退出
        job.pending_interaction = None
        job.status = "cancelling"
        job.updated_at = time.time()
        job.progress = {**job.progress, "message": "正在取消分析"}
        snap = _public(job)
    _push_event(job, "status", {"stage": "cancelling", "message": "正在取消分析…"})
    return snap


def cancel_conversation_jobs(conversation_id: str) -> int:
    """删除会话时同步取消其所有未结束后台任务，避免孤儿写入。"""
    if not conversation_id:
        return 0
    targets: list[str] = []
    with _LOCK:
        for jid, job in _JOBS.items():
            if (job.request or {}).get("conversation_id") == conversation_id and not job.finished:
                targets.append(jid)
    for jid in targets:
        cancel_job(jid)
    return len(targets)


def respond_job(job_id: str, response: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """向处于 waiting_input 状态的任务提交人工确认/补充输入，唤醒工作线程继续执行。"""
    with _LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return None, "分析任务不存在"
        if job.status != "waiting_input" or not job.pending_interaction:
            return _public(job), "当前任务不在等待人工确认状态"
        expected_id = job.pending_interaction.get("id")
        given_id = response.get("interaction_id")
        if given_id and expected_id and str(given_id) != str(expected_id):
            return _public(job), "交互标识不匹配，可能已过期"
        job.hitl_response = dict(response)
        job.hitl_event.set()
        job.updated_at = time.time()
        return _public(job), None


def start_job(
    request: dict[str, Any],
    runner: Callable[..., dict[str, Any]] | None = None,
    on_complete: Callable[["AnalysisJob"], None] | None = None,
    *,
    reset_message: bool = False,
) -> dict[str, Any]:
    job = AnalysisJob(id=uuid.uuid4().hex, request=dict(request), status="queued")
    with _LOCK:
        _prune_jobs_locked()
        _JOBS[job.id] = job

    # 在启动工作线程前先同步消息表的 job_id（及重试状态），避免快速完成时被后置写入覆盖为 queued
    msg_id = request.get("assistant_message_id")
    if msg_id:
        try:
            if reset_message:
                conv_store.update_message(msg_id, status="queued", job_id=job.id, error=None)
            else:
                conv_store.update_message(msg_id, job_id=job.id)
        except Exception:
            pass

    def _run() -> None:
        is_chat_intent = request.get("intent_mode") == "chat" and not request.get("schedule_run_id")
        job.status = "running"
        job.updated_at = time.time()
        job.progress = {
            "status": "running",
            "message": "正在回复" if is_chat_intent else "开始分析",
            "steps": 0,
            "tool_names": [],
        }

        def progress_cb(payload: dict[str, Any]) -> None:
            job.progress = payload
            job.updated_at = time.time()

        def event_cb(event_type: str, data: dict[str, Any]) -> None:
            job.updated_at = time.time()
            _push_event(job, event_type, data)

        def hitl_cb(interaction: dict[str, Any]) -> dict[str, Any]:
            """挂起任务等待人工确认/选择，支持取消与超时兜底。"""
            req_obj = {
                "id": interaction.get("id") or uuid.uuid4().hex[:12],
                "kind": interaction.get("kind") or "clarification",
                "title": interaction.get("title") or "需要你的确认",
                "question": interaction.get("question") or "",
                "context": interaction.get("context") or "",
                "options": list(interaction.get("options") or []),
                "payload": interaction.get("payload") or {},
                "allow_free_text": bool(interaction.get("allow_free_text", True)),
                "created_at": time.time(),
            }
            with _LOCK:
                job.hitl_response = None
                job.hitl_event.clear()
                job.pending_interaction = req_obj
                job.status = "waiting_input"
                job.updated_at = time.time()
                job.progress = {**job.progress, "status": "waiting_input", "message": req_obj["title"]}
            msg_id = request.get("assistant_message_id")
            if msg_id:
                try:
                    conv_store.update_message(msg_id, status="waiting_input", job_id=job.id)
                except Exception:
                    pass
            _push_event(job, "hitl_request", req_obj)

            deadline = time.monotonic() + HITL_WAIT_TIMEOUT_SEC
            while time.monotonic() < deadline:
                if job.cancel_event.is_set():
                    with _LOCK:
                        job.pending_interaction = None
                    _push_event(job, "hitl_resolved", {"id": req_obj["id"], "decision": "cancelled"})
                    return {"decision": "cancelled", "cancelled": True}
                if job.hitl_event.wait(timeout=0.5):
                    if job.cancel_event.is_set():
                        with _LOCK:
                            job.pending_interaction = None
                        _push_event(job, "hitl_resolved", {"id": req_obj["id"], "decision": "cancelled"})
                        return {"decision": "cancelled", "cancelled": True}
                    with _LOCK:
                        ans = dict(job.hitl_response or {})
                        job.hitl_response = None
                        job.pending_interaction = None
                        job.status = "running"
                        job.updated_at = time.time()
                        job.progress = {**job.progress, "status": "running", "message": "已收到你的反馈，继续处理…"}
                    if msg_id:
                        try:
                            conv_store.update_message(msg_id, status="running", job_id=job.id)
                        except Exception:
                            pass
                    _push_event(
                        job,
                        "hitl_resolved",
                        {
                            "id": req_obj["id"],
                            "decision": ans.get("decision") or "reply",
                            "selected_option": ans.get("selected_option"),
                            "text": ans.get("text") or "",
                        },
                    )
                    return ans

            with _LOCK:
                job.pending_interaction = None
                job.status = "running"
                job.updated_at = time.time()
            _push_event(job, "hitl_resolved", {"id": req_obj["id"], "decision": "timeout"})
            return {"decision": "timeout", "timed_out": True}

        _push_event(job, "status", {"stage": "thinking", "message": "正在回复" if is_chat_intent else "正在开始分析"})

        try:
            fn = runner or run_analysis
            run_kwargs: dict[str, Any] = {
                "scenario": request["scenario"],
                "task": request.get("task") or "",
                "start_time": request.get("start_time"),
                "end_time": request.get("end_time"),
                "filters": request.get("filters") or {},
                "case_id": request.get("case_id"),
                "provider": request.get("provider")
                or provider_for(case_id=request.get("case_id"), force_mock=request.get("force_mock", False)),
                "progress_cb": progress_cb,
                "cancel_event": job.cancel_event,
                "thread_id": request.get("thread_id"),
            }
            if fn is run_analysis:
                run_kwargs["raw_task"] = request.get("raw_task")
                run_kwargs["conversation_id"] = request.get("conversation_id")
                run_kwargs["skill_name"] = request.get("skill_name")
                run_kwargs["event_cb"] = event_cb
                run_kwargs["force_analysis"] = bool(request.get("force_analysis") or request.get("schedule_run_id"))
                if not run_kwargs["force_analysis"] and not request.get("case_id"):
                    run_kwargs["hitl_cb"] = hitl_cb
            result = fn(**run_kwargs)
            is_cancelled = bool(result.get("cancelled") or job.cancel_event.is_set())
            if result.get("response_type") == "chat":
                if is_cancelled:
                    result["cancelled"] = True
                    job.result = result
                    job.analysis_id = None
                    job.status = "cancelled"
                    job.progress = {**job.progress, "status": "cancelled", "message": "分析已取消"}
                else:
                    job.result = result
                    job.analysis_id = None
                    job.status = "completed"
                    job.progress = {**job.progress, "status": "completed", "message": "回复完成"}
            else:
                source, label = "mock", "模拟 MOM"
                for call in result.get("tool_calls") or []:
                    if call.get("source"):
                        source = call["source"]
                        label = call.get("source_label") or label
                        break
                if is_cancelled:
                    result["cancelled"] = True
                    saved = save_analysis(result, source=source, source_label=label)
                    job.result = saved
                    job.analysis_id = saved.get("analysis_id")
                    job.status = "cancelled"
                    job.progress = {**job.progress, "status": "cancelled", "message": "分析已取消"}
                else:
                    saved = save_analysis(result, source=source, source_label=label)
                    job.result = saved
                    job.analysis_id = saved.get("analysis_id")
                    job.status = "completed"
                    job.progress = {**job.progress, "status": "completed", "message": "分析完成"}
        except Exception as exc:  # noqa: BLE001
            logger.exception("分析任务 %s 执行失败", job.id)
            job.status = "failed"
            job.error = exc.__class__.__name__
            job.progress = {"status": "failed", "message": f"分析失败：{exc.__class__.__name__}"}
        finally:
            job.pending_interaction = None
            job.updated_at = time.time()
            try:
                _after_job(job)
            except Exception:
                logger.exception("任务 %s 后处理落库异常", job.id)
            with job.cond:
                seq = len(job.events) + 1
                job.events.append({"seq": seq, "type": "done", "data": {"status": job.status, "job": _public(job)}})
                job.finished = True
                job.cond.notify_all()
            if on_complete is not None:
                try:
                    on_complete(job)
                except Exception:
                    logger.exception("任务 %s on_complete 回调异常", job.id)

    threading.Thread(target=_run, name=f"analyze-{job.id[:8]}", daemon=True).start()
    return _public(job)


def retry_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return None
        request = dict(job.request)
    return start_job(request, reset_message=True)


def _auto_title(task: str) -> str:
    text_ = (task or "").strip().replace("\n", " ")
    return text_[:28] + ("…" if len(text_) > 28 else "") or "新的分析"


def _record_job_trace(job: AnalysisJob) -> None:
    try:
        request = job.request or {}
        result = job.result or {}
        tm = result.get("trace_metrics") if isinstance(result.get("trace_metrics"), dict) else {}
        duration_ms = int(tm.get("duration_ms") or max(0, int((job.updated_at - job.created_at) * 1000)))
        conv_store.record_agent_trace(
            {
                "conversation_id": request.get("conversation_id"),
                "job_id": job.id,
                "scenario": request.get("scenario") or result.get("scenario"),
                "intent_mode": request.get("intent_mode") or "analysis",
                "agent_mode": result.get("agent_mode") or ("failed" if job.status == "failed" else "unknown"),
                "response_type": result.get("response_type") or ("error" if job.status == "failed" else "report"),
                "duration_ms": duration_ms,
                "steps": int(result.get("steps") or len(result.get("tool_calls") or [])),
                "tool_names": list(result.get("tool_names") or []),
                "prompt_tokens_est": int(tm.get("prompt_tokens_est") or 0),
                "output_tokens_est": int(tm.get("output_tokens_est") or 0),
                "context_compacted": bool(tm.get("context_compacted")),
                "recalled_memory_count": len(result.get("recalled_memories") or []),
                "used_skills": list(result.get("used_skills") or []),
                "degraded": bool(result.get("degraded")),
                "error": job.error or (result.get("degrade_reason") if result.get("degraded") else None),
            }
        )
    except Exception:
        logger.debug("记录 agent_traces 失败", exc_info=True)


def _after_job(job: AnalysisJob) -> None:
    _record_job_trace(job)
    request = job.request or {}
    conversation_id = request.get("conversation_id")
    if not conversation_id:
        return
    # 若会话已被用户删除，不再落消息或写入孤儿风险事件
    if not conv_store.get_conversation(conversation_id):
        return
    result = job.result
    is_chat = (result or {}).get("response_type") == "chat"
    conv_store.touch_conversation(conversation_id, scenario=request.get("scenario"))
    message_id = request.get("assistant_message_id")
    assistant_text = (
        (result or {}).get("reply")
        if is_chat
        else ((result or {}).get("report") or {}).get("summary", {}).get("headline")
        or ((result or {}).get("diagnosis") if result else None)
    ) or job.error or ""
    payload = {
        "status": job.status,
        "error": job.error or None,
        "job_id": job.id,
        "analysis_id": job.analysis_id,
        "result": result,
        "text": assistant_text,
    }
    if message_id:
        conv_store.update_message(message_id, **payload)
    elif job.status in {"completed", "failed", "cancelled"}:
        conv_store.add_message(conversation_id, role="assistant", **payload)
    # 定时巡检由 scheduler 按任务策略入库，避免同一执行重复写入风险事件；普通对话不入风险库。
    if job.status == "completed" and result and not is_chat and not request.get("schedule_run_id"):
        conv_store.ingest_analysis_risks(result, conversation_id=conversation_id)
    if job.status == "completed" and result and not request.get("schedule_run_id"):
        from app.core.agent.intent import maybe_update_conversation_title

        header_name = (((result or {}).get("report") or {}).get("header") or {}).get("name")
        maybe_update_conversation_title(
            conversation_id,
            user_text=str(request.get("raw_task") or request.get("task") or ""),
            assistant_text=str((result.get("diagnosis") if not is_chat else result.get("reply")) or assistant_text),
            scenario=str(request.get("scenario") or "led"),
            response_type="chat" if is_chat else "report",
            preferred_title=str(header_name or "") if not is_chat else None,
            background=True,
        )
        from app.core.agent.memory import maybe_extract_memories_after_turn

        maybe_extract_memories_after_turn(
            user_text=str(request.get("raw_task") or request.get("task") or ""),
            assistant_text=str((result.get("diagnosis") if not is_chat else result.get("reply")) or assistant_text),
            scenario=str(request.get("scenario") or "led"),
            conversation_id=conversation_id,
            tool_names=list(result.get("tool_names") or []),
            background=True,
        )
