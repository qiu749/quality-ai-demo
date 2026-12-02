"""Skill 技能库管理、创建与安装接口（标准 SKILL.md 兼容，只写本地独立库与 data/skills）。"""

from __future__ import annotations

import asyncio
import hmac
from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.envelope import fail, ok
from app.config import get_settings
from app.constants import COPILOT_DISCLAIMER
from app.core.auth import (
    PERM_SKILL_SCRIPTS_ADMIN,
    PERM_SKILL_USE,
    PERM_SKILL_WRITE_SOP,
    AuthUser,
    record_audit,
    require_perm,
)
from app.core.agent.skills import (
    MAX_SKILL_BYTES,
    SkillValidationError,
    delete_user_skill,
    ensure_skills_seeded,
    fetch_skill_from_url,
    generate_skill_draft,
    inspect_skill_zip,
    install_skill_from_markdown,
    install_skill_from_url,
    install_skill_from_zip,
    parse_skill_markdown,
    render_skill_markdown,
    revoke_skill_scripts,
    update_user_skill,
)
from app.db import copilot as store

router = APIRouter(tags=["skills"])


class SkillCreateRequest(BaseModel):
    name: str | None = None
    title: str | None = None
    description: str | None = None
    scenario: str = "led"
    triggers: list[str] = Field(default_factory=list)
    recommended_tools: list[str] = Field(default_factory=list)
    version: str = "1.0.0"
    body: str | None = None
    content_md: str | None = None
    overwrite: bool = False


class SkillUpdateRequest(BaseModel):
    title: str | None = None
    description: str | None = None
    scenario: str | None = None
    triggers: list[str] | None = None
    recommended_tools: list[str] | None = None
    version: str | None = None
    body: str | None = None
    content_md: str | None = None
    enabled: bool | None = None


class SkillUrlRequest(BaseModel):
    url: str = Field(..., min_length=8)
    overwrite: bool = False


class SkillMarkdownPreviewRequest(BaseModel):
    content_md: str = Field(..., min_length=1)


class SkillGenerateRequest(BaseModel):
    goal: str = Field(..., min_length=2, max_length=500)
    scenario: str = "led"


async def _read_upload_limited(upload: UploadFile, max_bytes: int = MAX_SKILL_BYTES) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise SkillValidationError(f"上传文件超过 {max_bytes // (1024 * 1024)}MB 上限")
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/skills")
def list_skills_api(
    scenario: str | None = None,
    source: str | None = None,
    include_disabled: bool = True,
    q: str | None = None,
    _user: AuthUser = Depends(require_perm(PERM_SKILL_USE)),
):
    ensure_skills_seeded()
    records = store.list_skills(
        scenario=scenario or None,
        source=source or None,
        include_disabled=include_disabled,
        include_content=False,
        q=q or None,
    )
    return ok(
        {
            "records": records,
            "total": len(records),
            "overview": store.skill_overview(),
        },
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.get("/skills/{name}")
def get_skill_api(name: str, _user: AuthUser = Depends(require_perm(PERM_SKILL_USE))):
    ensure_skills_seeded()
    item = store.get_skill(name, include_content=True)
    if not item:
        return fail("技能不存在", status_code=404)
    return ok(item, disclaimer=COPILOT_DISCLAIMER)


@router.get("/skills/{name}/export")
def export_skill_api(name: str, _user: AuthUser = Depends(require_perm(PERM_SKILL_USE))):
    ensure_skills_seeded()
    item = store.get_skill(name, include_content=True)
    if not item:
        return fail("技能不存在", status_code=404)
    return Response(
        content=item["content_md"],
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{item["name"]}-SKILL.md"'},
    )


@router.post("/skills")
def create_skill_api(
    req: SkillCreateRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SKILL_WRITE_SOP)),
):
    try:
        if req.content_md and req.content_md.strip():
            saved = install_skill_from_markdown(
                req.content_md,
                source="created",
                fallback_name=req.name or "",
                overwrite=req.overwrite,
            )
        else:
            if not (req.name or "").strip():
                return fail("请填写技能标识 name（英文小写与连字符，如 my-audit-sop）", status_code=400)
            if not (req.body or "").strip():
                return fail("请填写技能 SOP 正文", status_code=400)
            raw_md = render_skill_markdown(
                name=req.name.strip().lower(),
                title=(req.title or req.name).strip(),
                description=(req.description or req.title or req.name).strip(),
                scenario=req.scenario,
                triggers=req.triggers,
                recommended_tools=req.recommended_tools,
                version=req.version,
                body=req.body.strip(),
            )
            saved = install_skill_from_markdown(
                raw_md,
                source="created",
                overwrite=req.overwrite,
            )
    except SkillValidationError as exc:
        return fail(str(exc), status_code=400)
    return ok(saved, message=f"已保存技能「{saved['title']}」", disclaimer=COPILOT_DISCLAIMER)


