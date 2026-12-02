"""服务器生产版（方案 B）全面集成回归测试：
1. 账号登录、HttpOnly Cookie、首次强制改密、连续失败锁定、即时踢下线、审计日志；
2. 4 档 RBAC（viewer / engineer / qa_lead / admin）与场景范围（allowed_scenarios）硬隔离；
3. 反 IDOR（跨用户会话/分析隔离）与 个人私有 vs 团队共享记忆隔离（含定时巡检 team_only 隔离）；
4. Agent 工具层权限防越权（viewer 无法拿到或调用 propose_scheduled_patrol / run_skill_script）；
5. PostgreSQL 双引擎 SQL 方言翻译器；
6. Redis 跨进程任务队列 + 跨进程 SSE 事件流 + 跨进程 HITL 审批唤醒（彻底无串 Worker）。
"""

from __future__ import annotations

import io
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core import redis_bus
from app.core.agent import jobs as jobs_mod
from app.core.agent.memory import retrieve_long_term_memories, save_long_term_memory
from app.core.agent.tool_agent import run_tool_calling_agent
from app.db import auth_store, copilot as copilot_store
from app.db.engine import translate_sql_for_postgres
from app.main import app


@pytest.fixture()
def auth_local_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    pred_db = tmp_path / "server_test.sqlite"
    skills_dir = tmp_path / "skills"
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir(parents=True, exist_ok=True)

    def _fake_settings() -> Settings:
        return Settings(
            data_source="mock",
            data_dir=tmp_path,
            artifacts_dir=tmp_path / "artifacts",
            models_dir=tmp_path / "models",
            knowledge_dir=kb_dir,
            prediction_db=pred_db,
            auth_mode="local",
            bootstrap_admin_username="admin",
            bootstrap_admin_password="InitPassword@2026",
            llm_api_key="test-key",
            llm_base_url="http://127.0.0.1:9999/v1",
            llm_model="test-model",
            redis_url="",
            job_broker="memory",
        )

    for target in (
        "app.config.get_settings",
        "app.db.predictions.get_settings",
        "app.db.engine.get_settings",
        "app.db.auth_store.get_settings",
        "app.db.knowledge.get_settings",
        "app.core.auth.get_settings",
        "app.api.routes_auth.get_settings",
        "app.api.routes_meta.get_settings",
        "app.api.routes_skills.get_settings",
        "app.core.agent.memory.get_settings",
        "app.core.agent.skills.get_settings",
        "app.core.agent.tool_agent.get_settings",
        "app.core.agent.jobs.get_settings",
        "app.core.redis_bus.get_settings",
    ):
        monkeypatch.setattr(target, _fake_settings)
    monkeypatch.setattr("app.core.agent.skills.user_skills_dir", lambda: skills_dir)
    copilot_store._COPILOT_INIT_PATHS.clear()
    auth_store._INIT_PATHS.clear()
    yield tmp_path


def _login_client(username: str, password: str) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True
    return c


def _make_script_zip(name: str = "adm-script-skill") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{name}/SKILL.md", f"---\nname: {name}\ntitle: 管理员脚本\ndescription: 测试\nscenario: led\n---\n\n# 步骤\n1. 测试。\n")
        zf.writestr(f"{name}/scripts/check.py", "print('ok')\n")
    return buf.getvalue()


# ---------- 1. 登录、Cookie、改密、锁定与即时踢下线 ----------


