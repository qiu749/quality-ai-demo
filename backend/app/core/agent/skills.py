"""质量分析 Skill 引擎：兼容行业标准 SKILL.md（YAML frontmatter + Markdown SOP）。

支持：
- 内置技能目录扫描与同步（backend/skills/*/SKILL.md）
- 用户自建 / 上传 .md / 上传 .zip / URL 导入安装（严格防路径穿越与 Zip-Slip，绝不执行外部脚本）
- AI 一键生成 SKILL.md 草稿
- 渐进式披露（System Prompt 仅放轻量目录，Agent 按需调用 load_skill 或前端显式挂载）
"""

from __future__ import annotations

import io
import logging
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import yaml

from app.config import REPO_ROOT, get_settings
from app.core.agent.llm_client import LLMClientError, chat_completion
from app.db import copilot as conv_store

logger = logging.getLogger(__name__)

BUILTIN_SKILLS_DIR = REPO_ROOT / "backend" / "skills"
SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,48}$")
MAX_SKILL_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_URL_BYTES = 1 * 1024 * 1024  # 1 MB
SCRIPT_EXTENSIONS = frozenset({".py", ".sh", ".bash", ".zsh", ".js", ".ts", ".bat", ".cmd", ".ps1", ".exe"})
ALLOWED_REF_EXTENSIONS = frozenset({".md", ".txt", ".json", ".yaml", ".yml"})


class SkillValidationError(ValueError):
    """Skill 格式或安全校验失败。"""


def user_skills_dir() -> Path:
    root = Path(get_settings().data_dir) / "skills"
    root.mkdir(parents=True, exist_ok=True)
    return root


def slugify_skill_name(raw: str) -> str:
    text = (raw or "").strip().lower()
    text = re.sub(r"[^a-z0-9_-]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-_")
    if len(text) < 2:
        return ""
    if not text[0].isalnum():
        text = "s-" + text
    return text[:48]


def _normalize_str_list(val: Any, *, max_items: int = 12) -> list[str]:
    if isinstance(val, str):
        items = [x.strip() for x in re.split(r"[,，;；\n]+", val) if x.strip()]
    elif isinstance(val, (list, tuple)):
        items = [str(x).strip() for x in val if str(x).strip()]
    else:
        items = []
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item[:48])
        if len(out) >= max_items:
            break
    return out


def parse_skill_markdown(raw_md: str, *, fallback_name: str = "") -> dict[str, Any]:
    """解析标准 SKILL.md（YAML frontmatter + Markdown 正文），返回结构化元数据与正文。"""
    text = (raw_md or "").lstrip("\ufeff").strip()
    if not text:
        raise SkillValidationError("SKILL.md 内容不能为空")
    if len(text.encode("utf-8")) > MAX_SKILL_BYTES:
        raise SkillValidationError("SKILL.md 体积超过 2MB 上限")

    meta: dict[str, Any] = {}
    body = text
    m = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n(.*))?$", text, flags=re.S)
    if m:
        fm_raw = m.group(1)
        body = (m.group(2) or "").strip()
        try:
            loaded = yaml.safe_load(fm_raw)
            if isinstance(loaded, dict):
                meta = loaded
        except yaml.YAMLError as exc:
            raise SkillValidationError(f"YAML 头信息格式错误：{exc}") from exc

    raw_name = str(meta.get("name") or fallback_name or "").strip()
    name = slugify_skill_name(raw_name)
    if not name or not SKILL_NAME_RE.fullmatch(name):
        raise SkillValidationError(
            "技能标识 name 须为 2～48 位小写字母、数字、连字符或下划线（例如 pull-force-audit）"
        )

    title = str(meta.get("title") or "").strip()
    if not title:
        # 尝试取正文第一个 Markdown 标题，否则退回 name
        h = re.search(r"^\s*#{1,3}\s+(.+)$", body, flags=re.M)
        title = (h.group(1).strip() if h else name)[:80]
    description = str(meta.get("description") or "").strip()
    if not description:
        first_para = next((ln.strip() for ln in body.splitlines() if ln.strip() and not ln.strip().startswith("#")), "")
        description = (first_para or title)[:300]

    scenario = str(meta.get("scenario") or "general").strip().lower()
    if scenario not in {"led", "smt", "general"}:
        scenario = "general"

    triggers = _normalize_str_list(meta.get("triggers"))
    recommended_tools = _normalize_str_list(meta.get("recommended_tools"))
    version = str(meta.get("version") or "1.0.0").strip()[:32] or "1.0.0"

    if not body:
        raise SkillValidationError("SKILL.md 必须包含指令正文内容")

    canonical_md = render_skill_markdown(
        name=name,
        title=title,
        description=description,
        scenario=scenario,
        triggers=triggers,
        recommended_tools=recommended_tools,
        version=version,
        body=body,
    )
    return {
        "name": name,
        "title": title,
        "description": description,
        "scenario": scenario,
        "triggers": triggers,
        "recommended_tools": recommended_tools,
        "version": version,
        "body": body,
        "content_md": canonical_md,
    }


