"""认证、登录/登出、密码修改、用户管理与操作审计接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from app.api.envelope import fail, ok
from app.config import get_settings
from app.constants import COPILOT_DISCLAIMER
from app.core.auth import (
    PERM_ADMIN_AUDIT,
    PERM_ADMIN_USERS,
    ROLE_LABELS,
    AuthUser,
    client_ip,
    extract_session_id,
    get_current_user,
    get_optional_user,
    record_audit,
    require_perm,
)
from app.db import auth_store

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class AdminCreateUserRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=40)
    display_name: str = Field(..., min_length=1, max_length=60)
    password: str = Field(..., min_length=6, max_length=128)
    role: str = "engineer"
    allowed_scenarios: list[str] = Field(default_factory=lambda: ["led", "smt", "general"])
    must_change_password: bool = True


class AdminUpdateUserRequest(BaseModel):
    display_name: str | None = None
    role: str | None = None
    allowed_scenarios: list[str] | None = None
    active: bool | None = None


class AdminResetPasswordRequest(BaseModel):
    new_password: str = Field(..., min_length=6, max_length=128)
    must_change_password: bool = True


def _evict_redis_sessions(session_ids: list[str]) -> None:
    try:
        from app.core.redis_bus import evict_cached_session

        for sid in session_ids:
            evict_cached_session(sid)
    except Exception:
        pass


@router.get("/auth/me")
def auth_me(request: Request):
    settings = get_settings()
    if settings.auth_enabled:
        auth_store.ensure_bootstrap_admin()
    user = get_optional_user(request)
    return ok(
        {
            "auth_mode": settings.auth_mode,
            "auth_enabled": settings.auth_enabled,
            "authenticated": user is not None,
            "user": user.as_public_dict() if user else None,
            "roles": [{"code": k, "label": v} for k, v in ROLE_LABELS.items()],
        }
    )


@router.post("/auth/login")
def auth_login(req: LoginRequest, request: Request, response: Response):
    settings = get_settings()
    auth_store.ensure_bootstrap_admin()
    user_dict, err = auth_store.authenticate_user(req.username, req.password)
    if err or not user_dict:
        record_audit(
            None,
            action="auth.login",
            resource_type="user",
            resource_id=req.username.strip().lower(),
            detail={"reason": err or "认证失败"},
            request=request,
            status="denied",
        )
        return fail(err or "用户名或密码错误", status_code=401)

    sess = auth_store.create_session(
        user_dict["id"],
        ttl_hours=settings.session_ttl_hours,
        ip_address=client_ip(request),
        user_agent=request.headers.get("User-Agent") or "",
    )
    response.set_cookie(
        key=settings.session_cookie_name,
        value=sess["session_id"],
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    auth_user = AuthUser(
        id=user_dict["id"],
        username=user_dict["username"],
        display_name=user_dict["display_name"],
        role=user_dict["role"],
        allowed_scenarios=tuple(user_dict.get("allowed_scenarios") or ("led", "smt", "general")),
        must_change_password=bool(user_dict.get("must_change_password")),
        auth_enabled=settings.auth_enabled,
    )
    record_audit(
        auth_user,
        action="auth.login",
        resource_type="session",
        resource_id=sess["session_id"][:12],
        request=request,
        status="ok",
    )
    return ok(
        {
            "user": auth_user.as_public_dict(),
            "expires_at": sess["expires_at"],
        },
        message="登录成功",
    )


@router.post("/auth/logout")
def auth_logout(request: Request, response: Response):
    settings = get_settings()
    user = get_optional_user(request)
    sid = extract_session_id(request)
    if sid:
        auth_store.revoke_session(sid)
        _evict_redis_sessions([sid])
    response.delete_cookie(key=settings.session_cookie_name, path="/")
    if user and user.auth_enabled:
        record_audit(user, action="auth.logout", resource_type="session", resource_id=sid[:12] if sid else None, request=request)
    return ok({"logged_out": True}, message="已退出登录")


@router.post("/auth/change-password")
def auth_change_password(
    req: ChangePasswordRequest,
    request: Request,
    user: AuthUser = Depends(get_current_user),
):
    if not user.auth_enabled:
        return fail("当前为本机免登模式，无需修改密码", status_code=400)
    ok_flag, msg = auth_store.change_user_password(
        user.id,
        old_password=req.old_password,
        new_password=req.new_password,
        must_change_password=False,
    )
    if not ok_flag:
        return fail(msg, status_code=400)
    cur_sid = extract_session_id(request)
    revoked = auth_store.revoke_user_sessions(user.id, keep_session_id=cur_sid or None)
    _evict_redis_sessions(revoked)
    if cur_sid:
        _evict_redis_sessions([cur_sid])
    record_audit(user, action="auth.change_password", resource_type="user", resource_id=user.id, request=request)
    return ok({"changed": True}, message="密码已更新，其他设备会话已下线")


# ---------- 管理员：用户管理与操作审计 ----------


@router.get("/admin/users")
def admin_list_users(_admin: AuthUser = Depends(require_perm(PERM_ADMIN_USERS))):
    users = auth_store.list_users()
    for u in users:
        u["role_label"] = ROLE_LABELS.get(u.get("role", ""), u.get("role"))
    return ok(
        {
            "records": users,
            "total": len(users),
            "roles": [{"code": k, "label": v} for k, v in ROLE_LABELS.items()],
        },
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.post("/admin/users")
def admin_create_user(
    req: AdminCreateUserRequest,
    request: Request,
    admin: AuthUser = Depends(require_perm(PERM_ADMIN_USERS)),
):
    try:
        created = auth_store.create_user(
            username=req.username,
            display_name=req.display_name,
            password=req.password,
            role=req.role,
            allowed_scenarios=req.allowed_scenarios,
            must_change_password=req.must_change_password,
            created_by=admin.username,
        )
    except ValueError as exc:
        return fail(str(exc), status_code=400)
    created["role_label"] = ROLE_LABELS.get(created.get("role", ""), created.get("role"))
    record_audit(
        admin,
        action="admin.user_create",
        resource_type="user",
        resource_id=created["id"],
        detail={"username": created["username"], "role": created["role"], "scenarios": created["allowed_scenarios"]},
        request=request,
    )
    return ok(created, message=f"已创建用户「{created['username']}」")


@router.patch("/admin/users/{user_id}")
def admin_update_user(
    user_id: str,
    req: AdminUpdateUserRequest,
    request: Request,
    admin: AuthUser = Depends(require_perm(PERM_ADMIN_USERS)),
):
    if user_id == admin.id and req.active is False:
        return fail("不能停用当前登录的管理员账号", status_code=400)
    try:
        updated = auth_store.update_user(user_id, req.model_dump(exclude_none=True))
    except ValueError as exc:
        return fail(str(exc), status_code=400)
    if not updated:
        return fail("用户不存在", status_code=404)
    # 停用或角色变更立即刷新/踢下线，确保权限秒级生效
    revoked = auth_store.revoke_user_sessions(user_id) if (req.active is False or req.role is not None or req.allowed_scenarios is not None) else []
    _evict_redis_sessions(revoked)
    updated["role_label"] = ROLE_LABELS.get(updated.get("role", ""), updated.get("role"))
    record_audit(
        admin,
        action="admin.user_update",
        resource_type="user",
        resource_id=user_id,
        detail=req.model_dump(exclude_none=True),
        request=request,
    )
    return ok(updated, message="用户信息已更新")


@router.post("/admin/users/{user_id}/reset-password")
def admin_reset_password(
    user_id: str,
    req: AdminResetPasswordRequest,
    request: Request,
    admin: AuthUser = Depends(require_perm(PERM_ADMIN_USERS)),
):
    ok_flag, msg = auth_store.change_user_password(
        user_id,
        new_password=req.new_password,
        must_change_password=req.must_change_password,
    )
    if not ok_flag:
        return fail(msg, status_code=400)
    revoked = auth_store.revoke_user_sessions(user_id)
    _evict_redis_sessions(revoked)
    record_audit(admin, action="admin.user_reset_password", resource_type="user", resource_id=user_id, request=request)
    return ok({"reset": True, "kicked_sessions": len(revoked)}, message="已重置密码并强制下线旧会话")


@router.post("/admin/users/{user_id}/kick")
def admin_kick_user(
    user_id: str,
    request: Request,
    admin: AuthUser = Depends(require_perm(PERM_ADMIN_USERS)),
):
    if not auth_store.get_user_by_id(user_id):
        return fail("用户不存在", status_code=404)
    revoked = auth_store.revoke_user_sessions(user_id)
    _evict_redis_sessions(revoked)
    record_audit(admin, action="admin.user_kick", resource_type="user", resource_id=user_id, detail={"kicked": len(revoked)}, request=request)
    return ok({"kicked_sessions": len(revoked)}, message=f"已强制下线 {len(revoked)} 个活跃会话")


@router.get("/admin/audit-logs")
def admin_audit_logs(
    limit: int = 100,
    action: str | None = None,
    actor: str | None = None,
    _admin: AuthUser = Depends(require_perm(PERM_ADMIN_AUDIT)),
):
    records = auth_store.list_audit_logs(limit=limit, action=action or None, actor_username=actor or None)
    return ok({"records": records, "total": len(records)})
