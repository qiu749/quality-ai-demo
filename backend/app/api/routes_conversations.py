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
    return ok(item, disclaimer=COPILOT_DISCLAIMER)


@router.patch("/conversations/{conversation_id}")
def conversation_rename(conversation_id: str, req: ConversationUpdate):
    item = store.rename_conversation(conversation_id, req.title)
    if not item:
        return fail("会话不存在", status_code=404)
    return ok(item, message="已重命名", disclaimer=COPILOT_DISCLAIMER)


@router.delete("/conversations/{conversation_id}")
def conversation_delete(conversation_id: str):
    item = store.get_conversation(conversation_id)
    if not item:
        return fail("会话不存在", status_code=404)
    store.delete_conversation(conversation_id)
    delete_thread(item.get("thread_id") or "")
    return ok({"id": conversation_id, "deleted": True}, message="已删除会话", disclaimer=COPILOT_DISCLAIMER)