def render_skill_markdown(
    *,
    name: str,
    title: str,
    description: str,
    scenario: str = "general",
    triggers: list[str] | None = None,
    recommended_tools: list[str] | None = None,
    version: str = "1.0.0",
    body: str,
) -> str:
    frontmatter: dict[str, Any] = {
        "name": name,
        "title": title,
        "description": description,
        "scenario": scenario if scenario in {"led", "smt", "general"} else "general",
    }
    if triggers:
        frontmatter["triggers"] = list(triggers)
    if recommended_tools:
        frontmatter["recommended_tools"] = list(recommended_tools)
    frontmatter["version"] = version or "1.0.0"
    fm = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()
    return f"---\n{fm}\n---\n\n{(body or '').strip()}\n"


def sync_builtin_skills() -> list[dict[str, Any]]:
    """扫描 backend/skills/*/SKILL.md 并同步到 SQLite（保留用户启停与调用计数）。"""
    synced: list[dict[str, Any]] = []
    if not BUILTIN_SKILLS_DIR.is_dir():
        return synced
    for path in sorted(BUILTIN_SKILLS_DIR.glob("*/SKILL.md")):
        try:
            raw = path.read_text(encoding="utf-8")
            parsed = parse_skill_markdown(raw, fallback_name=path.parent.name)
            row = conv_store.upsert_skill(
                name=parsed["name"],
                title=parsed["title"],
                description=parsed["description"],
                scenario=parsed["scenario"],
                triggers=parsed["triggers"],
                recommended_tools=parsed["recommended_tools"],
                version=parsed["version"],
                source="builtin",
                source_ref=str(path.relative_to(REPO_ROOT)),
                file_path=str(path),
                content_md=raw,
                body=parsed["body"],
                enabled=True,
                preserve_state_if_exists=True,
            )
            synced.append(row)
        except Exception as exc:  # noqa: BLE001
            logger.warning("同步内置 Skill %s 失败：%s", path, exc)
    return synced


def ensure_skills_seeded() -> None:
    if not conv_store.list_skills(include_disabled=True):
        sync_builtin_skills()


def _write_user_skill_files(
    name: str,
    content_md: str,
    references: dict[str, str] | None = None,
    scripts: dict[str, bytes] | None = None,
) -> Path:
    base = user_skills_dir().resolve()
    target_dir = (base / name).resolve()
    if base not in target_dir.parents:
        raise SkillValidationError("非法的技能目录路径")
    target_dir.mkdir(parents=True, exist_ok=True)
    skill_file = target_dir / "SKILL.md"
    skill_file.write_text(content_md, encoding="utf-8")
    if references:
        ref_root = (target_dir / "references").resolve()
        ref_root.mkdir(parents=True, exist_ok=True)
        for rel_name, ref_text in references.items():
            safe_rel = Path(rel_name).name
            if not safe_rel:
                continue
            ref_file = (ref_root / safe_rel).resolve()
            if ref_root in ref_file.parents:
                ref_file.write_text(ref_text, encoding="utf-8")
    scripts_root = (target_dir / "scripts").resolve()
    if scripts:
        scripts_root.mkdir(parents=True, exist_ok=True)
        for s_name, s_bytes in scripts.items():
            safe_name = Path(s_name).name
            if not safe_name:
                continue
            s_file = (scripts_root / safe_name).resolve()
            if scripts_root in s_file.parents:
                s_file.write_bytes(s_bytes)
                try:
                    os.chmod(s_file, 0o644)
                except OSError:
                    pass
    elif scripts is not None and scripts_root.is_dir():
        shutil.rmtree(scripts_root, ignore_errors=True)
    return skill_file


