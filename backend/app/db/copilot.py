"""会话、定时任务与风险事件的独立库表，不写 MOM。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.db.engine import add_missing_columns as _engine_add_cols
from app.db.engine import db_identity as _engine_db_id
from app.db.predictions import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    scenario TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conv_updated ON conversations(updated_at DESC);

CREATE TABLE IF NOT EXISTS conversation_messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    text TEXT,
    job_id TEXT,
    analysis_id INTEGER,
    status TEXT,
    error TEXT,
    result_json TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON conversation_messages(conversation_id, created_at);

CREATE TABLE IF NOT EXISTS scheduled_tasks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    scenario TEXT NOT NULL,
    instruction TEXT NOT NULL,
    start_time TEXT,
    end_time TEXT,
    window_spec TEXT,
    frequency TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    conversation_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_run_at TEXT,
    last_run_status TEXT,
    run_time TEXT,
    weekdays TEXT,
    interval_hours INTEGER,
    timezone TEXT,
    notify_policy TEXT,
    webhook_url TEXT,
    ml_radar_trigger INTEGER NOT NULL DEFAULT 0,
    ml_min_risk_score REAL NOT NULL DEFAULT 55.0
);
CREATE INDEX IF NOT EXISTS idx_sched_enabled ON scheduled_tasks(enabled, updated_at DESC);

CREATE TABLE IF NOT EXISTS scheduled_task_runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    job_id TEXT,
    analysis_id INTEGER,
    error TEXT,
    summary TEXT,
    trigger TEXT,
    window_start TEXT,
    window_end TEXT,
    duration_ms INTEGER,
    conversation_id TEXT,
    risk_result TEXT,
    new_risk_count INTEGER,
    worsened_count INTEGER,
    report_json TEXT,
    logs_json TEXT,
    FOREIGN KEY(task_id) REFERENCES scheduled_tasks(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_run_task ON scheduled_task_runs(task_id, started_at DESC);

CREATE TABLE IF NOT EXISTS risk_events (
    id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL UNIQUE,
    scenario TEXT,
    title TEXT,
    object TEXT,
    kind TEXT,
    severity TEXT,
    status TEXT NOT NULL,
    evidence TEXT,
    evidence_source TEXT,
    check_item TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    occurrence_count INTEGER NOT NULL DEFAULT 1,
    analysis_id INTEGER,
    conversation_id TEXT,
    details_json TEXT,
    schedule_task_id TEXT,
    schedule_run_id TEXT,
    last_relation TEXT
);
CREATE INDEX IF NOT EXISTS idx_risk_status ON risk_events(status, last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_risk_fp ON risk_events(fingerprint);

CREATE TABLE IF NOT EXISTS agent_memories (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL DEFAULT 'preference',
    scenario TEXT NOT NULL DEFAULT 'general',
    content TEXT NOT NULL,
    keywords TEXT,
    source TEXT NOT NULL DEFAULT 'agent',
    source_conversation_id TEXT,
    embedding BLOB,
    enabled INTEGER NOT NULL DEFAULT 1,
    expires_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_used_at TEXT,
    use_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_mem_scope ON agent_memories(enabled, scenario, category, updated_at DESC);

CREATE TABLE IF NOT EXISTS agent_skills (
    name TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    scenario TEXT NOT NULL DEFAULT 'general',
    triggers_json TEXT,
    recommended_tools_json TEXT,
    version TEXT NOT NULL DEFAULT '1.0.0',
    source TEXT NOT NULL DEFAULT 'created',
    source_ref TEXT,
    file_path TEXT,
    content_md TEXT NOT NULL,
    body TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    scripts_authorized INTEGER NOT NULL DEFAULT 0,
    authorized_scripts_json TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    last_used_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_skill_scope ON agent_skills(enabled, scenario, updated_at DESC);

CREATE TABLE IF NOT EXISTS agent_traces (
    id TEXT PRIMARY KEY,
    conversation_id TEXT,
    job_id TEXT,
    scenario TEXT,
    intent_mode TEXT,
    agent_mode TEXT,
    response_type TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    steps INTEGER NOT NULL DEFAULT 0,
    tool_names_json TEXT,
    prompt_tokens_est INTEGER NOT NULL DEFAULT 0,
    output_tokens_est INTEGER NOT NULL DEFAULT 0,
    context_compacted INTEGER NOT NULL DEFAULT 0,
    recalled_memory_count INTEGER NOT NULL DEFAULT 0,
    used_skills_json TEXT,
    degraded INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trace_created ON agent_traces(created_at DESC);

CREATE TABLE IF NOT EXISTS ml_feedback (
    id TEXT PRIMARY KEY,
    equip_id TEXT NOT NULL,
    check_item TEXT NOT NULL,
    part_model TEXT,
    verdict TEXT NOT NULL,
    note TEXT,
    risk_score REAL,
    pred_fmin_p15 REAL,
    spec_low REAL,
    memory_id TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ml_fb_equip ON ml_feedback(equip_id, check_item, created_at DESC);

CREATE TABLE IF NOT EXISTS ml_training_runs (
    id TEXT PRIMARY KEY,
    model_version TEXT NOT NULL,
    trigger TEXT NOT NULL DEFAULT 'manual',
    valid_record_count INTEGER NOT NULL DEFAULT 0,
    time_start TEXT,
    time_end TEXT,
    metrics_json TEXT,
    status TEXT NOT NULL DEFAULT 'succeeded',
    error TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ml_train_created ON ml_training_runs(created_at DESC);

CREATE TABLE IF NOT EXISTS ml_retrain_config (
    id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 0,
    frequency TEXT NOT NULL DEFAULT 'weekly',
    weekday TEXT NOT NULL DEFAULT 'sun',
    run_time TEXT NOT NULL DEFAULT '03:00',
    pages_per_process INTEGER NOT NULL DEFAULT 35,
    updated_by TEXT,
    updated_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_TASK_MIGRATIONS = [
    ("run_time", "TEXT"),
    ("weekdays", "TEXT"),
    ("interval_hours", "INTEGER"),
    ("timezone", "TEXT"),
    ("notify_policy", "TEXT"),
    ("webhook_url", "TEXT"),
    ("created_by", "TEXT"),
    ("ml_radar_trigger", "INTEGER NOT NULL DEFAULT 0"),
    ("ml_min_risk_score", "REAL NOT NULL DEFAULT 55.0"),
]
_RUN_MIGRATIONS = [
    ("trigger", "TEXT"),
    ("window_start", "TEXT"),
    ("window_end", "TEXT"),
    ("duration_ms", "INTEGER"),
    ("conversation_id", "TEXT"),
    ("risk_result", "TEXT"),
    ("new_risk_count", "INTEGER"),
    ("worsened_count", "INTEGER"),
    ("report_json", "TEXT"),
    ("logs_json", "TEXT"),
]
_RISK_MIGRATIONS = [
    ("schedule_task_id", "TEXT"),
    ("schedule_run_id", "TEXT"),
    ("last_relation", "TEXT"),
    ("updated_by", "TEXT"),
]
_CONV_MIGRATIONS = [
    ("client_request_id", "TEXT"),
    ("summary", "TEXT"),
    ("summary_upto_message_id", "TEXT"),
    ("summary_updated_at", "TEXT"),
    ("owner_user_id", "TEXT"),
]
_SKILL_MIGRATIONS = [
    ("scripts_authorized", "INTEGER NOT NULL DEFAULT 0"),
    ("authorized_scripts_json", "TEXT"),
    ("created_by", "TEXT"),
]
_MEMORY_MIGRATIONS = [
    ("scope", "TEXT NOT NULL DEFAULT 'team'"),
    ("owner_user_id", "TEXT"),
    ("created_by", "TEXT"),
]
_TRACE_MIGRATIONS = [
    ("user_id", "TEXT"),
    ("username", "TEXT"),
]


def _migrate(conn: Any) -> None:
    _engine_add_cols(conn, "scheduled_tasks", _TASK_MIGRATIONS)
    _engine_add_cols(conn, "scheduled_task_runs", _RUN_MIGRATIONS)
    _engine_add_cols(conn, "risk_events", _RISK_MIGRATIONS)
    _engine_add_cols(conn, "conversations", _CONV_MIGRATIONS)
    _engine_add_cols(conn, "agent_skills", _SKILL_MIGRATIONS)
    _engine_add_cols(conn, "agent_memories", _MEMORY_MIGRATIONS)
    _engine_add_cols(conn, "agent_traces", _TRACE_MIGRATIONS)
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_conv_client_req ON conversations(client_request_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_conv_owner ON conversations(owner_user_id, updated_at DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mem_owner ON agent_memories(scope, owner_user_id)")
    if getattr(conn, "dialect", "sqlite") == "postgres":
        conn.commit()


_COPILOT_INIT_PATHS: set[str] = set()
_COPILOT_INIT_LOCK = __import__("threading").Lock()


def _ensure(conn: Any) -> None:
    if getattr(conn, "dialect", "sqlite") == "sqlite":
        conn.execute("PRAGMA foreign_keys = ON")
    key = _engine_db_id(conn)
    if key in _COPILOT_INIT_PATHS:
        return
    with _COPILOT_INIT_LOCK:
        if key not in _COPILOT_INIT_PATHS:
            conn.executescript(SCHEMA)
            _migrate(conn)
            _COPILOT_INIT_PATHS.add(key)


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


# ---------- conversations ----------

def create_conversation(
    *,
    title: str = "新的分析",
    scenario: str = "led",
    thread_id: str | None = None,
    client_request_id: str | None = None,
    owner_user_id: str | None = None,
) -> dict[str, Any]:
    now = _now()
    conn = connect()
    try:
        _ensure(conn)
        if client_request_id:
            row = conn.execute(
                "SELECT * FROM conversations WHERE client_request_id = ?",
                (client_request_id,),
            ).fetchone()
            if row:
                return dict(row)
        item = {
            "id": uuid.uuid4().hex,
            "thread_id": thread_id or uuid.uuid4().hex,
            "title": (title or "新的分析").strip() or "新的分析",
            "scenario": scenario or "led",
            "created_at": now,
            "updated_at": now,
            "client_request_id": client_request_id,
            "owner_user_id": owner_user_id,
        }
        try:
            conn.execute(
                "INSERT INTO conversations(id, thread_id, title, scenario, created_at, updated_at, client_request_id, owner_user_id) VALUES (?,?,?,?,?,?,?,?)",
                (
                    item["id"],
                    item["thread_id"],
                    item["title"],
                    item["scenario"],
                    item["created_at"],
                    item["updated_at"],
                    client_request_id,
                    owner_user_id,
                ),
            )
            conn.commit()
            return item
        except Exception as exc:
            if "unique" not in str(exc).lower() and not isinstance(exc, sqlite3.IntegrityError):
                raise
            conn.rollback()
            if client_request_id:
                row = conn.execute(
                    "SELECT * FROM conversations WHERE client_request_id = ?",
                    (client_request_id,),
                ).fetchone()
                if row:
                    return dict(row)
            raise
    finally:
        conn.close()


def get_conversation(conversation_id: str) -> dict[str, Any] | None:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        data = _row(row)
        if not data:
            return None
        data["messages"] = list_messages(conversation_id, conn=conn)
        return data
    finally:
        conn.close()


def get_conversation_by_thread(thread_id: str) -> dict[str, Any] | None:
    conn = connect()
    try:
        _ensure(conn)
        return _row(conn.execute("SELECT * FROM conversations WHERE thread_id = ?", (thread_id,)).fetchone())
    finally:
        conn.close()


def list_conversations(limit: int = 50, *, owner_user_id: str | None = None) -> list[dict[str, Any]]:
    conn = connect()
    try:
        _ensure(conn)
        if owner_user_id:
            rows = conn.execute(
                """SELECT c.*,
                          (SELECT text FROM conversation_messages WHERE conversation_id = c.id AND role = 'user' ORDER BY created_at DESC LIMIT 1) AS last_user_text,
                          (SELECT COUNT(*) FROM conversation_messages WHERE conversation_id = c.id) AS message_count
                   FROM conversations c
                   WHERE c.owner_user_id = ?
                   ORDER BY c.updated_at DESC
                   LIMIT ?""",
                (owner_user_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT c.*,
                          (SELECT text FROM conversation_messages WHERE conversation_id = c.id AND role = 'user' ORDER BY created_at DESC LIMIT 1) AS last_user_text,
                          (SELECT COUNT(*) FROM conversation_messages WHERE conversation_id = c.id) AS message_count
                   FROM conversations c
                   ORDER BY c.updated_at DESC
                   LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def rename_conversation(conversation_id: str, title: str) -> dict[str, Any] | None:
    title = (title or "").strip()
    if not title:
        return get_conversation(conversation_id)
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (title, _now(), conversation_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        return _row(row)
    finally:
        conn.close()


def touch_conversation(conversation_id: str, *, title: str | None = None, scenario: str | None = None) -> None:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        if not row:
            return
        new_title = title if title else row["title"]
        new_scene = scenario if scenario else row["scenario"]
        conn.execute(
            "UPDATE conversations SET title = ?, scenario = ?, updated_at = ? WHERE id = ?",
            (new_title, new_scene, _now(), conversation_id),
        )
        conn.commit()
    finally:
        conn.close()


def delete_conversation(conversation_id: str) -> bool:
    conn = connect()
    try:
        _ensure(conn)
        cur = conn.execute("DELETE FROM conversation_messages WHERE conversation_id = ?", (conversation_id,))
        cur2 = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        conn.commit()
        return cur2.rowcount > 0 or cur.rowcount > 0
    finally:
        conn.close()


def list_messages(conversation_id: str, *, conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    own = conn is None
    if own:
        conn = connect()
        _ensure(conn)
    try:
        rows = conn.execute(
            "SELECT * FROM conversation_messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC",
            (conversation_id,),
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            if item.get("result_json"):
                try:
                    item["result"] = json.loads(item["result_json"])
                except json.JSONDecodeError:
                    item["result"] = None
            else:
                item["result"] = None
            item.pop("result_json", None)
            items.append(item)
        return items
    finally:
        if own and conn is not None:
            conn.close()


def add_message(
    conversation_id: str,
    *,
    role: str,
    text: str = "",
    job_id: str | None = None,
    analysis_id: int | None = None,
    status: str | None = None,
    error: str | None = None,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = _now()
    item = {
        "id": uuid.uuid4().hex,
        "conversation_id": conversation_id,
        "role": role,
        "text": text or "",
        "job_id": job_id,
        "analysis_id": analysis_id,
        "status": status,
        "error": error,
        "created_at": now,
    }
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            """INSERT INTO conversation_messages(id, conversation_id, role, text, job_id, analysis_id, status, error, result_json, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                item["id"],
                conversation_id,
                role,
                item["text"],
                job_id,
                analysis_id,
                status,
                error,
                json.dumps(result, ensure_ascii=False, default=str) if result is not None else None,
                now,
            ),
        )
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
        conn.commit()
        item["result"] = result
        return item
    finally:
        conn.close()


