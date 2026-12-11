"""异步分析任务引擎（双模式：本机有界线程池 / 生产 Redis 跨进程队列 + SSE/HITL 总线）。不写 MOM。"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

from app.config import get_settings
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
    queue_position: int = 0
    plan: dict[str, Any] | None = None


_JOBS: dict[str, AnalysisJob] = {}
_LOCK = threading.Lock()
_POOL: ThreadPoolExecutor | None = None
_POOL_LOCK = threading.Lock()


def _get_pool() -> ThreadPoolExecutor:
    global _POOL
    if _POOL is None:
        with _POOL_LOCK:
            if _POOL is None:
                cap = max(2, int(get_settings().max_analysis_concurrency or 8))
                _POOL = ThreadPoolExecutor(max_workers=cap, thread_name_prefix="analyze-pool")
    return _POOL


def _use_redis_broker() -> bool:
    return get_settings().effective_broker == "redis"


def _serializable_request(request: dict[str, Any]) -> dict[str, Any]:
    """剥离不可序列化对象（如 provider 实例），供 Redis 队列跨进程投递。"""
    return {k: v for k, v in (request or {}).items() if k != "provider"}


def _prune_jobs_locked() -> None:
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


def _public(job: AnalysisJob) -> dict[str, Any]:
    req = job.request or {}
    return {
        "job_id": job.id,
        "status": job.status,
        "analysis_id": job.analysis_id,
        "error": job.error,
        "progress": job.progress,
        "task": req.get("task"),
        "scenario": req.get("scenario"),
        "intent_mode": req.get("intent_mode") or "analysis",
        "plan_mode": bool(req.get("plan_mode")),
        "plan": job.plan,
        "owner_user_id": req.get("owner_user_id"),
        "queue_position": job.queue_position,
        "pending_interaction": job.pending_interaction,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "finished": job.finished,
        "result": job.result,
        "disclaimer": COPILOT_DISCLAIMER,
    }


def wait_job_events(job_id: str, after_seq: int = 0, timeout: float = 15.0) -> tuple[list[dict[str, Any]], bool]:
    """阻塞等待新的 SSE 事件（内存模式走 Condition，Redis 模式走跨进程 List + PubSub）。"""
    job = get_job_obj(job_id)
    if job is not None:
        with job.cond:
            if len(job.events) <= after_seq and not job.finished:
                job.cond.wait(timeout=timeout)
            new_events = list(job.events[after_seq:])
            done = job.finished and (after_seq + len(new_events) >= len(job.events))
            return new_events, done
    if _use_redis_broker():
        from app.core.redis_bus import read_job_events_blocking

        return read_job_events_blocking(job_id, after_seq=after_seq, timeout_sec=timeout)
    return [], True


def get_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
            return _public(job)
    if _use_redis_broker():
        from app.core.redis_bus import load_job_state

        return load_job_state(job_id)
    return None


def cancel_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
            if job.status in {"completed", "failed", "cancelled"}:
                return _public(job)
            job.cancel_event.set()
            job.hitl_event.set()
            job.pending_interaction = None
            job.status = "cancelling"
            job.updated_at = time.time()
            job.progress = {**job.progress, "message": "正在取消分析"}
            snap = _public(job)
            _push_event(job, "status", {"stage": "cancelling", "message": "正在取消分析…"})
            return snap
    if _use_redis_broker():
        from app.core.redis_bus import append_job_event, load_job_state, mark_job_cancelled, save_job_state

        state = load_job_state(job_id)
        if not state:
            return None
        if state.get("status") in {"completed", "failed", "cancelled"}:
            return state
        mark_job_cancelled(job_id)
        state["status"] = "cancelling"
        state["pending_interaction"] = None
        state["updated_at"] = time.time()
        state["progress"] = {**(state.get("progress") or {}), "message": "正在取消分析"}
        save_job_state(job_id, state)
        append_job_event(job_id, "status", {"stage": "cancelling", "message": "正在取消分析…"})
        return state
    return None


def cancel_conversation_jobs(conversation_id: str) -> int:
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
    """向处于 waiting_input 状态的任务提交人工确认/补充输入（支持本机内存或 Redis 跨进程唤醒）。"""
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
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
    if _use_redis_broker():
        from app.core.redis_bus import load_job_state, push_hitl_response

        state = load_job_state(job_id)
        if not state:
            return None, "分析任务不存在"
        pending = state.get("pending_interaction")
        if state.get("status") != "waiting_input" or not pending:
            return state, "当前任务不在等待人工确认状态"
        expected_id = pending.get("id")
        given_id = response.get("interaction_id")
        if given_id and expected_id and str(given_id) != str(expected_id):
            return state, "交互标识不匹配，可能已过期"
        push_hitl_response(job_id, dict(response))
        return state, None
    return None, "分析任务不存在"


def _active_queue_depth_locked() -> int:
    return sum(1 for j in _JOBS.values() if not j.finished and j.status in {"queued", "running", "waiting_input"})


def _sync_message_job_id(request: dict[str, Any], job_id: str, *, reset_message: bool = False) -> None:
    msg_id = request.get("assistant_message_id")
    if not msg_id:
        return
    try:
        if reset_message:
            conv_store.update_message(msg_id, status="queued", job_id=job_id, error=None)
        else:
            conv_store.update_message(msg_id, job_id=job_id)
    except Exception:
        pass


def start_job(
    request: dict[str, Any],
    runner: Callable[..., dict[str, Any]] | None = None,
    on_complete: Callable[["AnalysisJob"], None] | None = None,
    *,
    reset_message: bool = False,
) -> dict[str, Any]:
    """启动分析任务：
    - 当配置了 Redis Broker 且未传入自定义进程内 `runner`/`on_complete` 回调时，投递至 Redis 队列由独立 Analysis Worker 消费；
    - 否则在本机有界线程池中执行（自动受 `MAX_ANALYSIS_CONCURRENCY` 并发护栏保护，并向前端展示排队位次）。
    """
    if _use_redis_broker() and runner is None and on_complete is None:
        from app.core.redis_bus import QUEUE_ANALYSIS, QUEUE_PATROL, enqueue_job, save_job_state

        job_id = uuid.uuid4().hex
        now = time.time()
        clean_req = _serializable_request(request)
        _sync_message_job_id(clean_req, job_id, reset_message=reset_message)
        qname = QUEUE_PATROL if clean_req.get("schedule_run_id") else QUEUE_ANALYSIS
        qpos = enqueue_job(job_id, clean_req, queue=qname)
        state = {
            "job_id": job_id,
            "status": "queued",
            "analysis_id": None,
            "error": "",
            "progress": {
                "status": "queued",
                "message": f"正在排队等待分析（队列第 {qpos} 位）…" if qpos > 1 else "任务已入队，即将开始分析…",
                "steps": 0,
                "tool_names": [],
            },
            "task": clean_req.get("task"),
            "scenario": clean_req.get("scenario"),
            "intent_mode": clean_req.get("intent_mode") or "analysis",
            "owner_user_id": clean_req.get("owner_user_id"),
            "queue_position": qpos,
            "pending_interaction": None,
            "created_at": now,
            "updated_at": now,
            "finished": False,
            "result": None,
            "request_snapshot": clean_req,
            "disclaimer": COPILOT_DISCLAIMER,
        }
        save_job_state(job_id, state)
        return state

    job = AnalysisJob(id=uuid.uuid4().hex, request=dict(request), status="queued")
    with _LOCK:
        _prune_jobs_locked()
        active = _active_queue_depth_locked()
        cap = max(2, int(get_settings().max_analysis_concurrency or 8))
        job.queue_position = max(0, active - cap + 1)
        if job.queue_position > 0:
            job.progress = {
                "status": "queued",
                "message": f"当前并发繁忙，前方排队 {job.queue_position} 位…",
                "steps": 0,
                "tool_names": [],
            }
        _JOBS[job.id] = job

    _sync_message_job_id(request, job.id, reset_message=reset_message)

    def _run() -> None:
        _execute_job_core(job, runner=runner, on_complete=on_complete, redis_publish=False)

    _get_pool().submit(_run)
    return _public(job)


def execute_redis_job(job_id: str, request: dict[str, Any]) -> None:
    """供独立 Analysis Worker 消费 Redis 队列任务，全程通过 Redis 同步状态、SSE 事件与 HITL 交互。"""
    job = AnalysisJob(id=job_id, request=dict(request), status="queued")
    _execute_job_core(job, runner=None, on_complete=None, redis_publish=True)


def _execute_job_core(
    job: AnalysisJob,
    *,
    runner: Callable[..., dict[str, Any]] | None,
    on_complete: Callable[[AnalysisJob], None] | None,
    redis_publish: bool,
) -> None:
    request = job.request or {}
    is_chat_intent = request.get("intent_mode") == "chat" and not request.get("schedule_run_id")

    def _sync_state() -> None:
        if redis_publish:
            from app.core.redis_bus import save_job_state

            snap = _public(job)
            snap["request_snapshot"] = _serializable_request(request)
            save_job_state(job.id, snap)

    def _emit(event_type: str, data: dict[str, Any]) -> None:
        job.updated_at = time.time()
        if redis_publish:
            from app.core.redis_bus import append_job_event

            append_job_event(job.id, event_type, data)
        else:
            _push_event(job, event_type, data)

    # Redis 模式下启动轻量取消监听线程，响应任意 API 节点发来的取消信号
    stop_cancel_watcher = threading.Event()
    if redis_publish:
        from app.core.redis_bus import is_job_cancelled

        if is_job_cancelled(job.id):
            job.cancel_event.set()

        def _watch_cancel() -> None:
            while not stop_cancel_watcher.is_set():
                if is_job_cancelled(job.id):
                    job.cancel_event.set()
                    break
                stop_cancel_watcher.wait(0.5)

        threading.Thread(target=_watch_cancel, name=f"cancel-watch-{job.id[:6]}", daemon=True).start()

    job.status = "running"
    job.queue_position = 0
    job.updated_at = time.time()
    job.progress = {
        "status": "running",
        "message": "正在回复" if is_chat_intent else "开始分析",
        "steps": 0,
        "tool_names": [],
    }
    _sync_state()

    def progress_cb(payload: dict[str, Any]) -> None:
        job.progress = payload
        job.updated_at = time.time()
        _sync_state()

    def event_cb(event_type: str, data: dict[str, Any]) -> None:
        if event_type == "plan_update" and isinstance(data, dict):
            job.plan = data
            if isinstance(job.progress, dict):
                job.progress = {**job.progress, "plan": data}
            _sync_state()
        _emit(event_type, data)

    def hitl_cb(interaction: dict[str, Any]) -> dict[str, Any]:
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
        _sync_state()
        msg_id = request.get("assistant_message_id")
        if msg_id:
            try:
                conv_store.update_message(msg_id, status="waiting_input", job_id=job.id)
            except Exception:
                pass
        _emit("hitl_request", req_obj)

        deadline = time.monotonic() + HITL_WAIT_TIMEOUT_SEC
        while time.monotonic() < deadline:
            if job.cancel_event.is_set():
                with _LOCK:
                    job.pending_interaction = None
                _sync_state()
                _emit("hitl_resolved", {"id": req_obj["id"], "decision": "cancelled"})
                return {"decision": "cancelled", "cancelled": True}

            ans: dict[str, Any] | None = None
            if redis_publish:
                from app.core.redis_bus import wait_hitl_response

                ans = wait_hitl_response(job.id, timeout_sec=1.0)
            else:
                if job.hitl_event.wait(timeout=0.5):
                    with _LOCK:
                        ans = dict(job.hitl_response or {})
                        job.hitl_response = None

            if ans is not None:
                if job.cancel_event.is_set() or ans.get("cancelled"):
                    with _LOCK:
                        job.pending_interaction = None
                    _sync_state()
                    _emit("hitl_resolved", {"id": req_obj["id"], "decision": "cancelled"})
                    return {"decision": "cancelled", "cancelled": True}
                with _LOCK:
                    job.pending_interaction = None
                    job.status = "running"
                    job.updated_at = time.time()
                    job.progress = {**job.progress, "status": "running", "message": "已收到你的反馈，继续处理…"}
                _sync_state()
                if msg_id:
                    try:
                        conv_store.update_message(msg_id, status="running", job_id=job.id)
                    except Exception:
                        pass
                _emit(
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
        _sync_state()
        _emit("hitl_resolved", {"id": req_obj["id"], "decision": "timeout"})
        return {"decision": "timeout", "timed_out": True}

    _emit("status", {"stage": "thinking", "message": "正在回复" if is_chat_intent else "正在开始分析"})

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
            run_kwargs["plan_mode"] = bool(request.get("plan_mode"))
            run_kwargs["event_cb"] = event_cb
            run_kwargs["force_analysis"] = bool(request.get("force_analysis") or request.get("schedule_run_id"))
            run_kwargs["user_context"] = request.get("user_context")
            run_kwargs["patrol_mode"] = bool(request.get("schedule_run_id"))
            run_kwargs["ml_radar"] = request.get("ml_radar")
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
            owner_uid = request.get("owner_user_id") if not request.get("schedule_run_id") else None
            if is_cancelled:
                result["cancelled"] = True
                saved = save_analysis(result, source=source, source_label=label, owner_user_id=owner_uid)
                job.result = saved
                job.analysis_id = saved.get("analysis_id")
                job.status = "cancelled"
                job.progress = {**job.progress, "status": "cancelled", "message": "分析已取消"}
            else:
                saved = save_analysis(result, source=source, source_label=label, owner_user_id=owner_uid)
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
        stop_cancel_watcher.set()
        job.pending_interaction = None
        job.updated_at = time.time()
        try:
            _after_job(job)
        except Exception:
            logger.exception("任务 %s 后处理落库异常", job.id)
        job.finished = True
        _sync_state()
        if redis_publish:
            from app.core.redis_bus import append_job_event

            append_job_event(job.id, "done", {"status": job.status, "job": _public(job)})
        else:
            with job.cond:
                seq = len(job.events) + 1
                job.events.append({"seq": seq, "type": "done", "data": {"status": job.status, "job": _public(job)}})
                job.cond.notify_all()
        if on_complete is not None:
            try:
                on_complete(job)
            except Exception:
                logger.exception("任务 %s on_complete 回调异常", job.id)


def retry_job(job_id: str) -> dict[str, Any] | None:
    request: dict[str, Any] | None = None
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
            request = dict(job.request)
    if request is not None:
        return start_job(request, reset_message=True)
    if _use_redis_broker():
        from app.core.redis_bus import load_job_state

        state = load_job_state(job_id)
        if state and isinstance(state.get("request_snapshot"), dict):
            return start_job(dict(state["request_snapshot"]), reset_message=True)
    return None


def _auto_title(task: str) -> str:
    text_ = (task or "").strip().replace("\n", " ")
    return text_[:28] + ("…" if len(text_) > 28 else "") or "新的分析"


def _record_job_trace(job: AnalysisJob) -> None:
    try:
        request = job.request or {}
        u_ctx = request.get("user_context") if isinstance(request.get("user_context"), dict) else {}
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
                "user_id": request.get("owner_user_id") or u_ctx.get("id"),
                "username": u_ctx.get("username"),
            }
        )
    except Exception:
        logger.debug("记录 agent_traces 失败", exc_info=True)


def _after_job(job: AnalysisJob) -> None:
    _record_job_trace(job)
    request = job.request or {}
    u_ctx = request.get("user_context") if isinstance(request.get("user_context"), dict) else {}
    conversation_id = request.get("conversation_id")
    if not conversation_id:
        return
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
            owner_user_id=request.get("owner_user_id"),
            created_by=u_ctx.get("username"),
            background=True,
        )
