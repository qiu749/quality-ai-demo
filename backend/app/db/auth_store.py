"""多用户账号、服务端 Session 与操作审计存储（双引擎：SQLite / PostgreSQL）。"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import get_settings
from app.db.engine import add_missing_columns, db_identity
from app.db.predictions import connect

AUTH_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'viewer',
    allowed_scenarios_json TEXT NOT NULL DEFAULT '["led","smt","general"]',
    active INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    failed_login_count INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    created_by TEXT,
    last_login_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username);

CREATE TABLE IF NOT EXISTS user_sessions (
    session_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    ip_address TEXT,
    user_agent TEXT,
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions(user_id, revoked);

CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    actor_user_id TEXT,
    actor_username TEXT,
    actor_role TEXT,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT,
    detail_json TEXT,
    ip_address TEXT,
    status TEXT NOT NULL DEFAULT 'ok',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);
"""

MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 10
MAX_AUDIT_RETENTION = 5000

_INIT_PATHS: set[str] = set()
_INIT_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ensure(conn: Any) -> None:
    key = db_identity(conn)
    if key in _INIT_PATHS:
        return
    with _INIT_LOCK:
        if key not in _INIT_PATHS:
            conn.executescript(AUTH_SCHEMA)
            add_missing_columns(
                conn,
                "users",
                [
                    ("must_change_password", "INTEGER NOT NULL DEFAULT 0"),
                    ("failed_login_count", "INTEGER NOT NULL DEFAULT 0"),
                    ("locked_until", "TEXT"),
                ],
            )
            _INIT_PATHS.add(key)


