"""质量分析记录，独立库表，不写 MOM。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.db.engine import add_missing_columns, db_identity
from app.db.predictions import connect


ANALYSIS_SCHEMA = """
CREATE TABLE IF NOT EXISTS quality_analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scenario TEXT NOT NULL,
    case_id TEXT,
    task TEXT,
    start_time TEXT,
    end_time TEXT,
    filters_json TEXT,
    result_json TEXT NOT NULL,
    source TEXT,
    source_label TEXT,
    owner_user_id TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_qa_created ON quality_analyses(created_at DESC);
"""


_INIT_PATHS: set[str] = set()
_INIT_LOCK = __import__("threading").Lock()


def _ensure(conn: Any) -> None:
    key = db_identity(conn)
    if key in _INIT_PATHS:
        return
    with _INIT_LOCK:
        if key not in _INIT_PATHS:
            conn.executescript(ANALYSIS_SCHEMA)
            add_missing_columns(conn, "quality_analyses", [("owner_user_id", "TEXT")])
            _INIT_PATHS.add(key)


def save_analysis(
    result: dict[str, Any],
    *,
    source: str,
    source_label: str,
    owner_user_id: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = connect()
    try:
        _ensure(conn)
        cur = conn.execute(
            """INSERT INTO quality_analyses(scenario, case_id, task, start_time, end_time, filters_json, result_json, source, source_label, owner_user_id, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                result.get("scenario"),
                result.get("case_id"),
                result.get("task"),
                result.get("start_time"),
                result.get("end_time"),
                json.dumps(result.get("filters") or {}, ensure_ascii=False),
                json.dumps(result, ensure_ascii=False, default=str),
                source,
                source_label,
                owner_user_id,
                now,
            ),
        )
        conn.commit()
        result = dict(result)
        result["analysis_id"] = cur.lastrowid
        result["created_at"] = now
        result["source"] = source
        result["source_label"] = source_label
        result["owner_user_id"] = owner_user_id
        return result
    finally:
        conn.close()


def get_analysis(analysis_id: int) -> dict[str, Any] | None:
    conn = connect()
    try:
        _ensure(conn)
        row = conn.execute("SELECT * FROM quality_analyses WHERE id = ?", (analysis_id,)).fetchone()
        if not row:
            return None
        data = json.loads(row["result_json"])
        data["analysis_id"] = row["id"]
        data["created_at"] = row["created_at"]
        data["source"] = row["source"]
        data["source_label"] = row["source_label"]
        data["owner_user_id"] = row["owner_user_id"]
        return data
    finally:
        conn.close()


def list_analyses(limit: int = 20) -> list[dict[str, Any]]:
    conn = connect()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT id, scenario, case_id, task, start_time, end_time, source, source_label, created_at FROM quality_analyses ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
