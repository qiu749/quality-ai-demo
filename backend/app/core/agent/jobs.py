"""内存中的异步分析任务。不写 MOM，取消只在工具步骤之间生效。"""

from __future__ import annotations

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


_JOBS: dict[str, AnalysisJob] = {}
_LOCK = threading.Lock()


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
        job.status = "cancelling"
        job.updated_at = time.time()
        job.progress = {**job.progress, "message": "正在取消分析"}
        return _public(job)


def start_job(
    request: dict[str, Any],
    runner: Callable[..., dict[str, Any]] | None = None,
    on_complete: Callable[["AnalysisJob"], None] | None = None,
) -> dict[str, Any]:
    job = AnalysisJob(id=uuid.uuid4().hex, request=dict(request), status="queued")
    with _LOCK:
        _JOBS[job.id] = job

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
                run_kwargs["event_cb"] = event_cb
                run_kwargs["force_analysis"] = bool(request.get("force_analysis") or request.get("schedule_run_id"))
            result = fn(**run_kwargs)
            if result.get("response_type") == "chat":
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
                if result.get("cancelled") or job.cancel_event.is_set():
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
            job.status = "failed"
            job.error = exc.__class__.__name__
            job.progress = {"status": "failed", "message": f"分析失败：{exc.__class__.__name__}"}
        finally:
            job.updated_at = time.time()
            _after_job(job)
            with job.cond:
                seq = len(job.events) + 1
                job.events.append({"seq": seq, "type": "done", "data": {"status": job.status, "job": _public(job)}})
                job.finished = True
                job.cond.notify_all()
            if on_complete is not None:
                try:
                    on_complete(job)
                except Exception:
                    pass

    threading.Thread(target=_run, name=f"analyze-{job.id[:8]}", daemon=True).start()
    return _public(job)


def retry_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return None
        request = dict(job.request)
    return start_job(request)


def _auto_title(task: str) -> str:
    text_ = (task or "").strip().replace("\n", " ")
    return text_[:28] + ("…" if len(text_) > 28 else "") or "新的分析"


def _after_job(job: AnalysisJob) -> None:
    request = job.request or {}
    conversation_id = request.get("conversation_id")
    if not conversation_id:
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