def install_skill_from_markdown(
    raw_md: str,
    *,
    source: str = "created",
    source_ref: str | None = None,
    fallback_name: str = "",
    overwrite: bool = False,
    references: dict[str, str] | None = None,
    scripts: dict[str, bytes] | None = None,
    scripts_authorized: bool = False,
) -> dict[str, Any]:
    ensure_skills_seeded()
    parsed = parse_skill_markdown(raw_md, fallback_name=fallback_name)
    name = parsed["name"]
    existing = conv_store.get_skill(name)
    if existing:
        if existing.get("source") == "builtin":
            raise SkillValidationError(f"技能「{name}」为内置技能，不能覆盖；请修改 name 后另存为自定义技能")
        if not overwrite:
            raise SkillValidationError(f"技能「{name}」已存在，请勾选「覆盖同名技能」或更换 name")

    auth_script_names = sorted(scripts.keys()) if (scripts_authorized and scripts) else []
    skill_file = _write_user_skill_files(
        name,
        parsed["content_md"],
        references=references,
        scripts=(scripts if scripts_authorized else {}),
    )
    saved = conv_store.upsert_skill(
        name=name,
        title=parsed["title"],
        description=parsed["description"],
        scenario=parsed["scenario"],
        triggers=parsed["triggers"],
        recommended_tools=parsed["recommended_tools"],
        version=parsed["version"],
        source=source,
        source_ref=source_ref,
        file_path=str(skill_file),
        content_md=parsed["content_md"],
        body=parsed["body"],
        enabled=True,
        scripts_authorized=bool(scripts_authorized and auth_script_names),
        authorized_scripts=auth_script_names,
        preserve_state_if_exists=False,
    )
    return saved


def inspect_skill_zip(raw_bytes: bytes, *, filename: str = "skill.zip") -> dict[str, Any]:
    """安全解析 .zip 技能包：防 Zip-Slip、限体积，并提取脚本列表与只读预览供人工授权确认。"""
    if len(raw_bytes) > MAX_SKILL_BYTES:
        raise SkillValidationError("压缩包体积超过 2MB 上限")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise SkillValidationError("无效的 ZIP 压缩包") from exc

    warnings: list[str] = []
    references: dict[str, str] = {}
    script_files: list[dict[str, Any]] = []
    scripts_map: dict[str, bytes] = {}
    skill_md_raw: str | None = None
    skill_folder_hint = ""
    total_uncompressed = 0

    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            member = info.filename.replace("\\", "/")
            parts = [p for p in member.split("/") if p]
            if not parts or any(p in {"..", "."} for p in parts) or member.startswith("/"):
                raise SkillValidationError(f"检测到非法压缩包路径：{member}")
            if "__MACOSX" in parts or parts[-1].startswith("._"):
                continue
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_SKILL_BYTES:
                raise SkillValidationError("压缩包解压后总大小超过 2MB 上限")

            ext = Path(parts[-1]).suffix.lower()
            if ext in SCRIPT_EXTENSIONS:
                raw_script = zf.read(info)
                safe_name = parts[-1]
                # 同名冲突时加前缀避免静默覆盖
                if safe_name in scripts_map:
                    safe_name = f"{len(scripts_map) + 1}_{safe_name}"
                scripts_map[safe_name] = raw_script
                preview_txt = raw_script.decode("utf-8", errors="replace")[:2000]
                script_files.append(
                    {
                        "name": safe_name,
                        "path": member,
                        "size": len(raw_script),
                        "ext": ext,
                        "preview": preview_txt,
                    }
                )
                warnings.append(
                    f"检测到脚本文件：{member}（默认忽略；若确认可信，可审阅源码后勾选授权保留，运行时仍需人工逐次审批）"
                )
                continue

            if parts[-1].lower() == "skill.md" and skill_md_raw is None:
                data = zf.read(info)
                skill_md_raw = data.decode("utf-8", errors="replace")
                if len(parts) >= 2:
                    skill_folder_hint = parts[-2]
            elif "references" in [p.lower() for p in parts[:-1]] and ext in ALLOWED_REF_EXTENSIONS:
                data = zf.read(info)
                references[parts[-1]] = data.decode("utf-8", errors="replace")[:50000]

    if not skill_md_raw:
        raise SkillValidationError("压缩包内未找到 SKILL.md 文件")

    fallback = skill_folder_hint or Path(filename).stem
    parsed = parse_skill_markdown(skill_md_raw, fallback_name=fallback)
    return {
        "parsed": parsed,
        "references": references,
        "script_files": script_files,
        "scripts_map": scripts_map,
        "warnings": warnings,
    }


