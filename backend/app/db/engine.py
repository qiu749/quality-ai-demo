"""统一双引擎数据库适配层：支持本机 SQLite（WAL）与生产 PostgreSQL（psycopg3）。

设计目标：
- 本机开发与单测零外部依赖，默认走 SQLite WAL；
- 服务器生产环境只需配置 DATABASE_URL=postgresql://... 即无缝切换 PostgreSQL；
- 统一 `?` 占位符翻译、DDL 方言转换、`RETURNING id` 获取自增主键、dict/索引双兼容行对象、以及列迁移自检。
"""

from __future__ import annotations

import re
import sqlite3
import threading
from pathlib import Path
from typing import Any, Sequence

from app.config import get_settings

_PG_POOL_LOCK = threading.Lock()
_AUTOINC_RE = re.compile(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", re.IGNORECASE)
_BLOB_RE = re.compile(r"\bBLOB\b")
_INSERT_OR_IGNORE_RE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", re.IGNORECASE)
_INSERT_INTO_RE = re.compile(r"^\s*INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)", re.IGNORECASE)

# 使用 SERIAL 自增整型主键的表，PG 插入时自动追加 RETURNING id 模拟 cursor.lastrowid
_SERIAL_ID_TABLES = frozenset({"predictions", "quality_analyses"})


class HybridRow(dict):
    """同时支持 row['col'] 与 row[0] 访问的行对象，与 sqlite3.Row 和 dict(row) 完全兼容。"""

    __slots__ = ("_values",)

    def __init__(self, columns: Sequence[str], values: Sequence[Any]) -> None:
        super().__init__(zip(columns, values))
        self._values = tuple(values)

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def translate_sql_for_postgres(sql: str) -> str:
    """将 SQLite 风格 SQL（? 占位符、AUTOINCREMENT、BLOB、INSERT OR IGNORE）安全转换为 PostgreSQL 方言。"""
    out: list[str] = []
    in_single = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
            i += 1
            continue
        if ch == "?" and not in_single:
            out.append("%s")
            i += 1
            continue
        out.append(ch)
        i += 1
    translated = "".join(out)
    translated = _AUTOINC_RE.sub("SERIAL PRIMARY KEY", translated)
    translated = _BLOB_RE.sub("BYTEA", translated)
    if _INSERT_OR_IGNORE_RE.match(translated):
        translated = _INSERT_OR_IGNORE_RE.sub("INSERT INTO", translated, count=1).rstrip().rstrip(";")
        if "ON CONFLICT" not in translated.upper():
            translated = f"{translated} ON CONFLICT DO NOTHING"
    return translated


def _split_sql_statements(script: str) -> list[str]:
    stmts: list[str] = []
    buf: list[str] = []
    in_single = False
    for ch in script:
        if ch == "'":
            in_single = not in_single
        if ch == ";" and not in_single:
            s = "".join(buf).strip()
            if s:
                stmts.append(s)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


class _PGCursorWrapper:
    def __init__(self, cur: Any, *, lastrowid: int | None = None) -> None:
        self._cur = cur
        self.lastrowid = lastrowid
        self.rowcount = getattr(cur, "rowcount", -1)

    def _wrap(self, row: Any) -> HybridRow | None:
        if row is None:
            return None
        cols = [d.name for d in (self._cur.description or ())]
        return HybridRow(cols, row)

    def fetchone(self) -> HybridRow | None:
        return self._wrap(self._cur.fetchone())

    def fetchall(self) -> list[HybridRow]:
        cols = [d.name for d in (self._cur.description or ())]
        return [HybridRow(cols, r) for r in self._cur.fetchall()]


class DBConnection:
    """统一数据库连接包装：对 SQLite 透传，对 PostgreSQL 自动做方言与行对象适配。"""

    def __init__(self, raw: Any, *, dialect: str, db_key: str) -> None:
        self._raw = raw
        self.dialect = dialect  # "sqlite" | "postgres"
        self.db_key = db_key

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> Any:
        if self.dialect == "sqlite":
            if params is None:
                return self._raw.execute(sql)
            return self._raw.execute(sql, params)
        # PostgreSQL
        pg_sql = translate_sql_for_postgres(sql)
        cur = self._raw.cursor()
        m_ins = _INSERT_INTO_RE.match(pg_sql)
        wants_lastrowid = bool(
            m_ins
            and m_ins.group(1).lower() in _SERIAL_ID_TABLES
            and "RETURNING" not in pg_sql.upper()
        )
        if wants_lastrowid:
            pg_sql = f"{pg_sql.rstrip().rstrip(';')} RETURNING id"
        if params is None:
            cur.execute(pg_sql)
        else:
            cur.execute(pg_sql, tuple(params))
        lastrowid = None
        if wants_lastrowid:
            row = cur.fetchone()
            if row:
                lastrowid = int(row[0])
        return _PGCursorWrapper(cur, lastrowid=lastrowid)

    def executescript(self, script: str) -> None:
        if self.dialect == "sqlite":
            self._raw.executescript(script)
            return
        cur = self._raw.cursor()
        for stmt in _split_sql_statements(script):
            pg_stmt = translate_sql_for_postgres(stmt)
            if pg_stmt.upper().startswith("PRAGMA "):
                continue
            cur.execute(pg_stmt)
        self._raw.commit()

    def commit(self) -> None:
        self._raw.commit()

    def rollback(self) -> None:
        self._raw.rollback()

    def close(self) -> None:
        self._raw.close()


def table_columns(conn: Any, table: str) -> set[str]:
    dialect = getattr(conn, "dialect", "sqlite")
    if dialect == "postgres":
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = ?",
            (table,),
        ).fetchall()
        return {str(r["column_name"]) for r in rows}
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def add_missing_columns(conn: Any, table: str, columns: list[tuple[str, str]]) -> None:
    existing = table_columns(conn, table)
    dialect = getattr(conn, "dialect", "sqlite")
    for name, decl in columns:
        if name not in existing:
            ddl = translate_sql_for_postgres(decl) if dialect == "postgres" else decl
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
    if dialect == "postgres":
        conn.commit()


def db_identity(conn: Any) -> str:
    if hasattr(conn, "db_key"):
        return str(conn.db_key)
    try:
        return str(conn.execute("PRAGMA database_list").fetchone()[2])
    except Exception:
        return "default"


def open_db_connection(settings: Any = None) -> DBConnection:
    """按配置打开 SQLite 或 PostgreSQL 连接。"""
    settings = settings or get_settings()
    if settings.is_postgres:
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError(
                "已配置 PostgreSQL（DATABASE_URL），但缺少 psycopg 依赖，请执行 pip install 'psycopg[binary]>=3.2.0'"
            ) from exc
        raw = psycopg.connect(settings.database_url, connect_timeout=10)
        return DBConnection(raw, dialect="postgres", db_key=f"pg:{settings.database_url}")

    path = Path(settings.prediction_db)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw_sqlite = sqlite3.connect(str(path), timeout=30.0)
    raw_sqlite.row_factory = sqlite3.Row
    raw_sqlite.execute("PRAGMA busy_timeout = 15000")
    raw_sqlite.execute("PRAGMA foreign_keys = ON")
    return DBConnection(raw_sqlite, dialect="sqlite", db_key=str(path.resolve()))
