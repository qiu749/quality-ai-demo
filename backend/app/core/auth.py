"""RBAC 细粒度权限控制、场景数据范围隔离与 FastAPI 鉴权依赖。

角色体系（4 档）：
- viewer   : 只读查看 + 按授权场景发起 AI 分析 + 管理自己的会话与个人偏好记忆
- engineer : 质量/工艺工程师，可维护风险状态、建本人巡检、上传知识库、写团队共享记忆、建纯 SOP 技能
- qa_lead  : 质量主管，可跨人管理本场景全部巡检、团队记忆、知识库与纯 SOP 技能，查看团队使用统计
- admin    : 系统管理员，独占用户管理、技能脚本授权/执行/撤销、全局审计与强制踢下线
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from fastapi import Depends, HTTPException, Request

from app.config import get_settings
from app.db import auth_store

# ---------- 权限常量 ----------

PERM_ANALYSIS_RUN = "analysis:run"
PERM_REPORT_EXPORT = "report:export"
PERM_RISK_READ = "risk:read"
PERM_RISK_WRITE = "risk:write"
PERM_SCHEDULE_READ = "schedule:read"
PERM_SCHEDULE_WRITE = "schedule:write"
PERM_SCHEDULE_MANAGE_ALL = "schedule:manage_all"
PERM_KNOWLEDGE_READ = "knowledge:read"
PERM_KNOWLEDGE_WRITE = "knowledge:write"
PERM_KNOWLEDGE_MANAGE_ALL = "knowledge:manage_all"
PERM_MEMORY_PERSONAL = "memory:personal"
PERM_MEMORY_TEAM_WRITE = "memory:team_write"
PERM_MEMORY_TEAM_MANAGE_ALL = "memory:team_manage_all"
PERM_SKILL_USE = "skill:use"
PERM_SKILL_WRITE_SOP = "skill:write_sop"
PERM_SKILL_MANAGE_ALL = "skill:manage_all"
PERM_SKILL_SCRIPTS_ADMIN = "skill:scripts_admin"
PERM_TRACES_READ_SELF = "traces:read_self"
PERM_TRACES_READ_TEAM = "traces:read_team"
PERM_TRACES_READ_ALL = "traces:read_all"
PERM_ADMIN_USERS = "admin:users"
PERM_ADMIN_AUDIT = "admin:audit"

ROLE_LABELS = {
    "viewer": "只读观察者",
    "engineer": "质量工程师",
    "qa_lead": "质量主管",
    "admin": "系统管理员",
}

_VIEWER_PERMS = frozenset(
    {
        PERM_ANALYSIS_RUN,
        PERM_REPORT_EXPORT,
        PERM_RISK_READ,
        PERM_SCHEDULE_READ,
        PERM_KNOWLEDGE_READ,
        PERM_MEMORY_PERSONAL,
        PERM_SKILL_USE,
        PERM_TRACES_READ_SELF,
    }
)

_ENGINEER_PERMS = _VIEWER_PERMS | frozenset(
    {
        PERM_RISK_WRITE,
        PERM_SCHEDULE_WRITE,
        PERM_KNOWLEDGE_WRITE,
        PERM_MEMORY_TEAM_WRITE,
        PERM_SKILL_WRITE_SOP,
    }
)

_QA_LEAD_PERMS = _ENGINEER_PERMS | frozenset(
    {
        PERM_SCHEDULE_MANAGE_ALL,
        PERM_KNOWLEDGE_MANAGE_ALL,
        PERM_MEMORY_TEAM_MANAGE_ALL,
        PERM_SKILL_MANAGE_ALL,
        PERM_TRACES_READ_TEAM,
    }
)

_ADMIN_PERMS = _QA_LEAD_PERMS | frozenset(
    {
        PERM_SKILL_SCRIPTS_ADMIN,
        PERM_TRACES_READ_ALL,
        PERM_ADMIN_USERS,
        PERM_ADMIN_AUDIT,
    }
)

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "viewer": _VIEWER_PERMS,
    "engineer": _ENGINEER_PERMS,
    "qa_lead": _QA_LEAD_PERMS,
    "admin": _ADMIN_PERMS,
}


@dataclass(frozen=True)
class AuthUser:
    id: str
    username: str
    display_name: str
    role: str
    allowed_scenarios: tuple[str, ...]
    must_change_password: bool = False
    auth_enabled: bool = False

    @property
    def permissions(self) -> frozenset[str]:
        return ROLE_PERMISSIONS.get(self.role, _VIEWER_PERMS)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def has_perm(self, perm: str) -> bool:
        return perm in self.permissions

    def can_access_scenario(self, scenario: str | None) -> bool:
        if not self.auth_enabled or self.is_admin:
            return True
        if "*" in self.allowed_scenarios:
            return True
        norm = (scenario or "").strip().lower()
        if not norm or norm == "general":
            return True
        return norm in self.allowed_scenarios

    def can_manage_owned(self, owner_id: str | None, manage_all_perm: str) -> bool:
        if not self.auth_enabled or self.has_perm(manage_all_perm):
            return True
        return bool(owner_id and owner_id == self.id)

    def as_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "role": self.role,
            "role_label": ROLE_LABELS.get(self.role, self.role),
            "allowed_scenarios": list(self.allowed_scenarios),
            "permissions": sorted(self.permissions),
            "must_change_password": self.must_change_password,
            "auth_enabled": self.auth_enabled,
        }


def local_anonymous_user() -> AuthUser:
    return AuthUser(
        id="local-dev",
        username="local",
        display_name="本机用户",
        role="admin",
        allowed_scenarios=("*",),
        must_change_password=False,
        auth_enabled=False,
    )


def extract_session_id(request: Request) -> str:
    settings = get_settings()
    sid = request.cookies.get(settings.session_cookie_name) or ""
    if sid:
        return sid.strip()
    auth_header = request.headers.get("Authorization") or ""
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""


def _resolve_session_user(session_id: str) -> dict[str, Any] | None:
    if not session_id:
        return None
    # M3 Redis Session 快路径：命中则免打数据库，吊销时同步清除
    try:
        from app.core.redis_bus import get_cached_session_user, set_cached_session_user

        cached = get_cached_session_user(session_id)
        if cached is not None:
            return cached if cached else None
        user_dict = auth_store.get_active_session_user(session_id)
        if user_dict:
            set_cached_session_user(session_id, user_dict)
        return user_dict
    except Exception:
        return auth_store.get_active_session_user(session_id)


def get_optional_user(request: Request) -> AuthUser | None:
    settings = get_settings()
    if not settings.auth_enabled:
        return local_anonymous_user()
    sid = extract_session_id(request)
    if not sid:
        return None
    u = _resolve_session_user(sid)
    if not u:
        return None
    return AuthUser(
        id=str(u["id"]),
        username=str(u["username"]),
        display_name=str(u.get("display_name") or u["username"]),
        role=str(u.get("role") or "viewer"),
        allowed_scenarios=tuple(u.get("allowed_scenarios") or ("led", "smt", "general")),
        must_change_password=bool(u.get("must_change_password")),
        auth_enabled=True,
    )


def get_current_user(request: Request) -> AuthUser:
    user = get_optional_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="请先登录后再访问")
    return user


def require_perm(perm: str) -> Callable[..., AuthUser]:
    def _dep(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if not user.has_perm(perm):
            raise HTTPException(status_code=403, detail=f"当前角色（{ROLE_LABELS.get(user.role, user.role)}）无权执行此操作（缺少权限：{perm}）")
        return user

    return _dep


def ensure_scenario_access(user: AuthUser, scenario: str | None) -> None:
    if not user.can_access_scenario(scenario):
        raise HTTPException(status_code=403, detail=f"你的账号未获授权访问业务场景「{scenario}」")


def client_ip(request: Request | None) -> str:
    if request is None:
        return ""
    fwd = request.headers.get("X-Forwarded-For")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else ""


def record_audit(
    user: AuthUser | None,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    detail: dict[str, Any] | None = None,
    request: Request | None = None,
    status: str = "ok",
) -> None:
    try:
        auth_store.record_audit_log(
            actor_user_id=user.id if user else None,
            actor_username=user.username if user else None,
            actor_role=user.role if user else None,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            detail=detail,
            ip_address=client_ip(request),
            status=status,
        )
    except Exception:
        pass