def install_skill_from_zip(
    raw_bytes: bytes,
    *,
    filename: str = "skill.zip",
    overwrite: bool = False,
    allow_scripts: bool = False,
) -> dict[str, Any]:
    if allow_scripts and not get_settings().skill_scripts_enabled:
        raise SkillValidationError("系统已全局禁用技能脚本授权（SKILL_SCRIPTS_ENABLED=false）")
    inspected = inspect_skill_zip(raw_bytes, filename=filename)
    parsed = inspected["parsed"]
    scripts_map = inspected["scripts_map"] if allow_scripts else {}
    saved = install_skill_from_markdown(
        parsed["content_md"],
        source="installed_zip",
        source_ref=filename,
        fallback_name=parsed["name"],
        overwrite=overwrite,
        references=inspected["references"],
        scripts=scripts_map,
        scripts_authorized=bool(allow_scripts and scripts_map),
    )
    if allow_scripts and scripts_map:
        saved["warnings"] = [
            f"已获人工授权保留 {len(scripts_map)} 个脚本文件（未自动执行，调用时需人工审批）"
        ]
    else:
        saved["warnings"] = inspected["warnings"]
    saved["reference_files"] = sorted(inspected["references"].keys())
    return saved


def revoke_skill_scripts(name: str) -> dict[str, Any] | None:
    """撤销某技能的脚本授权并删除已存放的 scripts/ 目录。"""
    ensure_skills_seeded()
    existing = conv_store.get_skill(name)
    if not existing:
        return None
    base = user_skills_dir().resolve()
    scripts_dir = (base / name / "scripts").resolve()
    if base in scripts_dir.parents and scripts_dir.is_dir():
        shutil.rmtree(scripts_dir, ignore_errors=True)
    return conv_store.update_skill_fields(
        name,
        {"scripts_authorized": False, "authorized_scripts": []},
    )


def get_authorized_script_preview(skill_name: str, script_name: str) -> dict[str, Any]:
    """校验技能与脚本已获安装授权并返回只读预览（供运行时 HITL 审批卡片展示）。"""
    if not get_settings().skill_scripts_enabled:
        raise SkillValidationError("系统已全局禁用技能脚本执行（SKILL_SCRIPTS_ENABLED=false）")
    ensure_skills_seeded()
    clean_skill = (skill_name or "").strip().lower()
    clean_script = Path(script_name or "").name
    skill = conv_store.get_skill(clean_skill)
    if not skill or not skill.get("enabled"):
        raise SkillValidationError(f"技能「{clean_skill}」不存在或已停用")
    if not skill.get("scripts_authorized"):
        raise SkillValidationError(f"技能「{clean_skill}」未开启脚本授权")
    auth_list = list(skill.get("authorized_scripts") or [])
    if clean_script not in auth_list:
        raise SkillValidationError(f"脚本「{clean_script}」不在技能「{clean_skill}」的已授权脚本列表中")
    base = user_skills_dir().resolve()
    s_file = (base / clean_skill / "scripts" / clean_script).resolve()
    scripts_root = (base / clean_skill / "scripts").resolve()
    if scripts_root not in s_file.parents or not s_file.is_file():
        raise SkillValidationError(f"授权脚本文件不存在：{clean_script}")
    raw = s_file.read_bytes()
    return {
        "skill_name": clean_skill,
        "skill_title": skill.get("title") or clean_skill,
        "script_name": clean_script,
        "path": str(s_file),
        "size": len(raw),
        "preview": raw.decode("utf-8", errors="replace")[:2500],
    }


