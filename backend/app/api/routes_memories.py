"""跨会话长期记忆管理接口（个人私有 vs 团队共享隔离，只写本地/独立库，绝不写 MOM）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api.envelope import fail, ok
from app.constants import COPILOT_DISCLAIMER
from app.core.agent.memory import _safe_embed, _vec_to_blob, extract_keywords, save_long_term_memory
from app.core.auth import (
    PERM_MEMORY_PERSONAL,
    PERM_MEMORY_TEAM_MANAGE_ALL,
    PERM_MEMORY_TEAM_WRITE,
    AuthUser,
    ensure_scenario_access,
    record_audit,
    require_perm,
)
from app.db import copilot as store

router = APIRouter(tags=["memories"])


class MemoryCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=600)
    category: str = "preference"  # preference | line_context | verified_note
    scenario: str = "general"  # led | smt | general
    scope: str | None = None  # personal | team
    ttl_days: int | None = None


class MemoryUpdateRequest(BaseModel):
    content: str | None = None
    category: str | None = None
    scenario: str | None = None
    scope: str | None = None
    enabled: bool | None = None
    ttl_days: int | None = None
    clear_expiry: bool = False


def _can_edit_memory(mem: dict, user: AuthUser) -> tuple[bool, str]:
    if not user.auth_enabled:
        return True, ""
    if mem.get("scope") == "personal":
        if mem.get("owner_user_id") == user.id or user.is_admin:
            return True, ""
        return False, "无权修改他人的个人私有记忆"
    # team shared memory
    if not user.has_perm(PERM_MEMORY_TEAM_WRITE):
        return False, "当前角色无权修改团队共享记忆"
    if user.has_perm(PERM_MEMORY_TEAM_MANAGE_ALL):
        return True, ""
    if mem.get("created_by") in {None, "", user.username}:
        return True, ""
    return False, "仅创建人或质量主管及以上可编辑该团队共享记忆"


@router.get("/memories")
def list_memories_api(
    category: str | None = None,
    scenario: str | None = None,
    scope: str | None = None,
    include_disabled: bool = True,
    include_expired: bool = True,
    q: str | None = None,
    limit: int = 200,
    user: AuthUser = Depends(require_perm(PERM_MEMORY_PERSONAL)),
):
    if scenario:
        ensure_scenario_access(user, scenario)
    records = store.list_memories(
        category=category or None,
        scenario=scenario or None,
        scope=scope if scope in {"personal", "team"} else None,
        visible_to_user_id=user.id if user.auth_enabled else None,
        include_disabled=include_disabled,
        include_expired=include_expired,
        q=q or None,
        limit=limit,
    )
    if user.auth_enabled and not user.is_admin:
        records = [r for r in records if user.can_access_scenario(r.get("scenario"))]
    return ok(
        {
            "records": records,
            "total": len(records),
            "overview": store.memory_overview(),
        },
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.post("/memories")
def create_memory_api(
    req: MemoryCreateRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_MEMORY_PERSONAL)),
):
    ensure_scenario_access(user, req.scenario)
    requested_scope = (req.scope or "").strip().lower()
    if requested_scope not in {"personal", "team"}:
        if user.auth_enabled:
            requested_scope = (
                "personal"
                if (req.category == "preference" or not user.has_perm(PERM_MEMORY_TEAM_WRITE))
                else "team"
            )
        else:
            requested_scope = "team"
    if requested_scope == "team" and user.auth_enabled and not user.has_perm(PERM_MEMORY_TEAM_WRITE):
        return fail("当前角色无权创建团队共享记忆，请选择保存为「个人私有」", status_code=403)
    try:
        res = save_long_term_memory(
            content=req.content,
            category=req.category,
            scenario=req.scenario,
            source="user",
            ttl_days=req.ttl_days,
            scope=requested_scope,
            owner_user_id=user.id if (requested_scope == "personal" and user.auth_enabled) else None,
            created_by=user.username if user.auth_enabled else None,
        )
    except ValueError as exc:
        return fail(str(exc), status_code=400)
    if user.auth_enabled and requested_scope == "team":
        record_audit(
            user,
            action="memory.team_create",
            resource_type="memory",
            resource_id=(res.get("memory") or {}).get("id"),
            detail={"scenario": req.scenario, "category": req.category},
            request=request,
        )
    return ok(
        res["memory"],
        message="已更新相似记忆" if res["action"] == "updated" else "已保存长期记忆",
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.patch("/memories/{memory_id}")
def update_memory_api(
    memory_id: str,
    req: MemoryUpdateRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_MEMORY_PERSONAL)),
):
    existing = store.get_memory(memory_id)
    if not existing:
        return fail("记忆条目不存在", status_code=404)
    allowed, reason = _can_edit_memory(existing, user)
    if not allowed:
        return fail(reason, status_code=403)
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
        ensure_scenario_access(user, req.scenario)
        payload["scenario"] = req.scenario
    if req.scope in {"personal", "team"}:
        if req.scope == "team" and user.auth_enabled and not user.has_perm(PERM_MEMORY_TEAM_WRITE):
            return fail("当前角色无权将记忆提升为团队共享", status_code=403)
        payload["scope"] = req.scope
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
    if user.auth_enabled and updated.get("scope") == "team":
        record_audit(user, action="memory.team_update", resource_type="memory", resource_id=memory_id, request=request)
    return ok(updated, message="已更新长期记忆", disclaimer=COPILOT_DISCLAIMER)


@router.delete("/memories/{memory_id}")
def delete_memory_api(
    memory_id: str,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_MEMORY_PERSONAL)),
):
    existing = store.get_memory(memory_id)
    if not existing:
        return fail("记忆条目不存在", status_code=404)
    allowed, reason = _can_edit_memory(existing, user)
    if not allowed:
        return fail(reason, status_code=403)
    if not store.delete_memory(memory_id):
        return fail("记忆条目不存在", status_code=404)
    if user.auth_enabled and existing.get("scope") == "team":
        record_audit(user, action="memory.team_delete", resource_type="memory", resource_id=memory_id, request=request)
    return ok({"deleted": memory_id}, message="已删除长期记忆", disclaimer=COPILOT_DISCLAIMER)
