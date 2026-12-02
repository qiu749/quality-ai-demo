"""质量知识库：上传、查看、删除、检索（带 RBAC 权限、场景隔离与有界 PDF 解析并发池）。不写 MOM。"""

from __future__ import annotations

import asyncio
import logging
import threading
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse

from app.api.envelope import fail, ok
from app.config import get_settings
from app.constants import COPILOT_DISCLAIMER
from app.core.auth import (
    PERM_KNOWLEDGE_MANAGE_ALL,
    PERM_KNOWLEDGE_READ,
    PERM_KNOWLEDGE_WRITE,
    AuthUser,
    ensure_scenario_access,
    record_audit,
    require_perm,
)
from app.core.knowledge.search import search_knowledge
from app.db import knowledge as store

logger = logging.getLogger(__name__)
router = APIRouter(tags=["knowledge"])

_DOC_PARSE_SEM: threading.Semaphore | None = None
_DOC_SEM_LOCK = threading.Lock()


def _doc_semaphore() -> threading.Semaphore:
    global _DOC_PARSE_SEM
    if _DOC_PARSE_SEM is None:
        with _DOC_SEM_LOCK:
            if _DOC_PARSE_SEM is None:
                cap = max(1, int(get_settings().max_doc_concurrency or 2))
                _DOC_PARSE_SEM = threading.Semaphore(cap)
    return _DOC_PARSE_SEM


def _run_parse_bounded(**kwargs):
    sem = _doc_semaphore()
    with sem:
        return store.create_upload(**kwargs)


@router.get("/knowledge/documents")
def knowledge_list(
    scenario: str | None = Query(default=None),
    doc_type: str | None = Query(default=None),
    source: str | None = Query(default=None),
    q: str | None = Query(default=None),
    user: AuthUser = Depends(require_perm(PERM_KNOWLEDGE_READ)),
):
    if scenario and scenario not in store.SCENES:
        return fail("场景必须是 led、smt 或 general")
    if scenario:
        ensure_scenario_access(user, scenario)
    records = store.list_documents(scenario=scenario or None, doc_type=doc_type or None, source=source or None, q=q)
    if user.auth_enabled and not user.is_admin:
        records = [r for r in records if user.can_access_scenario(r.get("scenario"))]
    return ok({"records": records, "total": len(records)}, disclaimer=COPILOT_DISCLAIMER)


@router.get("/knowledge/documents/{doc_id}/original")
def knowledge_original(doc_id: str, user: AuthUser = Depends(require_perm(PERM_KNOWLEDGE_READ))):
    doc = store.get_document(doc_id)
    if doc:
        ensure_scenario_access(user, doc.get("scenario"))
    resolved = store.resolve_original(doc_id)
    if not resolved:
        return fail("文档不存在或没有可下载原文", status_code=404)
    path, filename = resolved
    media = "application/pdf" if path.suffix.lower() == ".pdf" else "text/plain; charset=utf-8"
    quoted = quote(filename)
    return FileResponse(
        path,
        media_type=media,
        filename=filename,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quoted}"},
    )


@router.get("/knowledge/documents/{doc_id}/assets/{kind}/{name}")
def knowledge_asset(doc_id: str, kind: str, name: str, user: AuthUser = Depends(require_perm(PERM_KNOWLEDGE_READ))):
    doc = store.get_document(doc_id)
    if doc:
        ensure_scenario_access(user, doc.get("scenario"))
    path = store.resolve_asset(doc_id, kind, name)
    if not path:
        return fail("资源不存在", status_code=404)
    suffix = path.suffix.lower()
    media = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(suffix, "application/octet-stream")
    return FileResponse(path, media_type=media)


@router.get("/knowledge/documents/{doc_id}")
def knowledge_detail(doc_id: str, user: AuthUser = Depends(require_perm(PERM_KNOWLEDGE_READ))):
    item = store.get_document(doc_id)
    if not item:
        return fail("文档不存在", status_code=404)
    ensure_scenario_access(user, item.get("scenario"))
    return ok(item, disclaimer=COPILOT_DISCLAIMER)


@router.post("/knowledge/documents")
async def knowledge_upload(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(default=""),
    scenario: str = Form(...),
    doc_type: str = Form(default="other"),
    user: AuthUser = Depends(require_perm(PERM_KNOWLEDGE_WRITE)),
):
    from app.core.knowledge.parse import MAX_UPLOAD_BYTES

    ensure_scenario_access(user, scenario)
    chunks: list[bytes] = []
    total = 0
    while True:
        part = await file.read(1024 * 1024)
        if not part:
            break
        total += len(part)
        if total > MAX_UPLOAD_BYTES:
            return fail(f"文件过大，单文件上限 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB", status_code=413)
        chunks.append(part)
    raw = b"".join(chunks)
    try:
        item = await asyncio.to_thread(
            _run_parse_bounded,
            title=title,
            scenario=scenario,
            doc_type=doc_type,
            filename=file.filename or "untitled.md",
            content=raw,
        )
    except ValueError as exc:
        return fail(str(exc), status_code=400)
    except Exception as exc:  # noqa: BLE001
        logger.exception("知识文档解析失败")
        return fail(f"文档解析或入库失败（{exc.__class__.__name__}），请检查文件是否损坏", status_code=422)
    if user.auth_enabled:
        record_audit(
            user,
            action="knowledge.upload",
            resource_type="knowledge_document",
            resource_id=item.get("id"),
            detail={"title": item.get("title"), "scenario": scenario},
            request=request,
        )
    return ok(item, message="已上传知识文档", disclaimer=COPILOT_DISCLAIMER)


@router.delete("/knowledge/documents/{doc_id}")
def knowledge_delete(
    doc_id: str,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_KNOWLEDGE_WRITE)),
):
    existing = store.get_document(doc_id)
    if not existing:
        return fail("文档不存在", status_code=404)
    ensure_scenario_access(user, existing.get("scenario"))
    if user.auth_enabled and not user.has_perm(PERM_KNOWLEDGE_MANAGE_ALL):
        creator = existing.get("created_by")
        if creator and creator != user.username:
            return fail("仅上传人或质量主管及以上可删除该知识文档", status_code=403)
    error = store.delete_document(doc_id)
    if error == "文档不存在":
        return fail(error, status_code=404)
    if error:
        return fail(error, status_code=400)
    if user.auth_enabled:
        record_audit(user, action="knowledge.delete", resource_type="knowledge_document", resource_id=doc_id, request=request)
    return ok({"id": doc_id}, message="已删除", disclaimer=COPILOT_DISCLAIMER)


@router.get("/knowledge/search")
def knowledge_search(
    q: str = Query(default=""),
    scenario: str = Query(default="led"),
    top_k: int = Query(default=8, ge=1, le=20),
    user: AuthUser = Depends(require_perm(PERM_KNOWLEDGE_READ)),
):
    ensure_scenario_access(user, scenario)
    items = search_knowledge(query=q, scenario=scenario, top_k=top_k)
    clean_items = [{k: v for k, v in item.items() if k != "text"} for item in items]
    return ok({"records": clean_items, "total": len(clean_items)}, disclaimer=COPILOT_DISCLAIMER)
