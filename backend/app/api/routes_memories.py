"""跨会话长期记忆管理接口（只写本地独立库，绝不写 MOM）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.envelope import fail, ok
from app.constants import COPILOT_DISCLAIMER
from app.core.agent.memory import _safe_embed, _vec_to_blob, extract_keywords, save_long_term_memory
from app.db import copilot as store

router = APIRouter(tags=["memories"])


class MemoryCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=600)
    category: str = "preference"  # preference | line_context | verified_note
    scenario: str = "general"  # led | smt | general
    ttl_days: int | None = None


class MemoryUpdateRequest(BaseModel):
    content: str | None = None
    category: str | None = None
    scenario: str | None = None
    enabled: bool | None = None
    ttl_days: int | None = None
    clear_expiry: bool = False


@router.get("/memories")
def list_memories_api(
    category: str | None = None,
    scenario: str | None = None,
    include_disabled: bool = True,
    include_expired: bool = True,
    q: str | None = None,
    limit: int = 200,
):
    records = store.list_memories(
        category=category or None,
        scenario=scenario or None,
        include_disabled=include_disabled,
        include_expired=include_expired,
        q=q or None,
        limit=limit,
    )
    return ok(
        {
            "records": records,
            "total": len(records),
            "overview": store.memory_overview(),
        },
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.post("/memories")
def create_memory_api(req: MemoryCreateRequest):
    try:
        res = save_long_term_memory(
            content=req.content,
            category=req.category,
            scenario=req.scenario,
            source="user",
            ttl_days=req.ttl_days,
        )
    except ValueError as exc:
        return fail(str(exc), status_code=400)
    return ok(
        res["memory"],
        message="已更新相似记忆" if res["action"] == "updated" else "已保存长期记忆",
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.patch("/memories/{memory_id}")
def update_memory_api(memory_id: str, req: MemoryUpdateRequest):
    payload: dict = {}
    if req.content is not None:
        clean = req.content.strip()
        if not clean:
            return fail("记忆内容不能为空", status_code=400)
        payload["content"] = clean
        payload["keywords"] = extract_keywords(clean)
        payload["embedding"] = _vec_to_blob(_safe_embed(clean, is_query=False))
    if req.category is not None:
        payload["category"] = req.category
    if req.scenario is not None:
        payload["scenario"] = req.scenario
    if req.enabled is not None:
        payload["enabled"] = req.enabled
    if req.clear_expiry:
        payload["expires_at"] = None
    elif req.ttl_days is not None:
        days = max(1, min(int(req.ttl_days), 365))
        payload["expires_at"] = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")

    updated = store.update_memory(memory_id, payload)
    if not updated:
        return fail("记忆条目不存在", status_code=404)
    return ok(updated, message="已更新长期记忆", disclaimer=COPILOT_DISCLAIMER)


@router.delete("/memories/{memory_id}")
def delete_memory_api(memory_id: str):
    if not store.delete_memory(memory_id):
        return fail("记忆条目不存在", status_code=404)
    return ok({"deleted": memory_id}, message="已删除长期记忆", disclaimer=COPILOT_DISCLAIMER)