def update_message(message_id: str, **fields: Any) -> None:
    allowed = {"text", "job_id", "analysis_id", "status", "error", "result"}
    values = {k: v for k, v in fields.items() if k in allowed}
    if not values:
        return
    if "result" in values:
        result = values.pop("result")
        values["result_json"] = json.dumps(result, ensure_ascii=False, default=str) if result is not None else None
    conn = connect()
    try:
        _ensure(conn)
        sets = ", ".join(f"{k} = ?" for k in values)
        conn.execute(f"UPDATE conversation_messages SET {sets} WHERE id = ?", [*values.values(), message_id])
        conn.commit()
    finally:
        conn.close()


# ---------- scheduled tasks ----------

def _task_defaults(payload: dict[str, Any]) -> dict[str, Any]:
    import json

    weekdays = payload.get("weekdays")
    if isinstance(weekdays, (list, tuple)):
        weekdays = json.dumps(list(weekdays), ensure_ascii=False)
    interval = payload.get("interval_hours")
    try:
        interval = int(interval) if interval is not None else None
    except (TypeError, ValueError):
        interval = None
    return {
        "name": (payload.get("name") or "质量巡检").strip() or "质量巡检",
        "scenario": payload.get("scenario") or "led",
        "instruction": (payload.get("instruction") or payload.get("task") or "识别潜在质量风险").strip(),
        "start_time": payload.get("start_time"),
        "end_time": payload.get("end_time"),
        "window_spec": payload.get("window_spec") or payload.get("window") or "7d",
        "frequency": payload.get("frequency") or "daily",
        "enabled": 1 if payload.get("enabled", True) else 0,
        "conversation_id": payload.get("conversation_id"),
        "run_time": payload.get("run_time") or "08:00",
        "weekdays": weekdays,
        "interval_hours": interval,
        "timezone": payload.get("timezone") or "Asia/Shanghai",
        "notify_policy": payload.get("notify_policy") or "new_or_worsened",
        "webhook_url": (payload.get("webhook_url") or "").strip() or None,
        "created_by": payload.get("created_by"),
        "ml_radar_trigger": 1 if payload.get("ml_radar_trigger") else 0,
        "ml_min_risk_score": float(payload.get("ml_min_risk_score") or 55.0),
    }


def create_scheduled_task(payload: dict[str, Any]) -> dict[str, Any]:
    now = _now()
    item = {
        "id": uuid.uuid4().hex,
        **_task_defaults(payload),
        "created_at": now,
        "updated_at": now,
        "last_run_at": None,
        "last_run_status": None,
    }
    conn = connect()
    try:
        _ensure(conn)
        cols = (
            "id", "name", "scenario", "instruction", "start_time", "end_time", "window_spec",
            "frequency", "enabled", "conversation_id", "created_at", "updated_at", "last_run_at",
            "last_run_status", "run_time", "weekdays", "interval_hours", "timezone", "notify_policy", "webhook_url", "created_by",
            "ml_radar_trigger", "ml_min_risk_score",
        )
        placeholders = ",".join("?" * len(cols))
        conn.execute(
            f"INSERT INTO scheduled_tasks({', '.join(cols)}) VALUES ({placeholders})",
            tuple(item.get(k) for k in cols),
        )
        conn.commit()
        return get_scheduled_task(item["id"]) or item
    finally:
        conn.close()


def get_scheduled_task(task_id: str) -> dict[str, Any] | None:
    conn = connect()
    try:
        _ensure(conn)
        return _row(conn.execute("SELECT * FROM scheduled_tasks WHERE id = ?", (task_id,)).fetchone())
    finally:
        conn.close()


