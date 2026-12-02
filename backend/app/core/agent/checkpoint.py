"""LangGraph SqliteSaver，按 thread_id 持久化分析状态。"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from app.config import get_settings
from app.db.predictions import db_path

_CONN: sqlite3.Connection | None = None
_SAVER: SqliteSaver | None = None
_LOCK = threading.Lock()


def checkpoint_path() -> Path:
    return db_path().parent / "checkpoints.sqlite"


def get_checkpointer() -> SqliteSaver:
    global _CONN, _SAVER
    if _SAVER is None:
        with _LOCK:
            if _SAVER is None:
                path = checkpoint_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                _CONN = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
                try:
                    _CONN.execute("PRAGMA journal_mode = WAL")
                    _CONN.execute("PRAGMA busy_timeout = 15000")
                    _CONN.execute("PRAGMA synchronous = NORMAL")
                except sqlite3.OperationalError:
                    pass
                _SAVER = SqliteSaver(_CONN)
                _SAVER.setup()
    return _SAVER


def reset_checkpointer() -> None:
    global _CONN, _SAVER
    if _CONN is not None:
        try:
            _CONN.close()
        except Exception:
            pass
    _CONN = None
    _SAVER = None


def delete_thread(thread_id: str) -> None:
    if not thread_id:
        return
    saver = get_checkpointer()
    try:
        saver.delete_thread(thread_id)
    except Exception:
        pass
