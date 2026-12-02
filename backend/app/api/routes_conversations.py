from __future__ import annotations

from pydantic import BaseModel, Field

from fastapi import APIRouter

from app.api.envelope import fail, ok
from app.constants import COPILOT_DISCLAIMER, normalize_scenario
from app.core.agent.checkpoint import delete_thread
from app.db import copilot as store

router = APIRouter(tags=["conversations"])


class ConversationCreate(BaseModel):
    title: str = "新的分析"
    scenario: str = "led"
    client_request_id: str | None = None


class ConversationUpdate(BaseModel):
    title: str = Field(..., min_length=1)


@router.get("/conversations")
def conversations():
    return ok({"records": store.list_conversations()}, disclaimer=COPILOT_DISCLAIMER)


@router.post("/conversations")
def create_conversation(req: ConversationCreate):
    item = store.create_conversation(
        title=req.title,
        scenario=normalize_scenario(req.scenario),
        client_request_id=req.client_request_id,
    )
    return ok(item, message="已新建会话", disclaimer=COPILOT_DISCLAIMER)


@router.get("/conversations/{conversation_id}")
def conversation_detail(conversation_id: str):
    item = store.get_conversation(conversation_id)
    if not item:
        return fail("会话不存在", status_code=404)
    from datetime import datetime, timezone
    from app.core.agent.jobs import get_job

    now = datetime.now(timezone.utc)
    changed = False
    for msg in item.get("messages") or []:
        if msg.get("role") != "assistant":
            continue
        if msg.get("status") not in {"queued", "running", "cancelling", "waiting_input"}:
            continue
        job = get_job(msg["job_id"]) if msg.get("job_id") else None
        if job is not None:
            # 同步内存中活跃的 HITL 待确认交互，避免刷新丢失待确认卡片
            if job.get("status") == "waiting_input" and job.get("pending_interaction"):
                msg["status"] = "waiting_input"
                msg["pending_interaction"] = job.get("pending_interaction")
            continue
        # 内存中已无该任务（例如服务重启或异常中断），避免前端永远卡在“正在分析”
        created_raw = msg.get("created_at") or ""
        stale = False
        try:
            dt = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
            stale = (now - dt).total_seconds() > 15
        except Exception:
            stale = True
        if stale:
            store.update_message(msg["id"], status="failed", error="分析任务已中断，请重试")
            changed = True
    if changed:
        item = store.get_conversation(conversation_id) or item
    return ok(item, disclaimer=COPILOT_DISCLAIMER)


@router.patch("/conversations/{conversation_id}")
def conversation_rename(conversation_id: str, req: ConversationUpdate):
    item = store.rename_conversation(conversation_id, req.title)
    if not item:
        return fail("会话不存在", status_code=404)
    return ok(item, message="已重命名", disclaimer=COPILOT_DISCLAIMER)


@router.get("/conversations/{conversation_id}/context")
def conversation_context(conversation_id: str):
    from app.core.agent.memory import get_conversation_context_stats

    stats = get_conversation_context_stats(conversation_id)
    if not stats:
        return fail("会话不存在", status_code=404)
    return ok(stats, disclaimer=COPILOT_DISCLAIMER)


@router.post("/conversations/{conversation_id}/compact")
def conversation_compact(conversation_id: str):
    from app.core.agent.memory import force_compact_conversation

    res = force_compact_conversation(conversation_id)
    if not res:
        return fail("会话不存在", status_code=404)
    return ok(res, message=res.get("message") or "已完成上下文压缩", disclaimer=COPILOT_DISCLAIMER)


@router.delete("/conversations/{conversation_id}")
def conversation_delete(conversation_id: str):
    item = store.get_conversation(conversation_id)
    if not item:
        return fail("会话不存在", status_code=404)
    from app.core.agent.jobs import cancel_conversation_jobs

    cancel_conversation_jobs(conversation_id)
    store.delete_conversation(conversation_id)
    delete_thread(item.get("thread_id") or "")
    return ok({"id": conversation_id, "deleted": True}, message="已删除会话", disclaimer=COPILOT_DISCLAIMER)