# ---------- 密码安全哈希（stdlib scrypt，抗 GPU 暴力破解，零外部依赖） ----------


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
        dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def _public_user(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    try:
        scenarios = json.loads(row.get("allowed_scenarios_json") or '["led","smt","general"]')
    except Exception:
        scenarios = ["led", "smt", "general"]
    if not isinstance(scenarios, list) or not scenarios:
        scenarios = ["led", "smt", "general"]
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row.get("display_name") or row["username"],
        "role": row.get("role") or "viewer",
        "allowed_scenarios": scenarios,
        "active": bool(row.get("active", 1)),
        "must_change_password": bool(row.get("must_change_password", 0)),
        "failed_login_count": int(row.get("failed_login_count") or 0),
        "locked_until": row.get("locked_until"),
        "created_by": row.get("created_by"),
        "last_login_at": row.get("last_login_at"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


def ensure_bootstrap_admin() -> dict[str, Any] | None:
    """在本地登录模式下，若库内尚无任何用户，自动初始化默认管理员（首次登录需改密）。"""
    settings = get_settings()
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
        if row and int(row["cnt"]) > 0:
            return None
        uname = (settings.bootstrap_admin_username or "admin").strip().lower()
        pwd = settings.bootstrap_admin_password or "Admin@123456"
        return create_user(
            username=uname,
            display_name="系统管理员",
            password=pwd,
            role="admin",
            allowed_scenarios=["*"],
            must_change_password=True,
            created_by="system_bootstrap",
        )
    finally:
        conn.close()


def create_user(
    *,
    username: str,
    display_name: str,
    password: str,
    role: str = "viewer",
    allowed_scenarios: list[str] | None = None,
    active: bool = True,
    must_change_password: bool = False,
    created_by: str | None = None,
) -> dict[str, Any]:
    uname = (username or "").strip().lower()
    if len(uname) < 2 or len(uname) > 40 or not all(c.isalnum() or c in "._-" for c in uname):
        raise ValueError("用户名需为 2-40 位字母、数字或 ._- 组合")
    if len(password or "") < 6:
        raise ValueError("密码长度至少 6 位")
    if role not in {"viewer", "engineer", "qa_lead", "admin"}:
        raise ValueError("无效的角色类型")
    scenarios = [str(s).strip().lower() for s in (allowed_scenarios or ["led", "smt", "general"]) if str(s).strip()]
    if not scenarios:
        scenarios = ["led", "smt", "general"]
    now = _now()
    uid = uuid.uuid4().hex
    conn = connect()
    try:
        _ensure(conn)
        dup = conn.execute("SELECT id FROM users WHERE username = ?", (uname,)).fetchone()
        if dup:
            raise ValueError(f"用户名「{uname}」已存在")
        conn.execute(
            """INSERT INTO users(
                id, username, display_name, password_hash, role, allowed_scenarios_json,
                active, must_change_password, failed_login_count, locked_until,
                created_by, last_login_at, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                uid,
                uname,
                (display_name or uname).strip()[:60],
                hash_password(password),
                role,
                json.dumps(scenarios, ensure_ascii=False),
                1 if active else 0,
                1 if must_change_password else 0,
                0,
                None,
                created_by,
                None,
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        return _public_user(dict(row))  # type: ignore[return-value]
    finally:
        conn.close()


def get_user_by_id(user_id: str) -> dict[str, Any] | None:
    if not user_id:
        return None
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _public_user(dict(row)) if row else None
    finally:
        conn.close()


def get_user_by_username(username: str) -> dict[str, Any] | None:
    uname = (username or "").strip().lower()
    if not uname:
        return None
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
        return _public_user(dict(row)) if row else None
    finally:
        conn.close()


def list_users() -> list[dict[str, Any]]:
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute("SELECT * FROM users ORDER BY created_at ASC").fetchall()
        return [_public_user(dict(r)) for r in rows]  # type: ignore[misc]
    finally:
        conn.close()


def authenticate_user(username: str, password: str) -> tuple[dict[str, Any] | None, str | None]:
    """校验用户名密码，带连续失败自动锁定防爆破。返回 `(user_dict, error_message)`。"""
    uname = (username or "").strip().lower()
    if not uname or not password:
        return None, "请输入用户名和密码"
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
        if not row:
            return None, "用户名或密码错误"
        rec = dict(row)
        if not rec.get("active"):
            return None, "该账号已被停用，请联系系统管理员"
        locked_until = rec.get("locked_until")
        if locked_until and str(locked_until) > now_iso:
            return None, f"登录失败次数过多，账号已临时锁定至 {str(locked_until).replace('T', ' ').replace('Z', ' UTC')}"
        if not verify_password(password, str(rec.get("password_hash") or "")):
            fails = int(rec.get("failed_login_count") or 0) + 1
            next_lock = None
            if fails >= MAX_FAILED_LOGINS:
                next_lock = (now_dt + timedelta(minutes=LOCK_MINUTES)).strftime("%Y-%m-%dT%H:%M:%SZ")
            conn.execute(
                "UPDATE users SET failed_login_count = ?, locked_until = ?, updated_at = ? WHERE id = ?",
                (fails, next_lock, now_iso, rec["id"]),
            )
            conn.commit()
            if next_lock:
                return None, f"连续 {MAX_FAILED_LOGINS} 次密码错误，账号已锁定 {LOCK_MINUTES} 分钟"
            return None, "用户名或密码错误"
        conn.execute(
            "UPDATE users SET failed_login_count = 0, locked_until = NULL, last_login_at = ?, updated_at = ? WHERE id = ?",
            (now_iso, now_iso, rec["id"]),
        )
        conn.commit()
        fresh = conn.execute("SELECT * FROM users WHERE id = ?", (rec["id"],)).fetchone()
        return _public_user(dict(fresh)), None
    finally:
        conn.close()


def update_user(user_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    values: dict[str, Any] = {}
    if "display_name" in payload and payload["display_name"] is not None:
        dn = str(payload["display_name"]).strip()[:60]
        if dn:
            values["display_name"] = dn
    if "role" in payload and payload["role"] is not None:
        role = str(payload["role"]).strip()
        if role not in {"viewer", "engineer", "qa_lead", "admin"}:
            raise ValueError("无效的角色类型")
        values["role"] = role
    if "allowed_scenarios" in payload and payload["allowed_scenarios"] is not None:
        sc = [str(s).strip().lower() for s in payload["allowed_scenarios"] if str(s).strip()]
        if not sc:
            raise ValueError("至少需要分配一个业务场景")
        values["allowed_scenarios_json"] = json.dumps(sc, ensure_ascii=False)
    if "active" in payload and payload["active"] is not None:
        values["active"] = 1 if payload["active"] else 0
        if payload["active"]:
            values["failed_login_count"] = 0
            values["locked_until"] = None
    if not values:
        return get_user_by_id(user_id)
    values["updated_at"] = _now()
    conn = connect()
    try:
        _ensure(conn)
        sets = ", ".join(f"{k} = ?" for k in values)
        cur = conn.execute(f"UPDATE users SET {sets} WHERE id = ?", [*values.values(), user_id])
        conn.commit()
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _public_user(dict(row)) if row else None
    finally:
        conn.close()


def change_user_password(
    user_id: str,
    *,
    new_password: str,
    old_password: str | None = None,
    must_change_password: bool = False,
) -> tuple[bool, str]:
    if len(new_password or "") < 6:
        return False, "新密码长度至少 6 位"
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            return False, "用户不存在"
        if old_password is not None:
            if not verify_password(old_password, str(row["password_hash"] or "")):
                return False, "原密码不正确"
        now = _now()
        conn.execute(
            """UPDATE users SET password_hash = ?, must_change_password = ?,
               failed_login_count = 0, locked_until = NULL, updated_at = ? WHERE id = ?""",
            (hash_password(new_password), 1 if must_change_password else 0, now, user_id),
        )
        conn.commit()
        return True, "密码已更新"
    finally:
        conn.close()


# ---------- 服务端 Session（配合 Redis 快速缓存与秒级吊销） ----------


def create_session(
    user_id: str,
    *,
    ttl_hours: int = 24,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    exp_iso = (now_dt + timedelta(hours=max(1, int(ttl_hours)))).strftime("%Y-%m-%dT%H:%M:%SZ")
    sid = secrets.token_urlsafe(32)
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            """INSERT INTO user_sessions(session_id, user_id, ip_address, user_agent, expires_at, revoked, created_at, last_seen_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (sid, user_id, (ip_address or "")[:64], (user_agent or "")[:200], exp_iso, 0, now_iso, now_iso),
        )
        conn.commit()
        return {"session_id": sid, "user_id": user_id, "expires_at": exp_iso, "created_at": now_iso}
    finally:
        conn.close()


def get_active_session_user(session_id: str) -> dict[str, Any] | None:
    if not session_id:
        return None
    now_iso = _now()
    conn = connect()
    try:
        _ensure(conn)
        srow = conn.execute(
            "SELECT * FROM user_sessions WHERE session_id = ? AND revoked = 0 AND expires_at > ?",
            (session_id, now_iso),
        ).fetchone()
        if not srow:
            return None
        urow = conn.execute("SELECT * FROM users WHERE id = ? AND active = 1", (srow["user_id"],)).fetchone()
        if not urow:
            return None
        return _public_user(dict(urow))
    finally:
        conn.close()


def revoke_session(session_id: str) -> None:
    if not session_id:
        return
    conn = connect()
    try:
        _ensure(conn)
        conn.execute("UPDATE user_sessions SET revoked = 1 WHERE session_id = ?", (session_id,))
        conn.commit()
    finally:
        conn.close()


def revoke_user_sessions(user_id: str, *, keep_session_id: str | None = None) -> list[str]:
    """吊销某用户的所有活跃会话（停用账号/强制踢下线/重置密码时调用），返回被吊销的 session_id 列表。"""
    conn = connect()
    try:
        _ensure(conn)
        if keep_session_id:
            rows = conn.execute(
                "SELECT session_id FROM user_sessions WHERE user_id = ? AND revoked = 0 AND session_id != ?",
                (user_id, keep_session_id),
            ).fetchall()
            conn.execute(
                "UPDATE user_sessions SET revoked = 1 WHERE user_id = ? AND session_id != ?",
                (user_id, keep_session_id),
            )
        else:
            rows = conn.execute(
                "SELECT session_id FROM user_sessions WHERE user_id = ? AND revoked = 0",
                (user_id,),
            ).fetchall()
            conn.execute("UPDATE user_sessions SET revoked = 1 WHERE user_id = ?", (user_id,))
        conn.commit()
        return [str(r["session_id"]) for r in rows]
    finally:
        conn.close()


# ---------- 操作审计日志 ----------


def record_audit_log(
    *,
    actor_user_id: str | None,
    actor_username: str | None,
    actor_role: str | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    detail: dict[str, Any] | None = None,
    ip_address: str | None = None,
    status: str = "ok",
) -> dict[str, Any]:
    now = _now()
    aid = uuid.uuid4().hex
    detail_json = json.dumps(detail or {}, ensure_ascii=False, default=str)[:2000]
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            """INSERT INTO audit_logs(
                id, actor_user_id, actor_username, actor_role, action,
                resource_type, resource_id, detail_json, ip_address, status, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                aid,
                actor_user_id,
                actor_username,
                actor_role,
                action,
                resource_type,
                resource_id,
                detail_json,
                (ip_address or "")[:64],
                status,
                now,
            ),
        )
        conn.execute(
            "DELETE FROM audit_logs WHERE id NOT IN (SELECT id FROM audit_logs ORDER BY created_at DESC LIMIT ?)",
            (MAX_AUDIT_RETENTION,),
        )
        conn.commit()
        return {
            "id": aid,
            "actor_user_id": actor_user_id,
            "actor_username": actor_username,
            "actor_role": actor_role,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "detail": detail or {},
            "ip_address": ip_address,
            "status": status,
            "created_at": now,
        }
    finally:
        conn.close()


def list_audit_logs(
    *,
    limit: int = 100,
    action: str | None = None,
    actor_username: str | None = None,
) -> list[dict[str, Any]]:
    eff_limit = max(1, min(int(limit or 100), 500))
    where: list[str] = []
    params: list[Any] = []
    if action:
        where.append("action = ?")
        params.append(action)
    if actor_username:
        where.append("actor_username = ?")
        params.append(actor_username)
    sql = "SELECT * FROM audit_logs"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(eff_limit)
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(sql, params).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            try:
                item["detail"] = json.loads(item.get("detail_json") or "{}")
            except Exception:
                item["detail"] = {}
            item.pop("detail_json", None)
            out.append(item)
        return out
    finally:
        conn.close()