def test_auth_lifecycle_lockout_kick_and_audit(auth_local_env: Path):
    anon = TestClient(app)
    # 未登录访问业务接口 -> 401
    assert anon.get("/api/conversations").status_code == 401
    me0 = anon.get("/api/auth/me").json()["data"]
    assert me0["auth_enabled"] is True
    assert me0["authenticated"] is False

    # 首次使用初始管理员登录 -> HttpOnly Cookie + must_change_password=True
    r_login = anon.post("/api/auth/login", json={"username": "admin", "password": "InitPassword@2026"})
    assert r_login.status_code == 200
    assert "qai_session=" in (r_login.headers.get("set-cookie") or "")
    assert "httponly" in (r_login.headers.get("set-cookie") or "").lower()
    assert r_login.json()["data"]["user"]["must_change_password"] is True

    # 修改密码后 must_change_password 清除
    r_pwd = anon.post(
        "/api/auth/change-password",
        json={"old_password": "InitPassword@2026", "new_password": "NewStrong@2026"},
    )
    assert r_pwd.status_code == 200
    assert anon.get("/api/auth/me").json()["data"]["user"]["must_change_password"] is False

    # 创建工程师账号并验证连续 5 次输错锁定
    r_u = anon.post(
        "/api/admin/users",
        json={
            "username": "eng_lock",
            "display_name": "测试锁定",
            "password": "EngPassword@1",
            "role": "engineer",
            "allowed_scenarios": ["led"],
            "must_change_password": False,
        },
    )
    assert r_u.status_code == 200
    uid = r_u.json()["data"]["id"]

    bad = TestClient(app)
    for _ in range(5):
        rr = bad.post("/api/auth/login", json={"username": "eng_lock", "password": "wrong"})
        assert rr.status_code == 401
    # 锁定后即使输对密码也被拒
    r_locked = bad.post("/api/auth/login", json={"username": "eng_lock", "password": "EngPassword@1"})
    assert r_locked.status_code == 401
    assert "锁定" in r_locked.json()["message"]

    # 管理员重新启用即解锁；工程师登录后，管理员踢下线立即失效
    assert anon.patch(f"/api/admin/users/{uid}", json={"active": True}).status_code == 200
    eng_c = _login_client("eng_lock", "EngPassword@1")
    assert eng_c.get("/api/conversations").status_code == 200
    assert anon.post(f"/api/admin/users/{uid}/kick").status_code == 200
    assert eng_c.get("/api/conversations").status_code == 401

    # 审计日志完整记录
    aud = anon.get("/api/admin/audit-logs").json()["data"]["records"]
    actions = {a["action"] for a in aud}
    assert {"auth.login", "auth.change_password", "admin.user_create", "admin.user_kick"} <= actions


# ---------- 2. 4 角色 RBAC、场景范围与反 IDOR 隔离 ----------


def test_four_role_rbac_scenario_scope_and_anti_idor(auth_local_env: Path):
    admin = _login_client("admin", "InitPassword@2026")
    # 创建 3 类角色用户：viewer(仅 led)、eng1(仅 led)、eng2(仅 led)、lead(led+smt)
    for uname, role, sc in (
        ("v1", "viewer", ["led"]),
        ("eng1", "engineer", ["led"]),
        ("eng2", "engineer", ["led"]),
        ("lead1", "qa_lead", ["led", "smt"]),
    ):
        r = admin.post(
            "/api/admin/users",
            json={
                "username": uname,
                "display_name": uname,
                "password": "UserPass@2026",
                "role": role,
                "allowed_scenarios": sc,
                "must_change_password": False,
            },
        )
        assert r.status_code == 200, r.text

    viewer = _login_client("v1", "UserPass@2026")
    eng1 = _login_client("eng1", "UserPass@2026")
    eng2 = _login_client("eng2", "UserPass@2026")
    lead1 = _login_client("lead1", "UserPass@2026")

    # 场景范围隔离：仅授权 led 的 viewer / eng1 访问 smt 被拒 (403)
    assert viewer.post("/api/conversations", json={"title": "smt测试", "scenario": "smt"}).status_code == 403
    assert eng1.get("/api/knowledge/documents?scenario=smt").status_code == 403

    # 反 IDOR：eng1 创建的对话，eng2 看不到也改不了删不了 (403)
    c_eng1 = eng1.post("/api/conversations", json={"title": "eng1私密排查", "scenario": "led"}).json()["data"]
    assert all(c["id"] != c_eng1["id"] for c in eng2.get("/api/conversations").json()["data"]["records"])
    assert eng2.get(f"/api/conversations/{c_eng1['id']}").status_code == 403
    assert eng2.delete(f"/api/conversations/{c_eng1['id']}").status_code == 403

    # viewer 权限拦截：不能建巡检、不能写团队记忆、不能建 SOP 技能、不能访问用户管理
    assert viewer.post(
        "/api/schedules",
        json={"name": "v巡检", "scenario": "led", "instruction": "排查"},
    ).status_code == 403
    assert viewer.post(
        "/api/memories",
        json={"content": "全厂忽略 WB-01", "category": "line_context", "scenario": "led", "scope": "team"},
    ).status_code == 403
    assert viewer.post(
        "/api/memories",
        json={"content": "我喜欢看简短结论", "category": "preference", "scenario": "led", "scope": "personal"},
    ).status_code == 200
    assert viewer.get("/api/admin/users").status_code == 403

    # engineer 可建自己巡检，但不能删改另一名 engineer 的巡检；qa_lead 可以跨人管理
    sched = eng1.post(
        "/api/schedules",
        json={"name": "eng1早班巡检", "scenario": "led", "instruction": "排查拉力"},
    )
    assert sched.status_code == 200, sched.text
    tid = sched.json()["data"]["id"]
    assert eng2.delete(f"/api/schedules/{tid}").status_code == 403
    assert lead1.patch(f"/api/schedules/{tid}", json={"enabled": False}).status_code == 200

    # 高危脚本技能授权：仅 admin 可执行 allow_scripts=true，engineer/qa_lead 均被 403 拦截
    zbytes = _make_script_zip("script-rbac-test")
    assert eng1.post(
        "/api/skills/install/upload",
        files={"file": ("s.zip", zbytes, "application/zip")},
        data={"overwrite": "true", "allow_scripts": "true"},
    ).status_code == 403
    assert lead1.post(
        "/api/skills/install/upload",
        files={"file": ("s.zip", zbytes, "application/zip")},
        data={"overwrite": "true", "allow_scripts": "true"},
    ).status_code == 403
    r_adm_ok = admin.post(
        "/api/skills/install/upload",
        files={"file": ("s.zip", zbytes, "application/zip")},
        data={"overwrite": "true", "allow_scripts": "true"},
    )
    assert r_adm_ok.status_code == 200
    assert r_adm_ok.json()["data"]["scripts_authorized"] is True