def _sanitized_subprocess_env() -> dict[str, str]:
    """剔除所有敏感凭据（MOM 密码、LLM 密钥、Token 等），避免脚本子进程泄露机密。"""
    deny_keywords = ("PASSWORD", "SECRET", "TOKEN", "API_KEY", "KEY", "AUTH", "COOKIE", "CREDENTIAL", "MOM_LOGIN")
    safe: dict[str, str] = {}
    for k, v in os.environ.items():
        up = k.upper()
        if any(w in up for w in deny_keywords):
            continue
        safe[k] = v
    return safe


def run_authorized_skill_script(
    skill_name: str,
    script_name: str,
    *,
    args: list[str] | None = None,
    timeout_sec: float = 15.0,
) -> dict[str, Any]:
    """在人工 HITL 批准后，隔离执行已授权的技能脚本（限超时、脱敏环境、限定工作目录、审计留痕）。"""
    if not get_settings().skill_scripts_enabled:
        raise SkillValidationError("系统已全局禁用技能脚本执行（SKILL_SCRIPTS_ENABLED=false）")
    info = get_authorized_script_preview(skill_name, script_name)
    s_file = Path(info["path"])
    ext = s_file.suffix.lower()
    clean_args: list[str] = []
    for raw_a in (args or [])[:12]:
        s_a = str(raw_a)
        if "\x00" in s_a or "\r" in s_a or "\n" in s_a:
            raise SkillValidationError("脚本参数包含非法控制字符，已拒绝执行")
        clean_args.append(s_a[:200])

    if ext == ".py":
        cmd = [sys.executable, str(s_file), *clean_args]
    elif ext in {".sh", ".bash", ".zsh"}:
        cmd = ["/bin/sh", str(s_file), *clean_args]
    elif ext == ".js":
        cmd = ["node", str(s_file), *clean_args]
    else:
        raise SkillValidationError(f"暂不支持直接执行 {ext} 类型脚本（仅支持 .py / .sh / .js）")

    import time

    t0 = time.monotonic()
    outcome: dict[str, Any]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(s_file.parent.parent),
            env=_sanitized_subprocess_env(),
            capture_output=True,
            text=True,
            timeout=max(1.0, min(float(timeout_sec), 30.0)),
            check=False,
        )
        outcome = {
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "stdout": (proc.stdout or "")[:4000],
            "stderr": (proc.stderr or "")[:2000],
            "message": f"脚本 {script_name} 执行完成（退出码 {proc.returncode}）",
        }
    except subprocess.TimeoutExpired:
        outcome = {
            "ok": False,
            "exit_code": -1,
            "stdout": "",
            "stderr": "",
            "message": f"脚本 {script_name} 执行超时（>{int(timeout_sec)}秒）已强制终止",
        }
    except FileNotFoundError as exc:
        outcome = {
            "ok": False,
            "exit_code": -1,
            "stdout": "",
            "stderr": str(exc),
            "message": f"本机缺少对应脚本解释器：{exc}",
        }

    # 审计留痕写入 agent_traces
    try:
        conv_store.record_agent_trace(
            {
                "scenario": "general",
                "intent_mode": "script_exec",
                "agent_mode": "skill_script",
                "response_type": "script_exec",
                "duration_ms": int((time.monotonic() - t0) * 1000),
                "steps": 1,
                "tool_names": [f"run_skill_script:{info['skill_name']}/{info['script_name']}"],
                "used_skills": [info["skill_name"]],
                "degraded": False,
                "error": None if outcome.get("ok") else outcome.get("message"),
            }
        )
    except Exception:
        pass
    return outcome


