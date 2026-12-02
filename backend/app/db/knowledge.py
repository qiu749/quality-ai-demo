"""质量知识文档元数据。文件在 knowledge_dir，库表只存登记信息。"""

from __future__ import annotations

import re
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.core.knowledge.parse import (
    ALLOWED_EXT,
    MAX_UPLOAD_BYTES,
    load_manifest,
    parse_pdf_to_dir,
    parse_text_bytes,
    rewrite_asset_urls,
    sniff_kind,
)
from app.db.predictions import connect
from app.timeutil import to_shanghai_iso

SOURCE_BUILTIN = "builtin_demo"
SOURCE_USER = "user_upload"
SCENES = ("led", "smt", "general")
DOC_TYPES = ("sop", "standard", "case", "other")

BUILTIN_DOCS = [
    {
        "id": "builtin-led-sop",
        "rel_path": "led/sop.md",
        "scenario": "led",
        "doc_type": "sop",
        "title": "DEMO 场景知识：LED 封装拉力/推力解读",
    },
    {
        "id": "builtin-led-cases",
        "rel_path": "led/cases.md",
        "scenario": "led",
        "doc_type": "case",
        "title": "DEMO 案例集：LED 封装拉力/推力诊断示例",
    },
    {
        "id": "builtin-smt-sop",
        "rel_path": "smt/sop.md",
        "scenario": "smt",
        "doc_type": "sop",
        "title": "DEMO 场景知识：SMT 质量分析排查方向",
    },
    {
        "id": "builtin-smt-cases",
        "rel_path": "smt/cases.md",
        "scenario": "smt",
        "doc_type": "case",
        "title": "DEMO 案例集：SMT 质量分析示例",
    },
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge_documents (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    scenario TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    source TEXT NOT NULL,
    filename TEXT NOT NULL,
    rel_path TEXT NOT NULL UNIQUE,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    deletable INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    mime_type TEXT,
    media_kind TEXT,
    page_count INTEGER NOT NULL DEFAULT 0,
    parse_status TEXT,
    has_tables INTEGER NOT NULL DEFAULT 0,
    has_figures INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_knowledge_scene ON knowledge_documents(scenario, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_knowledge_source ON knowledge_documents(source);
"""

_NEW_COLUMNS = {
    "mime_type": "TEXT",
    "media_kind": "TEXT",
    "page_count": "INTEGER NOT NULL DEFAULT 0",
    "parse_status": "TEXT",
    "has_tables": "INTEGER NOT NULL DEFAULT 0",
    "has_figures": "INTEGER NOT NULL DEFAULT 0",
}

SCENARIO_LABELS = {"led": "LED 封装", "smt": "SMT", "general": "通用质量知识"}
TYPE_LABELS = {"sop": "SOP", "standard": "检验标准", "case": "历史案例", "other": "其他"}
SOURCE_LABELS = {SOURCE_BUILTIN: "DEMO", SOURCE_USER: "用户上传"}
KIND_LABELS = {"pdf": "PDF", "markdown": "Markdown", "text": "文本"}


def knowledge_root() -> Path:
    path = Path(get_settings().knowledge_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def uploads_root() -> Path:
    root = knowledge_root() / "uploads"
    for scene in SCENES:
        (root / scene).mkdir(parents=True, exist_ok=True)
    return root


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_INIT_PATHS: set[str] = set()
_INIT_LOCK = __import__("threading").Lock()


def _ensure(conn: sqlite3.Connection) -> None:
    key = str(conn.execute("PRAGMA database_list").fetchone()[2])
    if key in _INIT_PATHS:
        return
    with _INIT_LOCK:
        if key not in _INIT_PATHS:
            conn.executescript(SCHEMA)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(knowledge_documents)").fetchall()}
            for name, typ in _NEW_COLUMNS.items():
                if name not in cols:
                    conn.execute(f"ALTER TABLE knowledge_documents ADD COLUMN {name} {typ}")
            _INIT_PATHS.add(key)


def _connect() -> sqlite3.Connection:
    conn = connect()
    _ensure(conn)
    return conn


def _row(row: sqlite3.Row | None, *, content: str | None = None, extras: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    item["deletable"] = bool(item.get("deletable"))
    item["has_tables"] = bool(item.get("has_tables"))
    item["has_figures"] = bool(item.get("has_figures"))
    item["scenario_label"] = SCENARIO_LABELS.get(item.get("scenario") or "", item.get("scenario"))
    item["type_label"] = TYPE_LABELS.get(item.get("doc_type") or "", item.get("doc_type"))
    item["source_label"] = SOURCE_LABELS.get(item.get("source") or "", item.get("source"))
    item["media_kind"] = _infer_media_kind(item)
    item["kind_label"] = KIND_LABELS.get(item["media_kind"], item["media_kind"] or "—")
    item["mime_type"] = item.get("mime_type") or _infer_mime(item)
    item["page_count"] = int(item.get("page_count") or 0)
    item["parse_status"] = item.get("parse_status") or "ok"
    item["created_at_shanghai"] = to_shanghai_iso(item.get("created_at"))
    item["updated_at_shanghai"] = to_shanghai_iso(item.get("updated_at"))
    if content is not None:
        item["content"] = content
    if extras:
        item.update(extras)
    return item


def _infer_media_kind(item: dict[str, Any]) -> str:
    kind = (item.get("media_kind") or "").strip().lower()
    if kind in KIND_LABELS:
        return kind
    ext = Path(item.get("filename") or item.get("rel_path") or "").suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext == ".txt":
        return "text"
    return "markdown"


def _infer_mime(item: dict[str, Any]) -> str:
    kind = _infer_media_kind(item)
    if kind == "pdf":
        return "application/pdf"
    if kind == "text":
        return "text/plain"
    return "text/markdown"


def document_dir(rel_path: str) -> Path | None:
    """用户上传 PDF 目录；单文件 md/txt 返回 None。"""
    rel = (rel_path or "").replace("\\", "/")
    if not rel.startswith("uploads/"):
        return None
    path = knowledge_root() / rel
    if path.name == "original.pdf" and path.parent.is_dir():
        return path.parent
    if path.is_dir():
        return path
    return None


def _title_from_text(raw: str, fallback: str) -> str:
    for line in (raw or "").splitlines():
        line = line.strip()
        if line.startswith("#"):
            return re.sub(r"^#+\s*", "", line).strip() or fallback
        if line:
            return line[:80]
    return fallback


def seed_builtin_documents() -> None:
    """把内置演示文档登记进库，可查看可检索，不可删除。"""
    root = knowledge_root()
    now = _now()
    conn = _connect()
    try:
        for meta in BUILTIN_DOCS:
            path = root / meta["rel_path"]
            if not path.is_file():
                continue
            size = path.stat().st_size
            mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            title = meta["title"]
            try:
                title = _title_from_text(path.read_text(encoding="utf-8"), meta["title"]) or meta["title"]
            except OSError:
                pass
            existing = conn.execute("SELECT id FROM knowledge_documents WHERE id = ? OR rel_path = ?", (meta["id"], meta["rel_path"])).fetchone()
            if existing:
                conn.execute(
                    """UPDATE knowledge_documents
                       SET title=?, scenario=?, doc_type=?, source=?, filename=?, rel_path=?, size_bytes=?, deletable=0, updated_at=?,
                           mime_type=?, media_kind=?, page_count=0, parse_status='ok', has_tables=0, has_figures=0
                       WHERE id=?""",
                    (title, meta["scenario"], meta["doc_type"], SOURCE_BUILTIN, path.name, meta["rel_path"], size, mtime,
                     "text/markdown", "markdown", existing["id"] if existing["id"] else meta["id"]),
                )
            else:
                conn.execute(
                    """INSERT INTO knowledge_documents(id, title, scenario, doc_type, source, filename, rel_path, size_bytes, deletable, created_at, updated_at, mime_type, media_kind, page_count, parse_status, has_tables, has_figures)
                       VALUES (?,?,?,?,?,?,?,?,0,?,?,?,?,0,'ok',0,0)""",
                    (meta["id"], title, meta["scenario"], meta["doc_type"], SOURCE_BUILTIN, path.name, meta["rel_path"], size, now, mtime, "text/markdown", "markdown"),
                )
        conn.commit()
    finally:
        conn.close()


def list_documents(
    *,
    scenario: str | None = None,
    doc_type: str | None = None,
    source: str | None = None,
    q: str | None = None,
) -> list[dict[str, Any]]:
    seed_builtin_documents()
    conn = _connect()
    try:
        sql = "SELECT * FROM knowledge_documents WHERE 1=1"
        args: list[Any] = []
        if scenario:
            sql += " AND scenario = ?"
            args.append(scenario)
        if doc_type:
            sql += " AND doc_type = ?"
            args.append(doc_type)
        if source:
            sql += " AND source = ?"
            args.append(source)
        if q and q.strip():
            sql += " AND (title LIKE ? OR filename LIKE ?)"
            like = f"%{q.strip()}%"
            args.extend([like, like])
        sql += " ORDER BY source ASC, updated_at DESC, title ASC"
        rows = conn.execute(sql, args).fetchall()
        return [_row(r) for r in rows if r]
    finally:
        conn.close()


def get_document(doc_id: str) -> dict[str, Any] | None:
    seed_builtin_documents()
    conn = _connect()
    try:
        row = conn.execute("SELECT * FROM knowledge_documents WHERE id = ?", (doc_id,)).fetchone()
        if not row:
            return None
        root = knowledge_root()
        path = root / row["rel_path"]
        folder = document_dir(row["rel_path"])
        content = ""
        extras: dict[str, Any] = {"pages": [], "tables": [], "figures": [], "warnings": []}
        if folder and (folder / "content.md").is_file():
            content = (folder / "content.md").read_text(encoding="utf-8")
            manifest = load_manifest(folder) or {}
            extras["pages"] = _public_pages(doc_id, manifest.get("pages") or [])
            extras["tables"] = manifest.get("tables") or []
            extras["figures"] = _public_figures(doc_id, manifest.get("figures") or [])
            extras["warnings"] = manifest.get("warnings") or []
            extras["ocr_used"] = bool(manifest.get("ocr_used"))
            extras["ocr_available"] = bool(manifest.get("ocr_available"))
            extras["ocr_skipped_pages"] = manifest.get("ocr_skipped_pages") or []
            content = rewrite_asset_urls(content, doc_id)
            extras["original_url"] = f"/api/knowledge/documents/{doc_id}/original"
        elif path.is_file() and path.suffix.lower() != ".pdf":
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                content = ""
        elif path.is_file() and path.suffix.lower() == ".pdf":
            extras["original_url"] = f"/api/knowledge/documents/{doc_id}/original"
        return _row(row, content=content, extras=extras)
    finally:
        conn.close()


def _public_pages(doc_id: str, pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for page in pages:
        item = dict(page)
        rel = (item.get("preview") or "").replace("\\", "/").lstrip("/")
        item["preview_url"] = f"/api/knowledge/documents/{doc_id}/assets/{rel}" if rel else ""
        out.append(item)
    return out


def _public_figures(doc_id: str, figures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for fig in figures:
        item = dict(fig)
        rel = (item.get("path") or "").replace("\\", "/").lstrip("/")
        item["url"] = f"/api/knowledge/documents/{doc_id}/assets/{rel}" if rel else ""
        out.append(item)
    return out


def resolve_asset(doc_id: str, kind: str, name: str) -> Path | None:
    """解析文档资产路径，防止目录穿越。"""
    if kind not in {"pages", "figures"}:
        return None
    if not name or "/" in name or "\\" in name or name in {".", ".."}:
        return None
    if not re.fullmatch(r"[A-Za-z0-9._\-]+", name):
        return None
    conn = _connect()
    try:
        row = conn.execute("SELECT rel_path FROM knowledge_documents WHERE id = ?", (doc_id,)).fetchone()
        if not row:
            return None
        folder = document_dir(row["rel_path"])
        if not folder:
            return None
        path = (folder / kind / name).resolve()
        if folder.resolve() not in path.parents:
            return None
        return path if path.is_file() else None
    finally:
        conn.close()


def resolve_original(doc_id: str) -> tuple[Path, str] | None:
    conn = _connect()
    try:
        row = conn.execute("SELECT * FROM knowledge_documents WHERE id = ?", (doc_id,)).fetchone()
        if not row:
            return None
        path = knowledge_root() / row["rel_path"]
        if not path.is_file():
            return None
        return path, row["filename"] or path.name
    finally:
        conn.close()


def get_by_rel_path(rel_path: str) -> dict[str, Any] | None:
    conn = _connect()
    try:
        row = conn.execute("SELECT * FROM knowledge_documents WHERE rel_path = ?", (rel_path,)).fetchone()
        return _row(row) if row else None
    finally:
        conn.close()


def create_upload(*, title: str, scenario: str, doc_type: str, filename: str, content: bytes) -> dict[str, Any]:
    seed_builtin_documents()
    scenario = (scenario or "").strip().lower()
    doc_type = (doc_type or "other").strip().lower()
    if scenario not in SCENES:
        raise ValueError("场景必须是 LED 封装、SMT 或通用质量知识")
    if doc_type not in DOC_TYPES:
        raise ValueError("文档类型无效")
    name = Path(filename or "untitled.md").name
    ext = Path(name).suffix.lower()
    kind = sniff_kind(name, content)
    if kind == "pdf" and ext != ".pdf":
        ext = ".pdf"
        name = Path(name).stem + ".pdf"
    if not ext:
        ext = ".pdf" if kind == "pdf" else ".md"
        name = f"{name}{ext}"
    if ext not in ALLOWED_EXT:
        raise ValueError("仅支持上传 PDF、Markdown 或 TXT 文件")
    if not content:
        raise ValueError("文件内容不能为空")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError(f"文件不能超过 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    doc_id = uuid.uuid4().hex
    safe_name = re.sub(r"[^\w.\u4e00-\u9fff\-]+", "_", name).strip("._") or f"{doc_id}{ext}"
    if not Path(safe_name).suffix:
        safe_name += ext

    if kind == "pdf":
        rel = f"uploads/{scenario}/{doc_id}/original.pdf"
        folder = knowledge_root() / f"uploads/{scenario}/{doc_id}"
        try:
            parsed = parse_pdf_to_dir(content, folder, original_name=safe_name)
        except ValueError:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        title = (title or "").strip() or parsed.title_hint or Path(safe_name).stem
        size_bytes = (folder / "original.pdf").stat().st_size
        media_kind = "pdf"
        mime_type = "application/pdf"
        page_count = parsed.page_count
        parse_status = parsed.parse_status
        has_tables = int(parsed.has_tables)
        has_figures = int(parsed.has_figures)
    else:
        parsed = parse_text_bytes(safe_name, content)
        title = (title or "").strip() or parsed.title_hint or Path(safe_name).stem
        rel = f"uploads/{scenario}/{doc_id}{ext}"
        path = knowledge_root() / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(parsed.content_md, encoding="utf-8")
        size_bytes = path.stat().st_size
        media_kind = parsed.media_kind
        mime_type = parsed.mime_type
        page_count = 0
        parse_status = "ok"
        has_tables = 0
        has_figures = 0

    now = _now()
    conn = _connect()
    try:
        conn.execute(
            """INSERT INTO knowledge_documents(
                   id, title, scenario, doc_type, source, filename, rel_path, size_bytes, deletable, created_at, updated_at,
                   mime_type, media_kind, page_count, parse_status, has_tables, has_figures
               ) VALUES (?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?)""",
            (
                doc_id, title, scenario, doc_type, SOURCE_USER, safe_name, rel, size_bytes, now, now,
                mime_type, media_kind, page_count, parse_status, has_tables, has_figures,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    from app.core.knowledge.search import reload_knowledge
    from app.core.knowledge.vectors import ensure_vector_index

    reload_knowledge()
    try:
        ensure_vector_index()
    except Exception:
        pass
    return get_document(doc_id) or {}


def delete_document(doc_id: str) -> str | None:
    """成功返回 None，失败返回错误说明。用户文档会同时删除原文与抽取的页图。"""
    seed_builtin_documents()
    conn = _connect()
    try:
        row = conn.execute("SELECT * FROM knowledge_documents WHERE id = ?", (doc_id,)).fetchone()
        if not row:
            return "文档不存在"
        if row["source"] == SOURCE_BUILTIN or not row["deletable"]:
            return "内置 DEMO 文档不可删除"
        rel = str(row["rel_path"] or "").replace("\\", "/")
        path = knowledge_root() / rel
        conn.execute("DELETE FROM knowledge_documents WHERE id = ?", (doc_id,))
        conn.commit()
    finally:
        conn.close()
    if "uploads/" in rel:
        folder = document_dir(rel)
        try:
            if folder and folder.is_dir() and folder.resolve() != uploads_root().resolve():
                shutil.rmtree(folder, ignore_errors=True)
            elif path.is_file():
                path.unlink()
        except OSError:
            pass
    from app.core.knowledge.search import reload_knowledge
    from app.core.knowledge.vectors import delete_doc_vectors, ensure_vector_index

    try:
        delete_doc_vectors(doc_id)
    except Exception:
        pass
    reload_knowledge()
    try:
        ensure_vector_index()
    except Exception:
        pass
    return None