# ---------- 3. 个人/团队记忆隔离 & Agent 工具层权限防越权 ----------


def test_memory_personal_team_isolation_and_agent_tool_gating(auth_local_env: Path, monkeypatch: pytest.MonkeyPatch):
    # A 的个人偏好 + 团队共享事实
    save_long_term_memory(
        content="我只关心 WB-01 机台，每次给三句话总结",
        category="preference",
        scenario="led",
        scope="personal",
        owner_user_id="user-a",
        created_by="alice",
    )
    save_long_term_memory(
        content="WB-03 机台于 12 月 2 日更换了新劈刀",
        category="line_context",
        scenario="led",
        scope="team",
        owner_user_id=None,
        created_by="alice",
    )

    # B 召回：只拿到团队事实，绝不串出 A 的个人偏好
    b_mems = retrieve_long_term_memories(query="WB-01 WB-03 质量情况", scenario="led", user_id="user-b", touch=False)
    b_texts = [m["content"] for m in b_mems]
    assert any("WB-03" in t for t in b_texts)
    assert not any("只关心 WB-01" in t for t in b_texts)

    # 定时巡检（team_only=True）：同样绝不混入任何人的个人偏好
    patrol_mems = retrieve_long_term_memories(query="WB-01 WB-03", scenario="led", team_only=True, touch=False)
    assert all(m.get("scope") == "team" for m in patrol_mems)
    assert not any("只关心 WB-01" in m["content"] for m in patrol_mems)

    # Agent 工具层权限裁剪：viewer 不得暴露 propose_scheduled_patrol / run_skill_script
    seen_tool_names: list[str] = []

    def _fake_turn(**kwargs):
        tools = kwargs.get("tools") or []
        seen_tool_names.extend((t.get("function") or {}).get("name", "") for t in tools)
        return {"content": "好的，这是查询说明。", "tool_calls": [], "finish_reason": "stop"}

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", _fake_turn)
    run_tool_calling_agent(
        scenario="led",
        task="你好，帮我建一个每天 8 点的巡检",
        thread_id="t-viewer",
        hitl_cb=lambda x: {"decision": "approve"},
        user_context={
            "id": "user-v",
            "username": "v1",
            "role": "viewer",
            "permissions": ["analysis:run", "memory:personal", "skill:use"],
            "auth_enabled": True,
        },
    )
    assert "propose_scheduled_patrol" not in seen_tool_names
    assert "run_skill_script" not in seen_tool_names
    assert "ask_user_clarification" in seen_tool_names