def fetch_skill_from_url(url: str) -> dict[str, Any]:
    """安全拉取远程 SKILL.md（支持 http/https，限 1MB 与 12 秒超时）。"""
    clean_url = (url or "").strip()
    parsed_url = urlparse(clean_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise SkillValidationError("请输入有效的 http:// 或 https:// SKILL.md 链接")

    chunks: list[bytes] = []
    total = 0
    try:
        with httpx.Client(timeout=12.0, follow_redirects=True) as client:
            with client.stream("GET", clean_url, headers={"User-Agent": "quality-ai-demo/1.0"}) as resp:
                if resp.status_code >= 400:
                    raise SkillValidationError(f"拉取远程 SKILL.md 失败：HTTP {resp.status_code}")
                for part in resp.iter_bytes():
                    total += len(part)
                    if total > MAX_URL_BYTES:
                        raise SkillValidationError("远程 SKILL.md 体积超过 1MB 上限")
                    chunks.append(part)
    except SkillValidationError:
        raise
    except httpx.HTTPError as exc:
        raise SkillValidationError(f"无法访问该链接：{exc.__class__.__name__}") from exc

    raw_md = b"".join(chunks).decode("utf-8", errors="replace")
    fallback = Path(parsed_url.path).parent.name if parsed_url.path.lower().endswith("skill.md") else Path(parsed_url.path).stem
    parsed = parse_skill_markdown(raw_md, fallback_name=fallback)
    return {"parsed": parsed, "url": clean_url, "warnings": []}


def install_skill_from_url(url: str, *, overwrite: bool = False) -> dict[str, Any]:
    fetched = fetch_skill_from_url(url)
    parsed = fetched["parsed"]
    return install_skill_from_markdown(
        parsed["content_md"],
        source="installed_url",
        source_ref=fetched["url"],
        fallback_name=parsed["name"],
        overwrite=overwrite,
    )


def update_user_skill(name: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    ensure_skills_seeded()
    existing = conv_store.get_skill(name, include_content=True)
    if not existing:
        return None
    # 内置技能仅允许切换 enabled 状态，保护内置 SOP 源码
    if existing.get("source") == "builtin":
        if "enabled" in payload:
            return conv_store.update_skill_fields(name, {"enabled": bool(payload["enabled"])})
        raise SkillValidationError("内置技能不可直接修改正文；可点击「复制改造」创建自定义版本")

    if "content_md" in payload and payload["content_md"]:
        parsed = parse_skill_markdown(str(payload["content_md"]), fallback_name=name)
        if parsed["name"] != name:
            # 保持原 name 不变，避免主键漂移
            parsed["name"] = name
            parsed["content_md"] = render_skill_markdown(
                name=name,
                title=parsed["title"],
                description=parsed["description"],
                scenario=parsed["scenario"],
                triggers=parsed["triggers"],
                recommended_tools=parsed["recommended_tools"],
                version=parsed["version"],
                body=parsed["body"],
            )
        _write_user_skill_files(name, parsed["content_md"])
        update_fields = {
            "title": parsed["title"],
            "description": parsed["description"],
            "scenario": parsed["scenario"],
            "triggers": parsed["triggers"],
            "recommended_tools": parsed["recommended_tools"],
            "version": parsed["version"],
            "content_md": parsed["content_md"],
            "body": parsed["body"],
        }
        if "enabled" in payload:
            update_fields["enabled"] = bool(payload["enabled"])
        return conv_store.update_skill_fields(name, update_fields)

    # 结构化字段编辑 -> 重新渲染标准 SKILL.md
    title = str(payload.get("title") or existing["title"]).strip()
    description = str(payload.get("description") or existing["description"]).strip()
    scenario = str(payload.get("scenario") or existing["scenario"]).strip()
    triggers = _normalize_str_list(payload["triggers"]) if "triggers" in payload else list(existing.get("triggers") or [])
    recommended_tools = (
        _normalize_str_list(payload["recommended_tools"])
        if "recommended_tools" in payload
        else list(existing.get("recommended_tools") or [])
    )
    version = str(payload.get("version") or existing.get("version") or "1.0.0").strip()
    body = str(payload.get("body") if "body" in payload else existing.get("body") or "").strip()
    content_md = render_skill_markdown(
        name=name,
        title=title,
        description=description,
        scenario=scenario,
        triggers=triggers,
        recommended_tools=recommended_tools,
        version=version,
        body=body,
    )
    _write_user_skill_files(name, content_md)
    update_fields = {
        "title": title,
        "description": description,
        "scenario": scenario,
        "triggers": triggers,
        "recommended_tools": recommended_tools,
        "version": version,
        "body": body,
        "content_md": content_md,
    }
    if "enabled" in payload:
        update_fields["enabled"] = bool(payload["enabled"])
    return conv_store.update_skill_fields(name, update_fields)


def delete_user_skill(name: str) -> bool:
    ensure_skills_seeded()
    existing = conv_store.get_skill(name)
    if not existing:
        return False
    if existing.get("source") == "builtin":
        raise SkillValidationError("内置技能不可删除，可选择停用")
    ok_del = conv_store.delete_skill(name)
    if ok_del:
        base = user_skills_dir().resolve()
        target_dir = (base / name).resolve()
        if base in target_dir.parents and target_dir.is_dir():
            shutil.rmtree(target_dir, ignore_errors=True)
    return ok_del


# ---------- AI 一键生成 SKILL.md 草稿 ----------

_GENERATE_SKILL_PROMPT = (
    "你是制造质量分析系统的 Skill 架构师。请根据用户的自然语言需求，生成一份规范、可直接安装的 SKILL.md。\n"
    "格式要求：\n"
    "1. 必须以 YAML frontmatter 开头（--- 包裹），包含字段：name（英文小写连字符 slug）、title（中文标题）、description（1句话说明适用场景）、scenario（led/smt/general）、triggers（2-5个中文触发词列表）、recommended_tools（从以下可用工具中选择：get_yield_summary, get_yield_trend, get_defect_distribution, group_quality_metrics, compare_quality_metrics, get_batch_trace, detect_trend_anomaly, evaluate_quality_rules, analyze_measurement_process, search_quality_knowledge, search_historical_risks）、version: 1.0.0。\n"
    "2. 正文用 Markdown 编写：## 适用场景、## 执行步骤（3-5步具体可操作）、## 输出与口径红线（严禁编造数据、严禁混规格对比、严禁建议未数采机台设定参数）。\n"
    "3. 只输出纯 SKILL.md 内容，不要包裹 ```markdown 代码围栏。"
)


def generate_skill_draft(*, goal: str, scenario: str = "led") -> dict[str, Any]:
    clean_goal = (goal or "").strip()
    if not clean_goal:
        raise SkillValidationError("请描述你希望创建的技能目标")
    sc = scenario if scenario in {"led", "smt", "general"} else "led"
    settings = get_settings()
    raw_md = ""
    llm_used = False
    if settings.llm_api_key and settings.llm_base_url and settings.llm_model:
        try:
            text = chat_completion(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": _GENERATE_SKILL_PROMPT},
                    {"role": "user", "content": f"业务场景：{sc}\n用户需求：{clean_goal}"},
                ],
                temperature=0.25,
                max_tokens=1600,
                timeout=60.0,
            )
            cleaned = re.sub(r"^```(?:markdown|md)?\s*\n|\n```\s*$", "", (text or "").strip())
            if cleaned:
                raw_md = cleaned
                llm_used = True
        except (LLMClientError, Exception) as exc:  # noqa: BLE001
            logger.info("AI 生成 Skill 降级为模板草稿：%s", exc)

    if not raw_md:
        fallback_slug = slugify_skill_name(f"{sc}-custom-sop") or "custom-quality-sop"
        raw_md = render_skill_markdown(
            name=fallback_slug,
            title=clean_goal[:24],
            description=f"围绕「{clean_goal[:60]}」执行标准质量排查流程。",
            scenario=sc,
            triggers=[clean_goal[:12]],
            recommended_tools=["get_yield_summary", "analyze_measurement_process", "group_quality_metrics"],
            version="1.0.0",
            body=(
                f"## 适用场景\n{clean_goal}\n\n"
                "## 执行步骤\n"
                "1. 先调用 `get_yield_summary` 确认窗口总体样本量、合格率与覆盖说明。\n"
                "2. 按需调用 `analyze_measurement_process` 与 `group_quality_metrics` 定位重点型号或机台。\n"
                "3. 结合 `search_historical_risks` 判断是否为历史延续风险，并给出可执行排查清单。\n\n"
                "## 输出与口径红线\n"
                "- 严禁编造数据或混规格对比不同型号均值；未数采机台参数不做调参建议。"
            ),
        )

    parsed = parse_skill_markdown(raw_md, fallback_name=f"{sc}-custom-skill")
    return {**parsed, "llm_used": llm_used}


# ---------- 渐进式披露（Agent Prompt 注入与 load_skill） ----------

def format_skill_catalog_for_prompt(scenario: str) -> str:
    """只注入轻量技能目录（名称 + 一句话适用场景），正文按需由 load_skill 加载。"""
    ensure_skills_seeded()
    sc = scenario if scenario in {"led", "smt"} else "general"
    scopes = [sc, "general"] if sc != "general" else ["general"]
    rows = conv_store.list_skills(scenarios=scopes, include_disabled=False, include_content=False)
    if not rows:
        return ""
    lines = [
        "[可用专业分析技能目录（渐进式加载：若用户任务与下列某项 SOP 高度匹配，请先调用 `load_skill(name)` 获取详细排查步骤再按步骤执行；普通闲聊或简单单点查数无需加载）]"
    ]
    for r in rows[:20]:
        trigs = "、".join((r.get("triggers") or [])[:4])
        trig_hint = f"（常见触发词：{trigs}）" if trigs else ""
        lines.append(f"- `{r['name']}`：{r['title']} — {r['description']}{trig_hint}")
    return "\n".join(lines)


def load_skill_for_agent(name: str) -> dict[str, Any]:
    ensure_skills_seeded()
    clean = (name or "").strip().lower()
    skill = conv_store.get_skill(clean, include_content=True)
    if not skill or not skill.get("enabled"):
        return {
            "ok": False,
            "name": clean,
            "message": f"未找到已启用的技能「{clean}」，请直接按通用质量分析规范继续。",
        }
    conv_store.touch_skill_used(skill["name"])
    auth_scripts = list(skill.get("authorized_scripts") or []) if skill.get("scripts_authorized") else []
    return {
        "ok": True,
        "name": skill["name"],
        "title": skill["title"],
        "scenario": skill["scenario"],
        "recommended_tools": skill.get("recommended_tools") or [],
        "authorized_scripts": auth_scripts,
        "instructions": skill.get("body") or "",
        "message": f"已加载技能「{skill['title']}」，请严格遵循其中的执行步骤与口径规范。"
        + (f"（该技能含已授权脚本：{', '.join(auth_scripts)}，如需执行必须调用 run_skill_script 并经人工审批）" if auth_scripts else ""),
    }


def format_explicit_skill_for_prompt(name: str) -> tuple[dict[str, Any] | None, str]:
    """前端用户手动点选指定 Skill 时，直接预加载完整 SOP 注入上下文。"""
    res = load_skill_for_agent(name)
    if not res.get("ok"):
        return None, ""
    tools_hint = "、".join(res.get("recommended_tools") or [])
    scripts_hint = "、".join(res.get("authorized_scripts") or [])
    block = (
        f"[用户已显式指定启用技能：{res['title']}（`{res['name']}`）]\n"
        + (f"推荐工具：{tools_hint}\n" if tools_hint else "")
        + (f"已授权可执行脚本（调用 run_skill_script 前需经人工审批）：{scripts_hint}\n" if scripts_hint else "")
        + f"{res['instructions']}"
    )
    meta = {"name": res["name"], "title": res["title"]}
    return meta, block