@router.post("/skills/preview/markdown")
def preview_skill_markdown_api(req: SkillMarkdownPreviewRequest):
    try:
        parsed = parse_skill_markdown(req.content_md)
        exists = store.get_skill(parsed["name"]) is not None
        is_builtin = bool(exists and (store.get_skill(parsed["name"]) or {}).get("source") == "builtin")
    except SkillValidationError as exc:
        return fail(str(exc), status_code=400)
    return ok(
        {"parsed": parsed, "exists": exists, "is_builtin": is_builtin, "warnings": []},
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.post("/skills/preview/url")
async def preview_skill_url_api(req: SkillUrlRequest):
    try:
        fetched = await asyncio.to_thread(fetch_skill_from_url, req.url)
        parsed = fetched["parsed"]
        existing = store.get_skill(parsed["name"])
    except SkillValidationError as exc:
        return fail(str(exc), status_code=400)
    return ok(
        {
            "parsed": parsed,
            "url": fetched["url"],
            "exists": existing is not None,
            "is_builtin": bool(existing and existing.get("source") == "builtin"),
            "warnings": fetched["warnings"],
        },
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.post("/skills/install/url")
async def install_skill_url_api(
    req: SkillUrlRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SKILL_WRITE_SOP)),
):
    try:
        saved = await asyncio.to_thread(install_skill_from_url, req.url, overwrite=req.overwrite)
    except SkillValidationError as exc:
        return fail(str(exc), status_code=400)
    if user.auth_enabled:
        record_audit(user, action="skill.install_url", resource_type="skill", resource_id=saved.get("name"), request=request)
    return ok(saved, message=f"已从链接安装技能「{saved['title']}」", disclaimer=COPILOT_DISCLAIMER)


@router.post("/skills/preview/upload")
async def preview_skill_upload_api(
    file: UploadFile = File(...),
    _user: AuthUser = Depends(require_perm(PERM_SKILL_WRITE_SOP)),
):
    filename = file.filename or "SKILL.md"
    try:
        raw = await _read_upload_limited(file)
        if filename.lower().endswith(".zip"):
            inspected = await asyncio.to_thread(inspect_skill_zip, raw, filename=filename)
            parsed = inspected["parsed"]
            warnings = inspected["warnings"]
            refs = sorted(inspected["references"].keys())
            script_files = inspected["script_files"]
        else:
            parsed = parse_skill_markdown(
                raw.decode("utf-8", errors="replace"),
                fallback_name="" if filename.lower() == "skill.md" else filename.rsplit(".", 1)[0],
            )
            warnings = []
            refs = []
            script_files = []
        existing = store.get_skill(parsed["name"])
    except SkillValidationError as exc:
        return fail(str(exc), status_code=400)
    return ok(
        {
            "parsed": parsed,
            "filename": filename,
            "exists": existing is not None,
            "is_builtin": bool(existing and existing.get("source") == "builtin"),
            "warnings": warnings,
            "reference_files": refs,
            "script_files": script_files,
        },
        disclaimer=COPILOT_DISCLAIMER,
    )


