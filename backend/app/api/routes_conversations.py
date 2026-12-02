from __future__ import annotations

from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends, HTTPException

from app.api.envelope import fail, ok
from app.constants import COPILOT_DISCLAIMER, normalize_scenario
from app.core.agent.checkpoint import delete_thread
from app.core.auth import AuthUser, ensure_scenario_access, get_current_user
from app.db import copilot as store

router = APIRouter(tags=["conversations"])


class ConversationCreate(BaseModel):
    title: str = "新的分析"
    scenario: str = "led"
    client_request_id: str | None = None


class ConversationUpdate(BaseModel):
    title: str = Field(..., min_length=1)


def _assert_conv_owner(item: dict | None, user: AuthUser) -> dict:
    if not item:
        raise HTTPException(status_code=404, detail="会话不存在")
    if user.auth_enabled and not user.is_admin:
        owner = item.get("owner_user_id")
        if owner != user.id:
            raise HTTPException(status_code=403, detail="无权访问他人会话")
    return item


@router.get("/conversations")
def conversations(user: AuthUser = Depends(get_current_user)):
    owner_filter = user.id if user.auth_enabled else None
    return ok({"records": store.list_conversations(owner_user_id=owner_filter)}, disclaimer=COPILOT_DISCLAIMER)


@router.post("/conversations")
def create_conversation(req: ConversationCreate, user: AuthUser = Depends(get_current_user)):
    sc = normalize_scenario(req.scenario)
    ensure_scenario_access(user, sc)
    item = store.create_conversation(
        title=req.title,
        scenario=sc,
        client_request_id=req.client_request_id,
        owner_user_id=user.id if user.auth_enabled else None,
    )
    return ok(item, message="已新建会话", disclaimer=COPILOT_DISCLAIMER)


@router.get("/conversations/{conversation_id}")
def conversation_detail(conversation_id: str, user: AuthUser = Depends(get_current_user)):
    item = _assert_conv_owner(store.get_conversation(conversation_id), user)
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
            if job.get("status") == "waiting_input" and job.get("pending_interaction"):
                msg["status"] = "waiting_input"
                msg["pending_interaction"] = job.get("pending_interaction")
            continue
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
def conversation_rename(conversation_id: str, req: ConversationUpdate, user: AuthUser = Depends(get_current_user)):
    _assert_conv_owner(store.get_conversation(conversation_id), user)
    item = store.rename_conversation(conversation_id, req.title)
    if not item:
        return fail("会话不存在", status_code=404)
    return ok(item, message="已重命名", disclaimer=COPILOT_DISCLAIMER)


@router.get("/conversations/{conversation_id}/context")
def conversation_context(conversation_id: str, user: AuthUser = Depends(get_current_user)):
    _assert_conv_owner(store.get_conversation(conversation_id), user)
    from app.core.agent.memory import get_conversation_context_stats

    stats = get_conversation_context_stats(conversation_id)
    if not stats:
        return fail("会话不存在", status_code=404)
    return ok(stats, disclaimer=COPILOT_DISCLAIMER)


@router.post("/conversations/{conversation_id}/compact")
def conversation_compact(conversation_id: str, user: AuthUser = Depends(get_current_user)):
    _assert_conv_owner(store.get_conversation(conversation_id), user)
    from app.core.agent.memory import force_compact_conversation

    res = force_compact_conversation(conversation_id)
    if not res:
        return fail("会话不存在", status_code=404)
    return ok(res, message=res.get("message") or "已完成上下文压缩", disclaimer=COPILOT_DISCLAIMER)


@router.delete("/conversations/{conversation_id}")
def conversation_delete(conversation_id: str, user: AuthUser = Depends(get_current_user)):
    item = _assert_conv_owner(store.get_conversation(conversation_id), user)
    from app.core.agent.jobs import cancel_conversation_jobs

    cancel_conversation_jobs(conversation_id)
    store.delete_conversation(conversation_id)
    delete_thread(item.get("thread_id") or "")
    return ok({"id": conversation_id, "deleted": True}, message="已删除会话", disclaimer=COPILOT_DISCLAIMER)
