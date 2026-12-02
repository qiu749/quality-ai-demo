"""独立预测库。严禁写 MOM。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scenario TEXT NOT NULL,
    object_id TEXT,
    source_record_id TEXT,
    barcode TEXT,
    wo_no TEXT,
    predicted_json TEXT NOT NULL,
    shap_json TEXT,
    source TEXT NOT NULL,
    source_label TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pred_scenario ON predictions(scenario, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_pred_barcode ON predictions(barcode);
CREATE INDEX IF NOT EXISTS idx_pred_wo ON predictions(wo_no);
"""


_INIT_PATHS: set[str] = set()
_INIT_LOCK_OBJ = __import__("threading").Lock()


def db_path() -> Path:
    path = Path(get_settings().prediction_db)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect() -> sqlite3.Connection:
    path = db_path()
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 15000")
    key = str(path.resolve())
    if key not in _INIT_PATHS:
        with _INIT_LOCK_OBJ:
            if key not in _INIT_PATHS:
                try:
                    conn.execute("PRAGMA journal_mode = WAL")
                    conn.execute("PRAGMA synchronous = NORMAL")
                except sqlite3.OperationalError:
                    pass
                conn.executescript(SCHEMA)
                _INIT_PATHS.add(key)
    return conn


def save_predictions(scenario: str, items: list[dict[str, Any]], source: str, source_label: str) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = connect()
    saved = []
    try:
        for item in items:
            shap = item.get("shap")
            payload = {k: v for k, v in item.items() if k != "shap"}
            cur = conn.execute(
                """INSERT INTO predictions(scenario, object_id, source_record_id, barcode, wo_no,
                   predicted_json, shap_json, source, source_label, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    scenario,
                    str(item.get("object_id") or item.get("id") or ""),
                    str(item.get("id") or ""),
                    item.get("barcode"),
                    item.get("wo_no"),
                    json.dumps(payload, ensure_ascii=False, default=str),
                    json.dumps(shap, ensure_ascii=False, default=str) if shap is not None else None,
                    source,
                    source_label,
                    now,
                ),
            )
            row = {
                "prediction_id": cur.lastrowid,
                "scenario": scenario,
                "source": source,
                "source_label": source_label,
                "created_at": now,
                **payload,
                "shap": shap,
            }
            saved.append(row)
        conn.commit()
        return saved
    finally:
        conn.close()


def list_predictions(
    scenario: str | None = None,
    barcode: str | None = None,
    wo_no: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    conn = connect()
    try:
        sql = "SELECT * FROM predictions WHERE 1=1"
        params: list[Any] = []
        if scenario:
            sql += " AND scenario = ?"
            params.append(scenario)
        if barcode:
            sql += " AND barcode = ?"
            params.append(barcode)
        if wo_no:
            sql += " AND wo_no = ?"
            params.append(wo_no)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, tuple(params)).fetchall()
        return [_hydrate(r, include_shap=False) for r in rows]
    finally:
        conn.close()


def get_prediction(prediction_id: int, include_shap: bool = True) -> dict[str, Any] | None:
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM predictions WHERE id = ?", (prediction_id,)).fetchone()
        if not row:
            return None
        return _hydrate(row, include_shap=include_shap)
    finally:
        conn.close()


def _hydrate(row: sqlite3.Row, include_shap: bool) -> dict[str, Any]:
    payload = json.loads(row["predicted_json"])
    data = {
        "prediction_id": row["id"],
        "scenario": row["scenario"],
        "source": row["source"],
        "source_label": row["source_label"],
        "created_at": row["created_at"],
        **payload,
    }
    if include_shap and row["shap_json"]:
        data["shap"] = json.loads(row["shap_json"])
    return data