def _check_admin_token(x_admin_token: str | None) -> str | None:
    """当环境变量配置了 ADMIN_API_TOKEN 时，校验 X-Admin-Token 请求头；未配置时本机模式自动放行。"""
    expected = (get_settings().admin_api_token or "").strip()
    if not expected:
        return None
    provided = (x_admin_token or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        return "该操作受管理员令牌保护，请在请求头提供有效的 X-Admin-Token"
    return None


@router.post("/skills/install/upload")
async def install_skill_upload_api(
    request: Request,
    file: UploadFile = File(...),
    overwrite: bool = Form(False),
    allow_scripts: bool = Form(False),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
    user: AuthUser = Depends(require_perm(PERM_SKILL_WRITE_SOP)),
):
    if allow_scripts:
        if user.auth_enabled and not user.has_perm(PERM_SKILL_SCRIPTS_ADMIN):
            return fail("仅系统管理员可授权安装包含可执行脚本的技能包", status_code=403)
        err = _check_admin_token(x_admin_token)
        if err:
            return fail(err, status_code=403)
    filename = file.filename or "SKILL.md"
    try:
        raw = await _read_upload_limited(file)
        if filename.lower().endswith(".zip"):
            saved = await asyncio.to_thread(
                install_skill_from_zip,
                raw,
                filename=filename,
                overwrite=overwrite,
                allow_scripts=allow_scripts,
            )
        else:
            text = raw.decode("utf-8", errors="replace")
            fallback = "" if filename.lower() == "skill.md" else filename.rsplit(".", 1)[0]
            saved = install_skill_from_markdown(
                text,
                source="installed_file",
                source_ref=filename,
                fallback_name=fallback,
                overwrite=overwrite,
            )
    except SkillValidationError as exc:
        return fail(str(exc), status_code=400)
    return ok(saved, message=f"已安装技能「{saved['title']}」", disclaimer=COPILOT_DISCLAIMER)


@router.post("/skills/{name}/revoke-scripts")
def revoke_skill_scripts_api(
    name: str,
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
    user: AuthUser = Depends(require_perm(PERM_SKILL_SCRIPTS_ADMIN)),
):
    err = _check_admin_token(x_admin_token)
    if err:
        return fail(err, status_code=403)
    updated = revoke_skill_scripts(name)
    if not updated:
        return fail("技能不存在", status_code=404)
    if user.auth_enabled:
        record_audit(user, action="skill.revoke_scripts", resource_type="skill", resource_id=name, request=request)
    return ok(updated, message=f"已撤销技能「{updated['title']}」的脚本授权并清理脚本文件", disclaimer=COPILOT_DISCLAIMER)


@router.post("/skills/generate")
async def generate_skill_api(
    req: SkillGenerateRequest,
    _user: AuthUser = Depends(require_perm(PERM_SKILL_WRITE_SOP)),
):
    try:
        draft = await asyncio.to_thread(generate_skill_draft, goal=req.goal, scenario=req.scenario)
    except SkillValidationError as exc:
        return fail(str(exc), status_code=400)
    return ok(draft, message="已生成技能草稿，请审核微调后保存", disclaimer=COPILOT_DISCLAIMER)


@router.patch("/skills/{name}")
def update_skill_api(
    name: str,
    req: SkillUpdateRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SKILL_WRITE_SOP)),
):
    try:
        updated = update_user_skill(name, req.model_dump(exclude_none=True))
    except SkillValidationError as exc:
        return fail(str(exc), status_code=400)
    if not updated:
        return fail("技能不存在", status_code=404)
    if user.auth_enabled:
        record_audit(user, action="skill.update", resource_type="skill", resource_id=name, request=request)
    return ok(updated, message=f"已更新技能「{updated['title']}」", disclaimer=COPILOT_DISCLAIMER)


@router.delete("/skills/{name}")
def delete_skill_api(
    name: str,
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
    user: AuthUser = Depends(require_perm(PERM_SKILL_WRITE_SOP)),
):
    err = _check_admin_token(x_admin_token)
    if err:
        return fail(err, status_code=403)
    try:
        removed = delete_user_skill(name)
    except SkillValidationError as exc:
        return fail(str(exc), status_code=400)
    if not removed:
        return fail("技能不存在", status_code=404)
    if user.auth_enabled:
        record_audit(user, action="skill.delete", resource_type="skill", resource_id=name, request=request)
    return ok({"deleted": name}, message="已删除技能", disclaimer=COPILOT_DISCLAIMER)