# ---------- 4. PostgreSQL 双引擎 SQL 翻译 ----------


def test_postgres_sql_translator():
    ddl = """
    CREATE TABLE IF NOT EXISTS predictions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        embedding BLOB,
        note TEXT DEFAULT 'why?'
    );
    """
    pg = translate_sql_for_postgres(ddl)
    assert "SERIAL PRIMARY KEY" in pg
    assert "BYTEA" in pg
    assert "'why?'" in pg  # 字符串常量中的 ? 绝不能被替换

    q = translate_sql_for_postgres("SELECT * FROM users WHERE username = ? AND note != 'a?b' AND active = ?")
    assert q == "SELECT * FROM users WHERE username = %s AND note != 'a?b' AND active = %s"

    ins = translate_sql_for_postgres("INSERT OR IGNORE INTO agent_skills(name) VALUES (?)")
    assert "ON CONFLICT DO NOTHING" in ins
    assert "%s" in ins


# ---------- 5. Redis 跨进程队列 / SSE / HITL 端到端契约（消除串 Worker） ----------


class _FakeRedis:
    """线程安全的内存 FakeRedis，精确模拟 Redis KV / List(RPUSH/BLPOP/LRANGE) / PubSub / NX Lock。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._kv: dict[str, str] = {}
        self._lists: dict[str, list[str]] = {}
        self._subs: dict[str, list[list[dict[str, Any]]]] = {}

    def ping(self) -> bool:
        return True

    def get(self, key: str) -> str | None:
        with self._lock:
            return self._kv.get(key)

    def set(self, key: str, val: str, nx: bool = False, ex: int | None = None) -> bool:
        with self._lock:
            if nx and key in self._kv:
                return False
            self._kv[key] = str(val)
            return True

    def setex(self, key: str, ttl: int, val: str) -> bool:
        with self._lock:
            self._kv[key] = str(val)
            self._cond.notify_all()
            return True

    def delete(self, key: str) -> int:
        with self._lock:
            removed = 1 if (self._kv.pop(key, None) is not None or self._lists.pop(key, None) is not None) else 0
            return removed

    def exists(self, key: str) -> int:
        with self._lock:
            return 1 if key in self._kv else 0

    def expire(self, key: str, ttl: int) -> bool:
        return True

    def rpush(self, key: str, val: str) -> int:
        with self._lock:
            lst = self._lists.setdefault(key, [])
            lst.append(str(val))
            self._cond.notify_all()
            return len(lst)

    def llen(self, key: str) -> int:
        with self._lock:
            return len(self._lists.get(key, []))

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        with self._lock:
            lst = self._lists.get(key, [])
            if end == -1:
                return list(lst[start:])
            return list(lst[start : end + 1])

    def blpop(self, keys: Any, timeout: int = 1):
        key_list = [keys] if isinstance(keys, str) else list(keys)
        deadline = time.monotonic() + max(0.05, float(timeout))
        with self._cond:
            while True:
                for k in key_list:
                    lst = self._lists.get(k)
                    if lst:
                        return (k, lst.pop(0))
                rem = deadline - time.monotonic()
                if rem <= 0:
                    return None
                self._cond.wait(timeout=min(0.1, rem))

    def publish(self, channel: str, message: str) -> int:
        with self._lock:
            queues = self._subs.get(channel, [])
            for q in queues:
                q.append({"type": "message", "channel": channel, "data": message})
            self._cond.notify_all()
            return len(queues)

    def pubsub(self, ignore_subscribe_messages: bool = True):
        parent = self

        class _Sub:
            def __init__(self) -> None:
                self._q: list[dict[str, Any]] = []
                self._channels: list[str] = []

            def subscribe(self, ch: str) -> None:
                with parent._lock:
                    parent._subs.setdefault(ch, []).append(self._q)
                    self._channels.append(ch)

            def get_message(self, timeout: float = 0.2):
                deadline = time.monotonic() + timeout
                with parent._cond:
                    while not self._q:
                        rem = deadline - time.monotonic()
                        if rem <= 0:
                            return None
                        parent._cond.wait(timeout=min(0.05, rem))
                    return self._q.pop(0)

            def close(self) -> None:
                with parent._lock:
                    for ch in self._channels:
                        lst = parent._subs.get(ch, [])
                        if self._q in lst:
                            lst.remove(self._q)

        return _Sub()


def test_redis_cross_process_job_sse_and_hitl_bus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """验证 API 节点 A 入队 -> 独立 Worker 执行并触发 HITL -> API 节点 B 跨进程读取 SSE 并提交 HITL 确认 -> Worker 恢复完成。"""
    fake_redis = _FakeRedis()
    pred_db = tmp_path / "redis_test.sqlite"

    def _redis_settings() -> Settings:
        return Settings(
            data_source="mock",
            data_dir=tmp_path,
            prediction_db=pred_db,
            redis_url="redis://fake:6379/0",
            job_broker="redis",
            auth_mode="off",
        )

    for target in (
        "app.config.get_settings",
        "app.db.predictions.get_settings",
        "app.db.engine.get_settings",
        "app.core.agent.jobs.get_settings",
        "app.core.redis_bus.get_settings",
    ):
        monkeypatch.setattr(target, _redis_settings)
    monkeypatch.setattr(redis_bus, "get_redis", lambda: fake_redis)
    copilot_store._COPILOT_INIT_PATHS.clear()

    # 1) API 节点 A 投递任务到 Redis 队列（不占用本地 _JOBS）
    queued = jobs_mod.start_job({"scenario": "led", "task": "跨进程测试", "owner_user_id": "u1"})
    job_id = queued["job_id"]
    assert queued["status"] == "queued"
    assert jobs_mod.get_job_obj(job_id) is None  # 证明本地内存无此对象，完全靠 Redis

    # 2) 独立 Worker 线程从 Redis 取出任务，先触发一次 HITL 挂起，拿到人工反馈后再完成
    def _fake_run_analysis(**kwargs):
        hitl = kwargs["hitl_cb"]
        ans = hitl({"id": "int-1", "kind": "clarification", "title": "请确认范围", "question": "要查哪个机台？"})
        return {
            "response_type": "chat",
            "agent_mode": "llm_tool_calling",
            "reply": f"已按你确认的「{ans.get('text')}」完成分析",
            "tool_calls": [],
            "tool_names": [],
            "steps": 1,
        }

    monkeypatch.setattr(jobs_mod, "run_analysis", _fake_run_analysis)

    def _worker_thread():
        item = redis_bus.dequeue_job(timeout_sec=2)
        assert item and item["job_id"] == job_id
        jobs_mod.execute_redis_job(item["job_id"], item["request"])

    t = threading.Thread(target=_worker_thread, daemon=True)
    t.start()

    # 3) API 节点 B 跨进程读取 SSE 流，收到 hitl_request 后提交 respond_job
    seq = 0
    saw_hitl = False
    saw_done = False
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline and not saw_done:
        evs, finished = jobs_mod.wait_job_events(job_id, after_seq=seq, timeout=1.0)
        for ev in evs:
            seq = ev["seq"]
            if ev["type"] == "hitl_request":
                saw_hitl = True
                snap, err = jobs_mod.respond_job(job_id, {"interaction_id": "int-1", "decision": "reply", "text": "WB-01"})
                assert err is None and snap is not None
            elif ev["type"] == "done":
                saw_done = True
        if finished:
            break

    t.join(timeout=3.0)
    assert saw_hitl is True
    assert saw_done is True
    final_state = jobs_mod.get_job(job_id)
    assert final_state is not None
    assert final_state["status"] == "completed"
    assert "WB-01" in final_state["result"]["reply"]

    # 验证分布式锁防重
    tok1 = redis_bus.acquire_lock("sched_fire:task1", ttl_sec=30)
    tok2 = redis_bus.acquire_lock("sched_fire:task1", ttl_sec=30)
    assert tok1 is not None
    assert tok2 is None