def list_scheduled_tasks() -> list[dict[str, Any]]:
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute("SELECT * FROM scheduled_tasks ORDER BY updated_at DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_scheduled_task(task_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    import json

    allowed = {
        "name", "scenario", "instruction", "start_time", "end_time",
        "window_spec", "frequency", "enabled", "conversation_id",
        "last_run_at", "last_run_status",
        "run_time", "weekdays", "interval_hours", "timezone", "notify_policy", "webhook_url",
        "ml_radar_trigger", "ml_min_risk_score",
    }
    values: dict[str, Any] = {}
    for key in allowed:
        if key in payload:
            values[key] = payload[key]
    if "webhook_url" in values:
        values["webhook_url"] = (str(values["webhook_url"] or "").strip()) or None
    if "enabled" in values:
        values["enabled"] = 1 if values["enabled"] else 0
    if "ml_radar_trigger" in values:
        values["ml_radar_trigger"] = 1 if values["ml_radar_trigger"] else 0
    if "ml_min_risk_score" in values and values["ml_min_risk_score"] is not None:
        values["ml_min_risk_score"] = max(20.0, min(95.0, float(values["ml_min_risk_score"])))
    if "weekdays" in values and isinstance(values["weekdays"], (list, tuple)):
        values["weekdays"] = json.dumps(list(values["weekdays"]), ensure_ascii=False)
    if not values:
        return get_scheduled_task(task_id)
    values["updated_at"] = _now()
    conn = connect()
    try:
        _ensure(conn)
        sets = ", ".join(f"{k} = ?" for k in values)
        conn.execute(f"UPDATE scheduled_tasks SET {sets} WHERE id = ?", [*values.values(), task_id])
        conn.commit()
        return _row(conn.execute("SELECT * FROM scheduled_tasks WHERE id = ?", (task_id,)).fetchone())
    finally:
        conn.close()


def delete_scheduled_task(task_id: str) -> bool:
    conn = connect()
    try:
        _ensure(conn)
        conn.execute("DELETE FROM scheduled_task_runs WHERE task_id = ?", (task_id,))
        cur = conn.execute("DELETE FROM scheduled_tasks WHERE id = ?", (task_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def add_task_run(
    task_id: str,
    *,
    status: str = "running",
    job_id: str | None = None,
    trigger: str = "schedule",
    window_start: str | None = None,
    window_end: str | None = None,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    now = _now()
    item = {
        "id": uuid.uuid4().hex,
        "task_id": task_id,
        "started_at": now,
        "finished_at": None,
        "status": status,
        "job_id": job_id,
        "analysis_id": None,
        "error": None,
        "summary": None,
        "trigger": trigger,
        "window_start": window_start,
        "window_end": window_end,
        "duration_ms": None,
        "conversation_id": conversation_id,
        "risk_result": None,
        "new_risk_count": None,
        "worsened_count": None,
        "report_json": None,
        "logs_json": None,
    }
    conn = connect()
    try:
        _ensure(conn)
        cols = (
            "id", "task_id", "started_at", "finished_at", "status", "job_id", "analysis_id",
            "error", "summary", "trigger", "window_start", "window_end", "duration_ms",
            "conversation_id", "risk_result", "new_risk_count", "worsened_count", "report_json",
            "logs_json",
        )
        placeholders = ",".join("?" * len(cols))
        conn.execute(
            f"INSERT INTO scheduled_task_runs({', '.join(cols)}) VALUES ({placeholders})",
            tuple(item.get(k) for k in cols),
        )
        conn.execute(
            "UPDATE scheduled_tasks SET last_run_at = ?, last_run_status = ?, updated_at = ? WHERE id = ?",
            (now, status, now, task_id),
        )
        conn.commit()
        return item
    finally:
        conn.close()


_TERMINAL_RUN = {"succeeded", "completed", "failed", "cancelled", "canceled"}


def finish_task_run(
    run_id: str,
    *,
    status: str,
    job_id: str | None = None,
    analysis_id: int | None = None,
    error: str | None = None,
    summary: str | None = None,
    risk_result: str | None = None,
    new_risk_count: int | None = None,
    worsened_count: int | None = None,
    report: dict[str, Any] | None = None,
    logs: Any | None = None,
    conversation_id: str | None = None,
    duration_ms: int | None = None,
) -> dict[str, Any] | None:
    now = _now()
    terminal = status in _TERMINAL_RUN
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM scheduled_task_runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            return None
        finished_at = now if terminal else row["finished_at"]
        report_json = json.dumps(report, ensure_ascii=False, default=str) if report is not None else None
        logs_json = json.dumps(logs, ensure_ascii=False, default=str) if logs is not None else None
        elapsed = duration_ms
        if terminal and elapsed is None:
            from app.core.schedule_policy import duration_ms as _duration_ms
            elapsed = _duration_ms(row["started_at"], finished_at)
        conn.execute(
            """UPDATE scheduled_task_runs
               SET finished_at = CASE WHEN ? THEN ? ELSE finished_at END,
                   status = ?,
                   job_id = COALESCE(?, job_id),
                   analysis_id = COALESCE(?, analysis_id),
                   error = COALESCE(?, error),
                   summary = COALESCE(?, summary),
                   risk_result = COALESCE(?, risk_result),
                   new_risk_count = COALESCE(?, new_risk_count),
                   worsened_count = COALESCE(?, worsened_count),
                   report_json = COALESCE(?, report_json),
                   logs_json = COALESCE(?, logs_json),
                   conversation_id = COALESCE(?, conversation_id),
                   duration_ms = COALESCE(?, duration_ms)
               WHERE id = ?""",
            (
                1 if terminal else 0,
                finished_at,
                status,
                job_id,
                analysis_id,
                error,
                summary,
                risk_result,
                new_risk_count,
                worsened_count,
                report_json,
                logs_json,
                conversation_id,
                elapsed,
                run_id,
            ),
        )
        conn.execute(
            "UPDATE scheduled_tasks SET last_run_at = ?, last_run_status = ?, updated_at = ? WHERE id = ?",
            (row["started_at"] if not terminal else finished_at, status, now, row["task_id"]),
        )
        conn.commit()
        return get_task_run(run_id)
    finally:
        conn.close()


def get_task_run(run_id: str, *, include_report: bool = True) -> dict[str, Any] | None:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM scheduled_task_runs WHERE id = ?", (run_id,)).fetchone()
        return _public_run(dict(row), include_report=include_report) if row else None
    finally:
        conn.close()


def list_task_runs(task_id: str, limit: int = 50, *, include_report: bool = False) -> list[dict[str, Any]]:
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT * FROM scheduled_task_runs WHERE task_id = ? ORDER BY started_at DESC LIMIT ?",
            (task_id, limit),
        ).fetchall()
        return [_public_run(dict(r), include_report=include_report) for r in rows]
    finally:
        conn.close()


def has_running_run(task_id: str) -> dict[str, Any] | None:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute(
            """SELECT * FROM scheduled_task_runs
               WHERE task_id = ? AND status IN ('pending', 'queued', 'running')
               ORDER BY started_at DESC LIMIT 1""",
            (task_id,),
        ).fetchone()
        return _public_run(dict(row), include_report=False) if row else None
    finally:
        conn.close()


def mark_stale_runs(*, error: str = "服务重启，本次执行已中断。") -> int:
    conn = connect()
    try:
        _ensure(conn)
        now = _now()
        cur = conn.execute(
            """UPDATE scheduled_task_runs
               SET status = 'failed', finished_at = COALESCE(finished_at, ?), error = COALESCE(error, ?)
               WHERE status IN ('pending', 'queued', 'running')""",
            (now, error),
        )
        rows = conn.execute(
            "SELECT task_id, MAX(started_at) AS started_at FROM scheduled_task_runs GROUP BY task_id"
        ).fetchall()
        for row in rows:
            latest = conn.execute(
                "SELECT status, finished_at, started_at FROM scheduled_task_runs WHERE task_id = ? ORDER BY started_at DESC LIMIT 1",
                (row["task_id"],),
            ).fetchone()
            if latest:
                conn.execute(
                    "UPDATE scheduled_tasks SET last_run_status = ?, last_run_at = COALESCE(?, last_run_at), updated_at = ? WHERE id = ?",
                    (latest["status"], latest["finished_at"] or latest["started_at"], now, row["task_id"]),
                )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def schedule_overview() -> dict[str, Any]:
    from datetime import datetime, timedelta
    from app.timeutil import SHANGHAI, to_utc_z

    now = datetime.now(SHANGHAI)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today_start + timedelta(days=1)
    start_z, end_z = to_utc_z(today_start), to_utc_z(tomorrow)
    conn = connect()
    try:
        _ensure(conn)
        enabled = conn.execute("SELECT COUNT(*) AS n FROM scheduled_tasks WHERE enabled = 1").fetchone()["n"]
        today_runs = conn.execute(
            "SELECT COUNT(*) AS n FROM scheduled_task_runs WHERE started_at >= ? AND started_at < ?",
            (start_z, end_z),
        ).fetchone()["n"]
        open_risks = conn.execute(
            "SELECT COUNT(*) AS n FROM risk_events WHERE status IN ('pending', 'tracking')"
        ).fetchone()["n"]
        failed_runs = conn.execute(
            "SELECT COUNT(*) AS n FROM scheduled_task_runs WHERE status IN ('failed', 'error') AND started_at >= ? AND started_at < ?",
            (start_z, end_z),
        ).fetchone()["n"]
        return {
            "enabled_task_count": int(enabled),
            "today_run_count": int(today_runs),
            "failed_run_count": int(failed_runs),
            "open_risk_count": int(open_risks),
        }
    finally:
        conn.close()


def _public_run(row: dict[str, Any], *, include_report: bool = False) -> dict[str, Any]:
    from app.core.schedule_policy import (
        canonicalize_run_status,
        duration_ms,
        format_duration,
        humanize_error,
        risk_result_label,
        run_status_label,
        to_shanghai_iso,
        trigger_label,
        window_label,
    )
    from app.timeutil import to_shanghai_iso as _sh

    data = dict(row)
    report = None
    if data.get("report_json"):
        try:
            report = json.loads(data["report_json"])
        except json.JSONDecodeError:
            report = None
    logs = None
    if data.get("logs_json"):
        try:
            logs = json.loads(data["logs_json"])
        except json.JSONDecodeError:
            logs = data["logs_json"]
    data.pop("report_json", None)
    data.pop("logs_json", None)
    status = canonicalize_run_status(data.get("status"))
    data["status"] = status
    data["status_label"] = run_status_label(status)
    data["trigger_label"] = trigger_label(data.get("trigger"))
    data["risk_result_label"] = risk_result_label(data.get("risk_result")) if data.get("risk_result") else None
    data["started_at_shanghai"] = _sh(data.get("started_at"))
    data["finished_at_shanghai"] = _sh(data.get("finished_at"))
    elapsed = data.get("duration_ms")
    if elapsed is None:
        elapsed = duration_ms(data.get("started_at"), data.get("finished_at"))
        data["duration_ms"] = elapsed
    data["duration_label"] = format_duration(elapsed)
    data["error_label"] = humanize_error(data.get("error"))
    start, end = data.get("window_start"), data.get("window_end")
    if start and end:
        data["window_label"] = f"{_sh(start) or start} 至 {_sh(end) or end}"
    else:
        data["window_label"] = None
    data["has_report"] = bool(report) or bool(data.get("analysis_id"))
    if include_report:
        data["report"] = report
        data["logs"] = logs
    if isinstance(logs, dict) and logs.get("webhook_delivery"):
        data["webhook_delivery"] = logs.get("webhook_delivery")
    data["new_risk_count"] = int(data["new_risk_count"] or 0) if data.get("new_risk_count") is not None else None
    data["worsened_count"] = int(data["worsened_count"] or 0) if data.get("worsened_count") is not None else None
    return data


def list_task_risks(task_id: str, *, conversation_id: str | None = None) -> list[dict[str, Any]]:
    conn = connect()
    try:
        _ensure(conn)
        if conversation_id:
            rows = conn.execute(
                """SELECT * FROM risk_events
                   WHERE schedule_task_id = ? OR conversation_id = ?
                   ORDER BY last_seen_at DESC""",
                (task_id, conversation_id),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM risk_events WHERE schedule_task_id = ? ORDER BY last_seen_at DESC",
                (task_id,),
            ).fetchall()
        return [_public_risk(dict(r)) for r in rows]
    finally:
        conn.close()


# ---------- risk events ----------

_STATUS_MAP = {
    "待确认": "pending",
    "跟踪中": "tracking",
    "已关闭": "closed",
    "pending": "pending",
    "tracking": "tracking",
    "closed": "closed",
}
_STATUS_LABEL = {"pending": "待确认", "tracking": "跟踪中", "closed": "已关闭"}


_RISK_TYPE_LABEL = {
    "outlier": "测量值离群",
    "near_spec_limit": "接近规格限值",
    "near_spec_limit_share": "接近规格限值的样本占比偏高",
    "yield_decline": "合格率下降",
}

_SCENARIO_LABEL = {"led": "LED 封装", "smt": "SMT 演示"}


def legacy_risk_fingerprint(item: dict[str, Any]) -> str:
    parts = [
        str(item.get("scenario") or "").strip().lower(),
        str(item.get("object") or "").strip(),
        str(item.get("title") or "").strip(),
        str(item.get("kind") or "").strip(),
        str(item.get("check_item") or item.get("risk_type") or "").strip(),
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def risk_fingerprint(item: dict[str, Any]) -> str:
    details = item.get("details") if isinstance(item.get("details"), dict) else {}
    rule = str(item.get("risk_type") or item.get("rule") or details.get("risk_type") or details.get("rule") or "").strip()
    source = str(item.get("evidence_source") or item.get("data_source") or details.get("source") or "").strip()
    check_item = str(item.get("check_item") or "").strip()
    spec = "|".join(
        [
            str(details.get("spec_lower") or item.get("spec_lower") or ""),
            str(details.get("spec_upper") or item.get("spec_upper") or ""),
            str(details.get("unit") or item.get("unit") or ""),
        ]
    )
    parts = [
        str(item.get("scenario") or "").strip().lower(),
        source,
        str(item.get("object") or "").strip(),
        check_item,
        rule,
        spec,
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _public_risk(row: dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    if data.get("details_json"):
        try:
            data["details"] = json.loads(data["details_json"])
        except json.JSONDecodeError:
            data["details"] = None
    else:
        data["details"] = None
    data.pop("details_json", None)
    data["status_label"] = _STATUS_LABEL.get(data.get("status") or "", data.get("status"))
    relation = data.get("last_relation") or ""
    if data.get("status") == "closed":
        data["relation"] = "closed"
        data["relation_label"] = "已关闭"
    elif relation == "worsened":
        data["relation"] = "worsened"
        data["relation_label"] = "风险恶化"
    elif relation == "new" or int(data.get("occurrence_count") or 1) <= 1:
        data["relation"] = "new"
        data["relation_label"] = "新增风险"
    else:
        data["relation"] = "continuing"
        data["relation_label"] = "持续风险"
    risk_type = data.get("risk_type") or (data.get("details") or {}).get("risk_type") if isinstance(data.get("details"), dict) else data.get("risk_type")
    if not risk_type and isinstance(data.get("details"), dict):
        risk_type = data["details"].get("risk_type")
    data["risk_type"] = risk_type
    data["rule_label"] = _RISK_TYPE_LABEL.get(str(risk_type or ""), None) or data.get("check_item") or risk_type
    data["scenario_label"] = _SCENARIO_LABEL.get(str(data.get("scenario") or ""), data.get("scenario") or "—")
    data["severity_label"] = {"high": "高", "medium": "中", "low": "低"}.get(str(data.get("severity") or ""), data.get("severity") or "—")
    if data.get("object") and data.get("object") == data.get("title"):
        data["object_display"] = "—"
    else:
        data["object_display"] = data.get("object") or "—"
    return data


def _risk_filters(
    *,
    status: str | None = None,
    schedule_task_id: str | None = None,
    conversation_id: str | None = None,
    severity: str | None = None,
    scenario: str | None = None,
    evidence_source: str | None = None,
    keyword: str | None = None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    args: list[Any] = []
    if status:
        clauses.append("status = ?")
        args.append(_STATUS_MAP.get(status, status))
    if schedule_task_id and conversation_id:
        clauses.append("(schedule_task_id = ? OR conversation_id = ?)")
        args.extend([schedule_task_id, conversation_id])
    elif schedule_task_id:
        clauses.append("schedule_task_id = ?")
        args.append(schedule_task_id)
    elif conversation_id:
        clauses.append("conversation_id = ?")
        args.append(conversation_id)
    if severity:
        clauses.append("severity = ?")
        args.append(severity)
    if scenario:
        clauses.append("scenario = ?")
        args.append(scenario)
    if evidence_source:
        clauses.append("evidence_source LIKE ?")
        args.append(f"%{evidence_source}%")
    if keyword:
        clauses.append("(title LIKE ? OR object LIKE ? OR check_item LIKE ? OR evidence LIKE ?)")
        like = f"%{keyword}%"
        args.extend([like, like, like, like])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, args


def list_risk_events(
    status: str | None = None,
    limit: int = 100,
    *,
    schedule_task_id: str | None = None,
    conversation_id: str | None = None,
    severity: str | None = None,
    scenario: str | None = None,
    evidence_source: str | None = None,
    keyword: str | None = None,
    page: int | None = None,
    page_size: int = 20,
) -> list[dict[str, Any]] | dict[str, Any]:
    conn = connect()
    try:
        _ensure(conn)
        where, args = _risk_filters(
            status=status,
            schedule_task_id=schedule_task_id,
            conversation_id=conversation_id,
            severity=severity,
            scenario=scenario,
            evidence_source=evidence_source,
            keyword=keyword,
        )
        if page is not None:
            total = conn.execute(f"SELECT COUNT(*) AS n FROM risk_events {where}", args).fetchone()["n"]
            size = max(1, min(int(page_size or 20), 100))
            pg = max(1, int(page or 1))
            rows = conn.execute(
                f"SELECT * FROM risk_events {where} ORDER BY last_seen_at DESC LIMIT ? OFFSET ?",
                [*args, size, (pg - 1) * size],
            ).fetchall()
            return {
                "records": [_public_risk(dict(r)) for r in rows],
                "total": int(total),
                "page": pg,
                "page_size": size,
            }
        args.append(limit)
        rows = conn.execute(
            f"SELECT * FROM risk_events {where} ORDER BY last_seen_at DESC LIMIT ?",
            args,
        ).fetchall()
        return [_public_risk(dict(r)) for r in rows]
    finally:
        conn.close()


def risk_overview() -> dict[str, Any]:
    conn = connect()
    try:
        _ensure(conn)
        def count(sql: str, args: tuple = ()) -> int:
            return int(conn.execute(sql, args).fetchone()["n"])
        return {
            "pending_count": count("SELECT COUNT(*) AS n FROM risk_events WHERE status = 'pending'"),
            "tracking_count": count("SELECT COUNT(*) AS n FROM risk_events WHERE status = 'tracking'"),
            "high_count": count("SELECT COUNT(*) AS n FROM risk_events WHERE severity = 'high'"),
            "closed_count": count("SELECT COUNT(*) AS n FROM risk_events WHERE status = 'closed'"),
        }
    finally:
        conn.close()


_DASHBOARD_SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}
_DASHBOARD_SEVERITY_ORDER_SQL = (
    "CASE LOWER(COALESCE(severity, '')) "
    "WHEN 'high' THEN 3 "
    "WHEN 'medium' THEN 2 "
    "WHEN 'low' THEN 1 "
    "ELSE 0 END"
)


def _dashboard_risk(row: dict[str, Any]) -> dict[str, Any]:
    from app.timeutil import SHANGHAI, parse_utc, to_shanghai_iso

    item = _public_risk(row)
    item["first_seen_at_shanghai"] = to_shanghai_iso(item.get("first_seen_at"))
    item["last_seen_at_shanghai"] = to_shanghai_iso(item.get("last_seen_at"))
    dt_first = parse_utc(item.get("first_seen_at"))
    item["first_seen_day"] = dt_first.astimezone(SHANGHAI).strftime("%Y-%m-%d") if dt_first else None
    return item


def risk_dashboard(
    scenario: str,
    *,
    day: str | None = None,
    priority_limit: int = 8,
    day_limit: int = 20,
    now: datetime | None = None,
) -> dict[str, Any]:
    from app.timeutil import SHANGHAI, parse_utc, to_shanghai_iso, to_utc_z

    norm_scenario = (scenario or "").strip().lower()
    p_limit = max(1, min(int(priority_limit or 8), 50))
    d_limit = max(1, min(int(day_limit or 20), 100))

    now_utc = parse_utc(now) if now is not None else datetime.now(timezone.utc)
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    now_sh = now_utc.astimezone(SHANGHAI)
    today_sh = now_sh.date()
    start_date_sh = today_sh - timedelta(days=29)
    trend_dates = [start_date_sh + timedelta(days=offset) for offset in range(30)]
    trend_counts: dict[date, int] = {d: 0 for d in trend_dates}

    selected_day_str: str | None = None
    target_day: date | None = None
    if day:
        target_day = date.fromisoformat(day)
        selected_day_str = target_day.isoformat()

    conn = connect()
    try:
        _ensure(conn)
        agg = conn.execute(
            """SELECT
                   COUNT(*) AS total_count,
                   SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending_count,
                   SUM(CASE WHEN status = 'tracking' THEN 1 ELSE 0 END) AS tracking_count,
                   SUM(CASE WHEN status = 'closed' THEN 1 ELSE 0 END) AS closed_count,
                   SUM(CASE WHEN COALESCE(status, '') != 'closed' THEN 1 ELSE 0 END) AS open_count,
                   SUM(CASE WHEN COALESCE(status, '') != 'closed' AND LOWER(COALESCE(severity, '')) = 'high' THEN 1 ELSE 0 END) AS open_high_count
               FROM risk_events
               WHERE scenario = ?""",
            (norm_scenario,),
        ).fetchone()

        total_count = int(agg["total_count"] or 0) if agg else 0
        pending_count = int(agg["pending_count"] or 0) if agg else 0
        tracking_count = int(agg["tracking_count"] or 0) if agg else 0
        closed_count = int(agg["closed_count"] or 0) if agg else 0
        open_count = int(agg["open_count"] or 0) if agg else 0
        open_high_count = int(agg["open_high_count"] or 0) if agg else 0

        trend_lower_bound = (
            (start_date_sh - timedelta(days=1)).isoformat()
            if start_date_sh > date.min
            else date.min.isoformat()
        )
        ts_rows = conn.execute(
            "SELECT first_seen_at FROM risk_events WHERE scenario = ? AND first_seen_at >= ?",
            (norm_scenario, trend_lower_bound),
        ).fetchall()
        for row in ts_rows:
            dt_utc = parse_utc(row["first_seen_at"])
            if dt_utc is None:
                continue
            d_sh = dt_utc.astimezone(SHANGHAI).date()
            if d_sh in trend_counts:
                trend_counts[d_sh] += 1

        daily_trend = [
            {
                "date": d.isoformat(),
                "label": d.strftime("%m-%d"),
                "count": trend_counts[d],
            }
            for d in trend_dates
        ]
        today_new_count = trend_counts[today_sh]
        trend_7d_total = sum(item["count"] for item in daily_trend[-7:])
        trend_30d_total = sum(item["count"] for item in daily_trend)

        priority_rows = conn.execute(
            f"""SELECT * FROM risk_events
                WHERE scenario = ? AND COALESCE(status, '') != 'closed'
                ORDER BY {_DASHBOARD_SEVERITY_ORDER_SQL} DESC, last_seen_at DESC, first_seen_at DESC, id ASC
                LIMIT ?""",
            (norm_scenario, p_limit),
        ).fetchall()
        priority_events = [_dashboard_risk(dict(r)) for r in priority_rows]

        day_events: list[dict[str, Any]] = []
        day_total = 0
        if target_day is not None:
            day_lo = (target_day - timedelta(days=1)).isoformat() if target_day > date.min else date.min.isoformat()
            if target_day <= date.max - timedelta(days=2):
                day_hi = (target_day + timedelta(days=2)).isoformat()
                cand_rows = conn.execute(
                    f"""SELECT * FROM risk_events
                        WHERE scenario = ? AND first_seen_at >= ? AND first_seen_at < ?
                        ORDER BY {_DASHBOARD_SEVERITY_ORDER_SQL} DESC, first_seen_at DESC, last_seen_at DESC, id ASC""",
                    (norm_scenario, day_lo, day_hi),
                ).fetchall()
            else:
                cand_rows = conn.execute(
                    f"""SELECT * FROM risk_events
                        WHERE scenario = ? AND first_seen_at >= ?
                        ORDER BY {_DASHBOARD_SEVERITY_ORDER_SQL} DESC, first_seen_at DESC, last_seen_at DESC, id ASC""",
                    (norm_scenario, day_lo),
                ).fetchall()
            matched_rows: list[tuple[int, float, float, str, dict[str, Any]]] = []
            for row in cand_rows:
                row_dict = dict(row)
                dt_first = parse_utc(row_dict.get("first_seen_at"))
                if dt_first is None or dt_first.astimezone(SHANGHAI).date() != target_day:
                    continue
                dt_last = parse_utc(row_dict.get("last_seen_at")) or dt_first
                sev_rank = _DASHBOARD_SEVERITY_RANK.get(str(row_dict.get("severity") or "").lower(), 0)
                matched_rows.append(
                    (-sev_rank, -dt_first.timestamp(), -dt_last.timestamp(), str(row_dict.get("id") or ""), row_dict)
                )
            matched_rows.sort(key=lambda t: (t[0], t[1], t[2], t[3]))
            day_total = len(matched_rows)
            day_events = [_dashboard_risk(entry[4]) for entry in matched_rows[:d_limit]]

        return {
            "scenario": norm_scenario,
            "scenario_label": _SCENARIO_LABEL.get(norm_scenario, norm_scenario),
            "timezone": "Asia/Shanghai",
            "today": today_sh.isoformat(),
            "generated_at": to_utc_z(now_utc),
            "generated_at_shanghai": to_shanghai_iso(now_utc),
            "summary": {
                "today_new_count": today_new_count,
                "pending_count": pending_count,
                "tracking_count": tracking_count,
                "open_high_count": open_high_count,
                "open_count": open_count,
                "closed_count": closed_count,
                "total_count": total_count,
                "trend_7d_total": trend_7d_total,
                "trend_30d_total": trend_30d_total,
            },
            "priority_events": priority_events,
            "priority_total": open_count,
            "priority_limit": p_limit,
            "priority_has_more": open_count > len(priority_events),
            "daily_trend": daily_trend,
            "selected_day": selected_day_str,
            "day_events": day_events,
            "day_total": day_total,
            "day_limit": d_limit,
            "day_has_more": day_total > len(day_events),
        }
    finally:
        conn.close()


def get_risk_event(risk_id: str) -> dict[str, Any] | None:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM risk_events WHERE id = ?", (risk_id,)).fetchone()
        return _public_risk(dict(row)) if row else None
    finally:
        conn.close()


def update_risk_status(risk_id: str, status: str, *, updated_by: str | None = None) -> dict[str, Any] | None:
    code = _STATUS_MAP.get(status)
    if not code:
        return get_risk_event(risk_id)
    conn = connect()
    try:
        _ensure(conn)
        if updated_by is not None:
            conn.execute(
                "UPDATE risk_events SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
                (code, _now(), updated_by, risk_id),
            )
        else:
            conn.execute(
                "UPDATE risk_events SET status = ?, updated_at = ? WHERE id = ?",
                (code, _now(), risk_id),
            )
        conn.commit()
        row = conn.execute("SELECT * FROM risk_events WHERE id = ?", (risk_id,)).fetchone()
        return _public_risk(dict(row)) if row else None
    finally:
        conn.close()


def upsert_risk_from_finding(
    finding: dict[str, Any],
    *,
    scenario: str,
    analysis_id: int | None = None,
    conversation_id: str | None = None,
    evidence_source: str | None = None,
    schedule_task_id: str | None = None,
    schedule_run_id: str | None = None,
) -> dict[str, Any] | None:
    """将已发生异常或潜在风险落库。数据不足/暂无法判断不生成确定性事件。"""
    kind = finding.get("kind") or ""
    if kind not in {"已发生异常", "潜在风险"}:
        return None
    if finding.get("risk_type") in {"insufficient_evidence", "no_threshold_signal"}:
        return None
    if "暂无法判断" in (finding.get("title") or "") or "暂无法判断" in (finding.get("phenomenon") or ""):
        return None
    now = _now()
    object_name = finding.get("object") or finding.get("machine") or finding.get("line") or finding.get("device") or ""
    title = finding.get("title") or finding.get("phenomenon") or "质量风险"
    if object_name == title:
        object_name = finding.get("machine") or finding.get("line") or finding.get("device") or ""
    payload = {
        "scenario": scenario,
        "title": title,
        "object": object_name or "未标明对象",
        "kind": kind,
        "check_item": finding.get("check_item") or "",
        "risk_type": finding.get("risk_type"),
        "evidence_source": evidence_source or finding.get("source") or "",
        "details": finding if isinstance(finding, dict) else {},
    }
    fp = risk_fingerprint(payload)
    legacy_fp = legacy_risk_fingerprint({**payload, "title": title, "check_item": finding.get("check_item") or finding.get("risk_type") or ""})
    severity = finding.get("level") or finding.get("severity") or "medium"
    evidence = finding.get("evidence") or finding.get("phenomenon") or ""
    source = evidence_source or finding.get("data_completeness") or ""
    conn = connect()
    try:
        _ensure(conn)
        existing = conn.execute("SELECT * FROM risk_events WHERE fingerprint = ?", (fp,)).fetchone()
        if not existing:
            existing = conn.execute("SELECT * FROM risk_events WHERE fingerprint = ?", (legacy_fp,)).fetchone()
            if existing and existing["fingerprint"] != fp:
                clash = conn.execute("SELECT id FROM risk_events WHERE fingerprint = ?", (fp,)).fetchone()
                if not clash:
                    conn.execute("UPDATE risk_events SET fingerprint = ? WHERE id = ?", (fp, existing["id"]))
        if existing:
            status = existing["status"]
            # 已关闭的相同风险再次出现时重新打开为待确认
            if status == "closed":
                status = "pending"
            rank = {"low": 1, "medium": 2, "high": 3}
            old_sev = existing["severity"] or "medium"
            worsened = rank.get(str(severity), 2) > rank.get(str(old_sev), 2)
            if existing["kind"] == "潜在风险" and kind == "已发生异常":
                worsened = True
            relation = "worsened" if worsened else "continuing"
            conn.execute(
                """UPDATE risk_events
                   SET evidence = ?, evidence_source = ?, last_seen_at = ?, updated_at = ?,
                       occurrence_count = occurrence_count + 1, analysis_id = ?, conversation_id = COALESCE(?, conversation_id),
                       severity = ?, status = ?, details_json = ?,
                       schedule_task_id = COALESCE(?, schedule_task_id),
                       schedule_run_id = COALESCE(?, schedule_run_id),
                       last_relation = ?
                   WHERE fingerprint = ?""",
                (
                    evidence,
                    source,
                    now,
                    now,
                    analysis_id,
                    conversation_id,
                    severity,
                    status,
                    json.dumps(finding, ensure_ascii=False, default=str),
                    schedule_task_id,
                    schedule_run_id,
                    relation,
                    fp,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM risk_events WHERE fingerprint = ?", (fp,)).fetchone()
            item = _public_risk(dict(row)) if row else None
            if item:
                item["relation"] = relation
                item["relation_label"] = "风险恶化" if relation == "worsened" else "持续风险"
                item["created"] = False
            return item
        item_id = uuid.uuid4().hex
        conn.execute(
            """INSERT INTO risk_events(
                    id, fingerprint, scenario, title, object, kind, severity, status, evidence, evidence_source,
                    check_item, first_seen_at, last_seen_at, updated_at, occurrence_count, analysis_id, conversation_id, details_json,
                    schedule_task_id, schedule_run_id, last_relation
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                item_id,
                fp,
                scenario,
                payload["title"],
                payload["object"],
                kind,
                severity,
                "pending",
                evidence,
                source,
                payload["check_item"],
                now,
                now,
                now,
                1,
                analysis_id,
                conversation_id,
                json.dumps(finding, ensure_ascii=False, default=str),
                schedule_task_id,
                schedule_run_id,
                "new",
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM risk_events WHERE id = ?", (item_id,)).fetchone()
        item = _public_risk(dict(row)) if row else None
        if item:
            item["relation"] = "new"
            item["relation_label"] = "新增风险"
            item["created"] = True
        return item
    finally:
        conn.close()


def ingest_analysis_risks(
    result: dict[str, Any],
    *,
    conversation_id: str | None = None,
    schedule_task_id: str | None = None,
    schedule_run_id: str | None = None,
    notify_policy: str | None = "new_or_worsened",
) -> list[dict[str, Any]]:
    report = result.get("report") or {}
    findings = report.get("findings") or result.get("risks") or report.get("risks") or []
    coverage = (report.get("coverage") or {})
    if coverage.get("class") in {"unavailable"}:
        return []
    saved: list[dict[str, Any]] = []
    for finding in findings:
        row = upsert_risk_from_finding(
            finding,
            scenario=result.get("scenario") or "led",
            analysis_id=result.get("analysis_id"),
            conversation_id=conversation_id,
            evidence_source=(coverage.get("label") or result.get("source_label") or ""),
            schedule_task_id=schedule_task_id,
            schedule_run_id=schedule_run_id,
        )
        if not row:
            continue
        # 站内风险记录始终按指纹去重写入。通知策略只影响是否视为“需要提醒”，
        # 不另开消息渠道，也不得把未实现的推送伪装成已送达。
        if notify_policy == "none":
            row["notified"] = False
        elif notify_policy == "new_or_worsened":
            row["notified"] = row.get("relation") in {"new", "worsened"}
        else:
            row["notified"] = True
        saved.append(row)
    return saved


def list_empty_unlinked_conversations() -> list[dict[str, Any]]:
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(
            """
            SELECT c.* FROM conversations c
            WHERE (SELECT COUNT(*) FROM conversation_messages m WHERE m.conversation_id = c.id) = 0
              AND NOT EXISTS (SELECT 1 FROM scheduled_tasks t WHERE t.conversation_id = c.id)
              AND NOT EXISTS (SELECT 1 FROM risk_events r WHERE r.conversation_id = c.id)
            ORDER BY c.created_at
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_conversation_summary(
    conversation_id: str,
    *,
    summary: str,
    upto_message_id: str | None,
) -> None:
    now = _now()
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            """UPDATE conversations
               SET summary = ?, summary_upto_message_id = ?, summary_updated_at = ?
               WHERE id = ?""",
            (summary or "", upto_message_id, now, conversation_id),
        )
        conn.commit()
    finally:
        conn.close()


# ---------- agent long-term memories (L2) ----------

MEMORY_CATEGORY_LABELS = {
    "preference": "分析偏好",
    "line_context": "产线背景",
    "verified_note": "核实结论",
}

MEMORY_SCENARIO_LABELS = {
    "led": "LED 封装",
    "smt": "SMT 演示",
    "general": "通用",
}

MEMORY_SOURCE_LABELS = {
    "agent": "对话显式记住",
    "auto_extract": "后台自动提取",
    "user": "手动添加",
    "ml_feedback": "ML 现场核查回流",
}


def _public_memory(row: dict[str, Any], *, include_embedding: bool = False) -> dict[str, Any]:
    item = dict(row)
    if not include_embedding:
        item.pop("embedding", None)
    item["enabled"] = bool(item.get("enabled", 1))
    item["scope"] = (item.get("scope") or "team").strip().lower()
    item["scope_label"] = "个人私有" if item["scope"] == "personal" else "团队共享"
    item["category_label"] = MEMORY_CATEGORY_LABELS.get(str(item.get("category") or ""), "分析偏好")
    item["scenario_label"] = MEMORY_SCENARIO_LABELS.get(str(item.get("scenario") or ""), "通用")
    item["source_label"] = MEMORY_SOURCE_LABELS.get(str(item.get("source") or ""), "对话记住")
    exp = item.get("expires_at")
    item["expired"] = bool(exp and str(exp) <= _now())
    try:
        item["keywords"] = json.loads(item["keywords"]) if item.get("keywords") else []
    except Exception:
        item["keywords"] = []
    return item


def create_memory(
    *,
    content: str,
    category: str = "preference",
    scenario: str = "general",
    keywords: list[str] | None = None,
    source: str = "agent",
    source_conversation_id: str | None = None,
    embedding: bytes | None = None,
    enabled: bool = True,
    expires_at: str | None = None,
    scope: str = "team",
    owner_user_id: str | None = None,
    created_by: str | None = None,
) -> dict[str, Any]:
    cat = category if category in MEMORY_CATEGORY_LABELS else "preference"
    sc = scenario if scenario in MEMORY_SCENARIO_LABELS else "general"
    norm_scope = "personal" if str(scope or "").strip().lower() == "personal" else "team"
    clean = (content or "").strip()
    if not clean:
        raise ValueError("记忆内容不能为空")
    now = _now()
    mid = uuid.uuid4().hex
    kw_json = json.dumps(list(keywords or []), ensure_ascii=False)
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            """INSERT INTO agent_memories(
                   id, category, scenario, content, keywords, source,
                   source_conversation_id, embedding, enabled, expires_at,
                   scope, owner_user_id, created_by,
                   created_at, updated_at, last_used_at, use_count
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                mid,
                cat,
                sc,
                clean[:600],
                kw_json,
                source or "agent",
                source_conversation_id,
                embedding,
                1 if enabled else 0,
                expires_at,
                norm_scope,
                owner_user_id,
                created_by,
                now,
                now,
                None,
                0,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM agent_memories WHERE id = ?", (mid,)).fetchone()
        return _public_memory(dict(row))
    finally:
        conn.close()


def get_memory(memory_id: str, *, include_embedding: bool = False) -> dict[str, Any] | None:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM agent_memories WHERE id = ?", (memory_id,)).fetchone()
        return _public_memory(dict(row), include_embedding=include_embedding) if row else None
    finally:
        conn.close()


def list_memories(
    *,
    category: str | None = None,
    scenario: str | None = None,
    scenarios: list[str] | None = None,
    scope: str | None = None,
    visible_to_user_id: str | None = None,
    team_only: bool = False,
    include_disabled: bool = False,
    include_expired: bool = False,
    include_embedding: bool = False,
    q: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    where: list[str] = []
    params: list[Any] = []
    if not include_disabled:
        where.append("enabled = 1")
    if not include_expired:
        where.append("(expires_at IS NULL OR expires_at = '' OR expires_at > ?)")
        params.append(_now())
    if category:
        where.append("category = ?")
        params.append(category)
    if scenarios:
        placeholders = ",".join("?" for _ in scenarios)
        where.append(f"scenario IN ({placeholders})")
        params.extend(scenarios)
    elif scenario:
        where.append("scenario = ?")
        params.append(scenario)
    if team_only:
        where.append("scope = 'team'")
    elif scope in {"personal", "team"}:
        where.append("scope = ?")
        params.append(scope)
        if scope == "personal" and visible_to_user_id:
            where.append("owner_user_id = ?")
            params.append(visible_to_user_id)
    elif visible_to_user_id:
        # 多用户隔离核心条件：本人私有记忆 + 团队共享记忆
        where.append("(scope = 'team' OR (scope = 'personal' AND owner_user_id = ?))")
        params.append(visible_to_user_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        where.append("(content LIKE ? OR keywords LIKE ?)")
        params.extend([like, like])
    sql = "SELECT * FROM agent_memories"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY updated_at DESC LIMIT ?"
    params.append(max(1, min(int(limit), 500)))
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(sql, params).fetchall()
        return [_public_memory(dict(r), include_embedding=include_embedding) for r in rows]
    finally:
        conn.close()


def update_memory(memory_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    allowed = {"category", "scenario", "content", "keywords", "enabled", "expires_at", "embedding", "scope"}
    values: dict[str, Any] = {}
    for k in allowed:
        if k not in payload:
            continue
        v = payload[k]
        if k == "category":
            if v not in MEMORY_CATEGORY_LABELS:
                continue
        elif k == "scenario":
            if v not in MEMORY_SCENARIO_LABELS:
                continue
        elif k == "scope":
            if v not in {"personal", "team"}:
                continue
        elif k == "content":
            v = str(v or "").strip()[:600]
            if not v:
                continue
        elif k == "keywords" and isinstance(v, (list, tuple)):
            v = json.dumps(list(v), ensure_ascii=False)
        elif k == "enabled":
            v = 1 if v else 0
        values[k] = v
    if not values:
        return get_memory(memory_id)
    values["updated_at"] = _now()
    conn = connect()
    try:
        _ensure(conn)
        sets = ", ".join(f"{k} = ?" for k in values)
        cur = conn.execute(f"UPDATE agent_memories SET {sets} WHERE id = ?", [*values.values(), memory_id])
        conn.commit()
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM agent_memories WHERE id = ?", (memory_id,)).fetchone()
        return _public_memory(dict(row)) if row else None
    finally:
        conn.close()


def delete_memory(memory_id: str) -> bool:
    conn = connect()
    try:
        _ensure(conn)
        cur = conn.execute("DELETE FROM agent_memories WHERE id = ?", (memory_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def touch_memories_used(memory_ids: list[str]) -> None:
    ids = [m for m in memory_ids if m]
    if not ids:
        return
    now = _now()
    conn = connect()
    try:
        _ensure(conn)
        placeholders = ",".join("?" for _ in ids)
        conn.execute(
            f"UPDATE agent_memories SET last_used_at = ?, use_count = use_count + 1 WHERE id IN ({placeholders})",
            [now, *ids],
        )
        conn.commit()
    finally:
        conn.close()


def memory_overview() -> dict[str, int]:
    now = _now()
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute("SELECT category, enabled, expires_at FROM agent_memories").fetchall()
        total = len(rows)
        active = 0
        expired = 0
        by_cat = {"preference": 0, "line_context": 0, "verified_note": 0}
        for r in rows:
            is_exp = bool(r["expires_at"] and str(r["expires_at"]) <= now)
            if is_exp:
                expired += 1
            if r["enabled"] and not is_exp:
                active += 1
                if r["category"] in by_cat:
                    by_cat[r["category"]] += 1
        return {
            "total": total,
            "active": active,
            "expired": expired,
            "preference_count": by_cat["preference"],
            "line_context_count": by_cat["line_context"],
            "verified_note_count": by_cat["verified_note"],
        }
    finally:
        conn.close()


# ---------- agent skills (SKILL.md registry) ----------

SKILL_SOURCE_LABELS = {
    "builtin": "内置技能",
    "created": "自建技能",
    "installed_file": "文件安装",
    "installed_zip": "压缩包安装",
    "installed_url": "URL 安装",
}


def _public_skill(row: dict[str, Any], *, include_content: bool = True) -> dict[str, Any]:
    item = dict(row)
    item["enabled"] = bool(item.get("enabled", 1))
    item["scripts_authorized"] = bool(item.get("scripts_authorized", 0))
    item["deletable"] = item.get("source") != "builtin"
    item["source_label"] = SKILL_SOURCE_LABELS.get(str(item.get("source") or ""), "自建技能")
    item["scenario_label"] = MEMORY_SCENARIO_LABELS.get(str(item.get("scenario") or ""), "通用")
    try:
        item["triggers"] = json.loads(item.pop("triggers_json", None) or "[]")
    except Exception:
        item["triggers"] = []
    try:
        item["recommended_tools"] = json.loads(item.pop("recommended_tools_json", None) or "[]")
    except Exception:
        item["recommended_tools"] = []
    try:
        item["authorized_scripts"] = json.loads(item.pop("authorized_scripts_json", None) or "[]")
    except Exception:
        item["authorized_scripts"] = []
    if not include_content:
        item.pop("content_md", None)
        item.pop("body", None)
    return item


def upsert_skill(
    *,
    name: str,
    title: str,
    description: str,
    scenario: str = "general",
    triggers: list[str] | None = None,
    recommended_tools: list[str] | None = None,
    version: str = "1.0.0",
    source: str = "created",
    source_ref: str | None = None,
    file_path: str | None = None,
    content_md: str,
    body: str,
    enabled: bool = True,
    scripts_authorized: bool = False,
    authorized_scripts: list[str] | None = None,
    preserve_state_if_exists: bool = False,
) -> dict[str, Any]:
    now = _now()
    sc = scenario if scenario in MEMORY_SCENARIO_LABELS else "general"
    src = source if source in SKILL_SOURCE_LABELS else "created"
    trig_json = json.dumps(list(triggers or []), ensure_ascii=False)
    tools_json = json.dumps(list(recommended_tools or []), ensure_ascii=False)
    scripts_json = json.dumps(list(authorized_scripts or []), ensure_ascii=False)
    conn = connect()
    try:
        _ensure(conn)
        existing = conn.execute("SELECT * FROM agent_skills WHERE name = ?", (name,)).fetchone()
        if existing:
            keep_enabled = int(existing["enabled"]) if preserve_state_if_exists else (1 if enabled else 0)
            keep_scripts_auth = int(existing["scripts_authorized"] or 0) if preserve_state_if_exists else (1 if scripts_authorized else 0)
            keep_scripts_json = existing["authorized_scripts_json"] if preserve_state_if_exists else scripts_json
            conn.execute(
                """UPDATE agent_skills
                   SET title = ?, description = ?, scenario = ?, triggers_json = ?,
                       recommended_tools_json = ?, version = ?, source = ?, source_ref = ?,
                       file_path = ?, content_md = ?, body = ?, enabled = ?,
                       scripts_authorized = ?, authorized_scripts_json = ?, updated_at = ?
                   WHERE name = ?""",
                (
                    title.strip()[:80],
                    description.strip()[:400],
                    sc,
                    trig_json,
                    tools_json,
                    (version or "1.0.0").strip()[:32],
                    src,
                    source_ref,
                    file_path,
                    content_md,
                    body,
                    keep_enabled,
                    keep_scripts_auth,
                    keep_scripts_json,
                    now,
                    name,
                ),
            )
        else:
            conn.execute(
                """INSERT INTO agent_skills(
                       name, title, description, scenario, triggers_json, recommended_tools_json,
                       version, source, source_ref, file_path, content_md, body, enabled,
                       scripts_authorized, authorized_scripts_json,
                       use_count, last_used_at, created_at, updated_at
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,NULL,?,?)""",
                (
                    name,
                    title.strip()[:80],
                    description.strip()[:400],
                    sc,
                    trig_json,
                    tools_json,
                    (version or "1.0.0").strip()[:32],
                    src,
                    source_ref,
                    file_path,
                    content_md,
                    body,
                    1 if enabled else 0,
                    1 if scripts_authorized else 0,
                    scripts_json,
                    now,
                    now,
                ),
            )
        conn.commit()
        row = conn.execute("SELECT * FROM agent_skills WHERE name = ?", (name,)).fetchone()
        return _public_skill(dict(row), include_content=True)
    finally:
        conn.close()


def get_skill(name: str, *, include_content: bool = True) -> dict[str, Any] | None:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM agent_skills WHERE name = ?", (name,)).fetchone()
        return _public_skill(dict(row), include_content=include_content) if row else None
    finally:
        conn.close()


def list_skills(
    *,
    scenario: str | None = None,
    scenarios: list[str] | None = None,
    source: str | None = None,
    include_disabled: bool = True,
    include_content: bool = False,
    q: str | None = None,
) -> list[dict[str, Any]]:
    where: list[str] = []
    params: list[Any] = []
    if not include_disabled:
        where.append("enabled = 1")
    if scenarios:
        placeholders = ",".join("?" for _ in scenarios)
        where.append(f"scenario IN ({placeholders})")
        params.extend(scenarios)
    elif scenario:
        where.append("scenario = ?")
        params.append(scenario)
    if source:
        if source == "installed":
            where.append("source IN ('installed_file', 'installed_zip', 'installed_url')")
        else:
            where.append("source = ?")
            params.append(source)
    if q and q.strip():
        like = f"%{q.strip()}%"
        where.append("(name LIKE ? OR title LIKE ? OR description LIKE ? OR triggers_json LIKE ?)")
        params.extend([like, like, like, like])
    sql = "SELECT * FROM agent_skills"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY CASE WHEN source = 'builtin' THEN 0 ELSE 1 END, updated_at DESC"
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(sql, params).fetchall()
        return [_public_skill(dict(r), include_content=include_content) for r in rows]
    finally:
        conn.close()


def update_skill_fields(name: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    allowed = {
        "title",
        "description",
        "scenario",
        "triggers",
        "recommended_tools",
        "version",
        "content_md",
        "body",
        "enabled",
        "scripts_authorized",
        "authorized_scripts",
    }
    values: dict[str, Any] = {}
    for k in allowed:
        if k not in payload:
            continue
        v = payload[k]
        if k == "triggers":
            values["triggers_json"] = json.dumps(list(v or []), ensure_ascii=False)
        elif k == "recommended_tools":
            values["recommended_tools_json"] = json.dumps(list(v or []), ensure_ascii=False)
        elif k == "authorized_scripts":
            values["authorized_scripts_json"] = json.dumps(list(v or []), ensure_ascii=False)
        elif k in {"enabled", "scripts_authorized"}:
            values[k] = 1 if v else 0
        elif k == "scenario":
            if v in MEMORY_SCENARIO_LABELS:
                values["scenario"] = v
        else:
            values[k] = v
    if not values:
        return get_skill(name)
    values["updated_at"] = _now()
    conn = connect()
    try:
        _ensure(conn)
        sets = ", ".join(f"{k} = ?" for k in values)
        cur = conn.execute(f"UPDATE agent_skills SET {sets} WHERE name = ?", [*values.values(), name])
        conn.commit()
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM agent_skills WHERE name = ?", (name,)).fetchone()
        return _public_skill(dict(row), include_content=True) if row else None
    finally:
        conn.close()


def delete_skill(name: str) -> bool:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT source FROM agent_skills WHERE name = ?", (name,)).fetchone()
        if not row or row["source"] == "builtin":
            return False
        cur = conn.execute("DELETE FROM agent_skills WHERE name = ?", (name,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def touch_skill_used(name: str) -> None:
    if not name:
        return
    now = _now()
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            "UPDATE agent_skills SET use_count = use_count + 1, last_used_at = ? WHERE name = ?",
            (now, name),
        )
        conn.commit()
    finally:
        conn.close()


def skill_overview() -> dict[str, int]:
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute("SELECT source, enabled, use_count FROM agent_skills").fetchall()
        return {
            "total": len(rows),
            "active": sum(1 for r in rows if r["enabled"]),
            "builtin_count": sum(1 for r in rows if r["source"] == "builtin"),
            "created_count": sum(1 for r in rows if r["source"] == "created"),
            "installed_count": sum(
                1 for r in rows if r["source"] in {"installed_file", "installed_zip", "installed_url"}
            ),
            "total_uses": sum(int(r["use_count"] or 0) for r in rows),
        }
    finally:
        conn.close()


# ---------- agent_traces (可观测性埋点) ----------

MAX_AGENT_TRACES_RETENTION = 1000


def _public_trace(row: dict[str, Any]) -> dict[str, Any]:
    try:
        tool_names = json.loads(row.get("tool_names_json") or "[]")
    except Exception:
        tool_names = []
    try:
        used_skills = json.loads(row.get("used_skills_json") or "[]")
    except Exception:
        used_skills = []
    return {
        "id": row["id"],
        "conversation_id": row.get("conversation_id"),
        "job_id": row.get("job_id"),
        "scenario": row.get("scenario"),
        "intent_mode": row.get("intent_mode"),
        "agent_mode": row.get("agent_mode"),
        "response_type": row.get("response_type"),
        "duration_ms": int(row.get("duration_ms") or 0),
        "steps": int(row.get("steps") or 0),
        "tool_names": tool_names if isinstance(tool_names, list) else [],
        "prompt_tokens_est": int(row.get("prompt_tokens_est") or 0),
        "output_tokens_est": int(row.get("output_tokens_est") or 0),
        "context_compacted": bool(row.get("context_compacted")),
        "recalled_memory_count": int(row.get("recalled_memory_count") or 0),
        "used_skills": used_skills if isinstance(used_skills, list) else [],
        "degraded": bool(row.get("degraded")),
        "error": row.get("error"),
        "user_id": row.get("user_id"),
        "username": row.get("username"),
        "created_at": row.get("created_at"),
    }


def record_agent_trace(payload: dict[str, Any]) -> dict[str, Any]:
    now = _now()
    trace_id = str(payload.get("id") or uuid.uuid4().hex)
    tool_names = [str(x) for x in (payload.get("tool_names") or []) if x]
    used_skills_raw = payload.get("used_skills") or []
    used_skills = [
        (s.get("name") if isinstance(s, dict) else str(s))
        for s in used_skills_raw
        if (s.get("name") if isinstance(s, dict) else str(s))
    ]
    item = {
        "id": trace_id,
        "conversation_id": payload.get("conversation_id"),
        "job_id": payload.get("job_id"),
        "scenario": payload.get("scenario"),
        "intent_mode": payload.get("intent_mode") or "analysis",
        "agent_mode": payload.get("agent_mode") or "unknown",
        "response_type": payload.get("response_type") or "report",
        "duration_ms": max(0, int(payload.get("duration_ms") or 0)),
        "steps": max(0, int(payload.get("steps") or 0)),
        "tool_names_json": json.dumps(tool_names, ensure_ascii=False),
        "prompt_tokens_est": max(0, int(payload.get("prompt_tokens_est") or 0)),
        "output_tokens_est": max(0, int(payload.get("output_tokens_est") or 0)),
        "context_compacted": 1 if payload.get("context_compacted") else 0,
        "recalled_memory_count": max(0, int(payload.get("recalled_memory_count") or 0)),
        "used_skills_json": json.dumps(used_skills, ensure_ascii=False),
        "degraded": 1 if payload.get("degraded") else 0,
        "error": (str(payload.get("error") or "").strip()[:300]) or None,
        "user_id": payload.get("user_id"),
        "username": payload.get("username"),
        "created_at": now,
    }
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            """INSERT INTO agent_traces(
                id, conversation_id, job_id, scenario, intent_mode, agent_mode, response_type,
                duration_ms, steps, tool_names_json, prompt_tokens_est, output_tokens_est,
                context_compacted, recalled_memory_count, used_skills_json, degraded, error,
                user_id, username, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                item["id"],
                item["conversation_id"],
                item["job_id"],
                item["scenario"],
                item["intent_mode"],
                item["agent_mode"],
                item["response_type"],
                item["duration_ms"],
                item["steps"],
                item["tool_names_json"],
                item["prompt_tokens_est"],
                item["output_tokens_est"],
                item["context_compacted"],
                item["recalled_memory_count"],
                item["used_skills_json"],
                item["degraded"],
                item["error"],
                item["user_id"],
                item["username"],
                item["created_at"],
            ),
        )
        # 控制表大小在最近 1000 条以内
        conn.execute(
            """DELETE FROM agent_traces WHERE id NOT IN (
                SELECT id FROM agent_traces ORDER BY created_at DESC LIMIT ?
            )""",
            (MAX_AGENT_TRACES_RETENTION,),
        )
        conn.commit()
        return _public_trace(item)
    finally:
        conn.close()


def list_agent_traces(*, limit: int = 50, scenario: str | None = None) -> list[dict[str, Any]]:
    eff_limit = max(1, min(int(limit or 50), 200))
    conn = connect()
    try:
        _ensure(conn)
        if scenario:
            rows = conn.execute(
                "SELECT * FROM agent_traces WHERE scenario = ? ORDER BY created_at DESC LIMIT ?",
                (scenario, eff_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM agent_traces ORDER BY created_at DESC LIMIT ?",
                (eff_limit,),
            ).fetchall()
        return [_public_trace(dict(r)) for r in rows]
    finally:
        conn.close()


def agent_trace_summary(*, scenario: str | None = None) -> dict[str, Any]:
    conn = connect()
    try:
        _ensure(conn)
        if scenario:
            rows = conn.execute(
                """SELECT duration_ms, steps, prompt_tokens_est, output_tokens_est,
                          context_compacted, degraded, error, tool_names_json
                   FROM agent_traces WHERE scenario = ? ORDER BY created_at DESC LIMIT 500""",
                (scenario,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT duration_ms, steps, prompt_tokens_est, output_tokens_est,
                          context_compacted, degraded, error, tool_names_json
                   FROM agent_traces ORDER BY created_at DESC LIMIT 500"""
            ).fetchall()
        total = len(rows)
        if total == 0:
            return {
                "total": 0,
                "avg_duration_ms": 0,
                "avg_steps": 0.0,
                "degrade_rate": 0.0,
                "error_rate": 0.0,
                "compacted_count": 0,
                "avg_prompt_tokens_est": 0,
                "top_tools": [],
            }
        tool_counts: dict[str, int] = {}
        for r in rows:
            try:
                for t in json.loads(r["tool_names_json"] or "[]"):
                    tool_counts[str(t)] = tool_counts.get(str(t), 0) + 1
            except Exception:
                pass
        top_tools = [
            {"tool": name, "count": cnt}
            for name, cnt in sorted(tool_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
        ]
        degraded_cnt = sum(1 for r in rows if r["degraded"])
        error_cnt = sum(1 for r in rows if r["error"])
        compacted_cnt = sum(1 for r in rows if r["context_compacted"])
        return {
            "total": total,
            "avg_duration_ms": round(sum(int(r["duration_ms"] or 0) for r in rows) / total),
            "avg_steps": round(sum(int(r["steps"] or 0) for r in rows) / total, 2),
            "degrade_rate": round(degraded_cnt / total, 4),
            "error_rate": round(error_cnt / total, 4),
            "compacted_count": compacted_cnt,
            "avg_prompt_tokens_est": round(sum(int(r["prompt_tokens_est"] or 0) for r in rows) / total),
            "top_tools": top_tools,
        }
    finally:
        conn.close()


# ---------- ML shop-floor feedback loop ----------

ML_FEEDBACK_LABELS = {
    "confirmed": "已确认真异常",
    "false_positive": "已标为误报",
    "resolved": "已处置解决",
}


def create_ml_feedback(
    *,
    equip_id: str,
    check_item: str,
    verdict: str,
    note: str = "",
    part_model: str | None = None,
    risk_score: float | None = None,
    pred_fmin_p15: float | None = None,
    spec_low: float | None = None,
    memory_id: str | None = None,
    created_by: str | None = None,
) -> dict[str, Any]:
    v = verdict if verdict in ML_FEEDBACK_LABELS else "confirmed"
    fid = uuid.uuid4().hex
    now = _now()
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            """INSERT INTO ml_feedback(
                   id, equip_id, check_item, part_model, verdict, note,
                   risk_score, pred_fmin_p15, spec_low, memory_id, created_by, created_at
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                fid,
                equip_id.strip(),
                check_item.strip(),
                (part_model or "").strip() or None,
                v,
                (note or "").strip()[:500] or None,
                risk_score,
                pred_fmin_p15,
                spec_low,
                memory_id,
                created_by,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM ml_feedback WHERE id = ?", (fid,)).fetchone()
        item = dict(row)
        item["verdict_label"] = ML_FEEDBACK_LABELS.get(item["verdict"], item["verdict"])
        return item
    finally:
        conn.close()


def list_ml_feedback(
    *,
    equip_id: str | None = None,
    check_item: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if equip_id:
        clauses.append("equip_id = ?")
        params.append(equip_id.strip())
    if check_item:
        clauses.append("check_item = ?")
        params.append(check_item.strip())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(
            f"SELECT * FROM ml_feedback {where} ORDER BY created_at DESC LIMIT ?",
            [*params, max(1, min(int(limit), 200))],
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["verdict_label"] = ML_FEEDBACK_LABELS.get(item.get("verdict") or "", item.get("verdict") or "")
            out.append(item)
        return out
    finally:
        conn.close()


def latest_ml_feedback_map() -> dict[tuple[str, str], dict[str, Any]]:
    """返回每个 (equip_id, check_item) 最近一条现场工程师核查反馈。"""
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT * FROM ml_feedback ORDER BY created_at DESC LIMIT 500"
        ).fetchall()
        out: dict[tuple[str, str], dict[str, Any]] = {}
        for r in rows:
            key = (str(r["equip_id"]), str(r["check_item"]))
            if key in out:
                continue
            item = dict(r)
            item["verdict_label"] = ML_FEEDBACK_LABELS.get(item.get("verdict") or "", item.get("verdict") or "")
            out[key] = item
        return out
    finally:
        conn.close()


# ---------- ML MLOps training history, auto-retrain config & ROI analytics ----------

def record_ml_training_run(
    *,
    model_version: str,
    trigger: str = "manual",
    valid_record_count: int = 0,
    time_start: str | None = None,
    time_end: str | None = None,
    metrics_snapshot: dict[str, Any] | None = None,
    status: str = "succeeded",
    error: str | None = None,
    created_by: str | None = None,
) -> dict[str, Any]:
    rid = uuid.uuid4().hex
    now = _now()
    m_json = json.dumps(metrics_snapshot or {}, ensure_ascii=False)
    conn = connect()
    try:
        _ensure(conn)
        conn.execute(
            """INSERT INTO ml_training_runs(
                   id, model_version, trigger, valid_record_count,
                   time_start, time_end, metrics_json, status, error, created_by, created_at
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                rid,
                model_version or "real-process-ml-v2",
                trigger or "manual",
                int(valid_record_count or 0),
                time_start,
                time_end,
                m_json,
                status or "succeeded",
                (error or "")[:500] or None,
                created_by,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM ml_training_runs WHERE id = ?", (rid,)).fetchone()
        return _public_training_run(dict(row))
    finally:
        conn.close()


def _public_training_run(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    try:
        item["metrics"] = json.loads(item.pop("metrics_json", None) or "{}")
    except Exception:
        item["metrics"] = {}
    item["trigger_label"] = "定时自动重训" if item.get("trigger") == "schedule" else "手动重训"
    return item


def list_ml_training_runs(limit: int = 15) -> list[dict[str, Any]]:
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT * FROM ml_training_runs ORDER BY created_at DESC LIMIT ?",
            (max(1, min(int(limit), 100)),),
        ).fetchall()
        return [_public_training_run(dict(r)) for r in rows]
    finally:
        conn.close()


def get_ml_retrain_config() -> dict[str, Any]:
    default_cfg = {
        "id": "default",
        "enabled": False,
        "frequency": "weekly",
        "weekday": "sun",
        "run_time": "03:00",
        "pages_per_process": 35,
        "updated_by": None,
        "updated_at": None,
    }
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM ml_retrain_config WHERE id = 'default'").fetchone()
        if not row:
            return default_cfg
        item = dict(row)
        item["enabled"] = bool(item.get("enabled"))
        item["pages_per_process"] = int(item.get("pages_per_process") or 35)
        return item
    finally:
        conn.close()


def save_ml_retrain_config(payload: dict[str, Any], *, updated_by: str | None = None) -> dict[str, Any]:
    cur = get_ml_retrain_config()
    enabled = bool(payload.get("enabled", cur["enabled"]))
    freq = str(payload.get("frequency") or cur["frequency"]).strip().lower()
    if freq not in {"daily", "weekly"}:
        freq = "weekly"
    weekday = str(payload.get("weekday") or cur["weekday"]).strip().lower()
    if weekday not in {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}:
        weekday = "sun"
    run_time = str(payload.get("run_time") or cur["run_time"]).strip() or "03:00"
    pages = max(10, min(80, int(payload.get("pages_per_process") or cur["pages_per_process"] or 35)))
    now = _now()
    conn = connect()
    try:
        _ensure(conn)
        existing = conn.execute("SELECT id FROM ml_retrain_config WHERE id = 'default'").fetchone()
        if existing:
            conn.execute(
                """UPDATE ml_retrain_config
                   SET enabled = ?, frequency = ?, weekday = ?, run_time = ?,
                       pages_per_process = ?, updated_by = ?, updated_at = ?
                   WHERE id = 'default'""",
                (1 if enabled else 0, freq, weekday, run_time, pages, updated_by, now),
            )
        else:
            conn.execute(
                """INSERT INTO ml_retrain_config(
                       id, enabled, frequency, weekday, run_time, pages_per_process, updated_by, updated_at
                   ) VALUES ('default', ?, ?, ?, ?, ?, ?, ?)""",
                (1 if enabled else 0, freq, weekday, run_time, pages, updated_by, now),
            )
        conn.commit()
        return get_ml_retrain_config()
    finally:
        conn.close()


def get_ml_roi_summary(days: int = 30) -> dict[str, Any]:
    """统计近 N 天 ML 预警成效、现场核查有效率、高频异常机台与 ML 雷达巡检省算力统计。"""
    from datetime import timedelta

    days_n = max(1, min(int(days or 30), 365))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days_n)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = connect()
    try:
        _ensure(conn)
        fb_rows = conn.execute(
            "SELECT * FROM ml_feedback WHERE created_at >= ? ORDER BY created_at DESC LIMIT 500",
            (cutoff,),
        ).fetchall()
        confirmed = 0
        false_pos = 0
        resolved = 0
        machine_map: dict[tuple[str, str], dict[str, Any]] = {}
        recent_fb: list[dict[str, Any]] = []
        for r in fb_rows:
            item = dict(r)
            v = str(item.get("verdict") or "")
            item["verdict_label"] = ML_FEEDBACK_LABELS.get(v, v)
            if v == "confirmed":
                confirmed += 1
            elif v == "false_positive":
                false_pos += 1
            elif v == "resolved":
                resolved += 1
            if len(recent_fb) < 8:
                recent_fb.append(
                    {
                        "id": item["id"],
                        "equip_id": item["equip_id"],
                        "check_item": item["check_item"],
                        "part_model": item.get("part_model"),
                        "verdict": v,
                        "verdict_label": item["verdict_label"],
                        "note": item.get("note") or "",
                        "risk_score": item.get("risk_score"),
                        "created_by": item.get("created_by"),
                        "created_at": item["created_at"],
                    }
                )
            mk = (str(item["equip_id"]), str(item["check_item"]))
            if mk not in machine_map:
                machine_map[mk] = {
                    "equip_id": item["equip_id"],
                    "check_item": item["check_item"],
                    "part_model": item.get("part_model") or "",
                    "total_feedback": 0,
                    "confirmed_count": 0,
                    "resolved_count": 0,
                    "false_positive_count": 0,
                    "latest_verdict": v,
                    "latest_verdict_label": item["verdict_label"],
                    "latest_note": item.get("note") or "",
                    "latest_at": item["created_at"],
                }
            entry = machine_map[mk]
            entry["total_feedback"] += 1
            if v == "confirmed":
                entry["confirmed_count"] += 1
            elif v == "resolved":
                entry["resolved_count"] += 1
            elif v == "false_positive":
                entry["false_positive_count"] += 1

        total_fb = len(fb_rows)
        effective_cnt = confirmed + resolved
        verified_precision_pct = round(effective_cnt / total_fb * 100.0, 1) if total_fb > 0 else None
        top_machines = sorted(
            machine_map.values(),
            key=lambda x: (-(x["confirmed_count"] + x["resolved_count"]), -x["total_feedback"], x["equip_id"]),
        )[:6]

        # 统计定时巡检中 ML 雷达前置触发与平稳跳过次数
        run_rows = conn.execute(
            "SELECT logs_json, status, started_at FROM scheduled_task_runs WHERE started_at >= ? ORDER BY started_at DESC LIMIT 500",
            (cutoff,),
        ).fetchall()
        radar_scans = 0
        radar_calm_skips = 0
        radar_triggered = 0
        for rr in run_rows:
            raw_logs = rr["logs_json"]
            if not raw_logs or "ml_radar" not in raw_logs:
                continue
            try:
                lg = json.loads(raw_logs)
            except Exception:
                continue
            mr = lg.get("ml_radar")
            if not isinstance(mr, dict) or not mr.get("enabled"):
                continue
            radar_scans += 1
            if lg.get("skipped_llm"):
                radar_calm_skips += 1
            elif not mr.get("fallback") and int(mr.get("triggered_count") or 0) > 0:
                radar_triggered += 1

        return {
            "days": days_n,
            "total_feedback": total_fb,
            "confirmed_count": confirmed,
            "resolved_count": resolved,
            "false_positive_count": false_pos,
            "verified_precision_pct": verified_precision_pct,
            "radar_scans_total": radar_scans,
            "radar_calm_skips": radar_calm_skips,
            "radar_triggered_runs": radar_triggered,
            "top_flagged_machines": top_machines,
            "recent_feedback": recent_fb,
        }
    finally:
        conn.close()
