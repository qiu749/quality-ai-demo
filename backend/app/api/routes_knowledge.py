"""质量知识库：上传、查看、删除、检索。不写 MOM。"""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import FileResponse

from app.api.envelope import fail, ok
from app.constants import COPILOT_DISCLAIMER
from app.core.knowledge.search import search_knowledge
from app.db import knowledge as store

logger = logging.getLogger(__name__)
router = APIRouter(tags=["knowledge"])


@router.get("/knowledge/documents")
def knowledge_list(
    scenario: str | None = Query(default=None),
    doc_type: str | None = Query(default=None),
    source: str | None = Query(default=None),
    q: str | None = Query(default=None),
):
    if scenario and scenario not in store.SCENES:
        return fail("场景必须是 led、smt 或 general")
    records = store.list_documents(scenario=scenario or None, doc_type=doc_type or None, source=source or None, q=q)
    return ok({"records": records, "total": len(records)}, disclaimer=COPILOT_DISCLAIMER)


@router.get("/knowledge/documents/{doc_id}/original")
def knowledge_original(doc_id: str):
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
def knowledge_asset(doc_id: str, kind: str, name: str):
    path = store.resolve_asset(doc_id, kind, name)
    if not path:
        return fail("资源不存在", status_code=404)
    suffix = path.suffix.lower()
    media = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(suffix, "application/octet-stream")
    return FileResponse(path, media_type=media)


@router.get("/knowledge/documents/{doc_id}")
def knowledge_detail(doc_id: str):
    item = store.get_document(doc_id)
    if not item:
        return fail("文档不存在", status_code=404)
    return ok(item, disclaimer=COPILOT_DISCLAIMER)


@router.post("/knowledge/documents")
async def knowledge_upload(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    scenario: str = Form(...),
    doc_type: str = Form(default="other"),
):
    from app.core.knowledge.parse import MAX_UPLOAD_BYTES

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
            store.create_upload,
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
    return ok(item, message="已上传知识文档", disclaimer=COPILOT_DISCLAIMER)


@router.delete("/knowledge/documents/{doc_id}")
def knowledge_delete(doc_id: str):
    error = store.delete_document(doc_id)
    if error == "文档不存在":
        return fail(error, status_code=404)
    if error:
        return fail(error, status_code=400)
    return ok({"id": doc_id}, message="已删除", disclaimer=COPILOT_DISCLAIMER)


@router.get("/knowledge/search")
def knowledge_search(
    q: str = Query(default=""),
    scenario: str = Query(default="led"),
    top_k: int = Query(default=8, ge=1, le=20),
):
    allowed = {"led", "smt", "general", "pull_force"}
    if scenario not in allowed:
        return fail("场景无效")
    raw = search_knowledge(scenario=scenario, query=q, top_k=top_k)
    hits = [{k: v for k, v in h.items() if k != "text"} for h in raw]
    return ok({"records": hits, "total": len(hits)}, disclaimer=COPILOT_DISCLAIMER)
