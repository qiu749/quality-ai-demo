"""场景知识检索：关键词 + 本地中文向量（BGE）的混合检索。

按场景过滤后再打分。知识文件变更后按 mtime 重新加载并更新向量索引，
从而改变诊断引用，但不参与 ML 推理。向量在本机计算，不调用外部嵌入接口。
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from app.config import get_settings
from app.constants import SCENARIO_LED, SCENARIO_PULL_FORCE, SCENARIO_SMT, normalize_scenario

_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_ANCHOR = re.compile(r"\{#([A-Za-z0-9_-]+)\}\s*$")
_TAGS = re.compile(r"<!--\s*tags:\s*(.*?)\s*-->", re.I)
_SPLIT = re.compile(r"[,\s/;|，、；：:]+")
_PAGE_COMMENT = re.compile(r"<!--\s*page:\s*(\d+)\s*-->", re.I)

# 诊断时常用短语，整词匹配优先于单字
KNOWN_PHRASES = [
    "预测力值", "预计规格内", "接近边界", "预计超限", "对照证据", "测试标准",
    "产品属性", "配粉", "未对齐", "缺失", "批次", "过站", "点胶", "固晶", "焊线",
    "胶材", "SPC", "控制限", "SHAP", "根因", "数采", "设定值", "设定参数",
    "色温", "BIN", "SMT", "单条检测", "安全点", "passForce", "OrderNo",
]


@dataclass
class KnowledgeChunk:
    doc_id: str
    chunk_id: str
    title: str
    text: str
    snippet: str
    kind: str
    scenario: str
    tags: list[str] = field(default_factory=list)
    always: bool = False
    score: float = 0.0
    source: str = "builtin_demo"
    source_label: str = "DEMO"
    disclaimer: str = "DEMO 演示知识，不是工厂正式批准的工艺 SOP。一般经验不得直接认定为当前根因。"
    rel_path: str = ""
    page: int | None = None
    table_id: str = ""
    figure_id: str = ""
    preview_url: str = ""
    asset_url: str = ""
    media_kind: str = "markdown"
    table_summary: str = ""
    figure_caption: str = ""
    keyword_score: float = 0.0
    vector_score: float = 0.0
    match: str = ""

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        return data


_CACHE: dict[str, tuple[float, list[KnowledgeChunk]]] = {}


def reload_knowledge() -> None:
    """强制在下次检索时重读磁盘上的知识文件。"""
    _CACHE.clear()


def _knowledge_root() -> Path:
    return Path(get_settings().knowledge_dir)


def _stamp(root: Path) -> float:
    times = [p.stat().st_mtime for p in root.rglob("*") if p.is_file()]
    return max(times) if times else 0.0


def _kind_of(path: Path) -> str:
    name = path.stem.lower()
    if "case" in name or "案例" in name:
        return "case"
    if "sop" in name:
        return "sop"
    if path.suffix.lower() in {".yaml", ".yml"}:
        return "rule"
    return "doc"


def _slug(title: str, fallback: str) -> str:
    anchor = _ANCHOR.search(title)
    if anchor:
        return anchor.group(1)
    text = _ANCHOR.sub("", title).strip()
    text = re.sub(r"[^\w\-]+", "-", text, flags=re.UNICODE).strip("-").lower()
    return text or fallback


def _clean_title(title: str) -> str:
    return _ANCHOR.sub("", title).strip()


def _snippet(text: str, limit: int = 180) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


DEMO_DISCLAIMER = "DEMO 演示知识，不是工厂正式批准的工艺 SOP。一般经验不得直接认定为当前根因。"
USER_DISCLAIMER = "用户上传知识，仅供参考，不是工厂正式工艺标准，不得直接认定为当前批次根因。"
SCENARIO_GENERAL = "general"


def _scenario_from_path(rel: str) -> str:
    parts = rel.replace("\\", "/").lower().split("/")
    if "smt" in parts:
        return SCENARIO_SMT
    if "led" in parts:
        return SCENARIO_LED
    if "general" in parts:
        return SCENARIO_GENERAL
    return SCENARIO_PULL_FORCE


def _source_of(rel: str) -> tuple[str, str, str]:
    lowered = rel.replace("\\", "/").lower()
    if lowered.startswith("uploads/"):
        return "user_upload", "用户上传", USER_DISCLAIMER
    return "builtin_demo", "DEMO", DEMO_DISCLAIMER


def _registry_rel(rel: str) -> str:
    rel = (rel or "").replace("\\", "/")
    if rel.endswith("/content.md"):
        return rel[: -len("content.md")] + "original.pdf"
    return rel


def _parse_markdown(path: Path, root: Path, *, manifest: dict | None = None) -> list[KnowledgeChunk]:
    rel = path.relative_to(root).as_posix()
    store_rel = _registry_rel(rel)
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    sections: list[tuple[str, str, list[str], list[str], int | None]] = []
    current_title = path.stem
    current_anchor = path.stem
    current_tags: list[str] = []
    current_page: int | None = None
    buf: list[str] = []

    def flush() -> None:
        body = "\n".join(buf).strip()
        if not body and current_title == path.stem:
            return
        sections.append((current_title, current_anchor, current_tags, [body], current_page))

    for line in lines:
        page_hit = _PAGE_COMMENT.search(line)
        if page_hit:
            current_page = int(page_hit.group(1))
            continue
        heading = _HEADING.match(line)
        if heading and len(heading.group(1)) <= 2:
            flush()
            raw_title = heading.group(2).strip()
            current_anchor = _slug(raw_title, f"s{len(sections)}")
            current_title = _clean_title(raw_title)
            current_tags = []
            buf = []
            continue
        tag_hit = _TAGS.search(line)
        if tag_hit:
            current_tags.extend(t.strip() for t in tag_hit.group(1).split(",") if t.strip())
            continue
        buf.append(line)
    flush()

    chunks: list[KnowledgeChunk] = []
    kind = _kind_of(path)
    media_kind = "pdf" if store_rel.endswith(".pdf") else ("text" if path.suffix.lower() == ".txt" else "markdown")
    source, source_label, disclaimer = _source_of(store_rel)
    for title, anchor, tags, bodies, page in sections:
        body = "\n".join(bodies).strip()
        if not body:
            continue
        section_kind = kind
        table_id = ""
        figure_id = ""
        table_summary = ""
        figure_caption = ""
        if body.count("|") >= 4 and re.search(r"^\s*\|.+\|\s*$", body, re.M):
            section_kind = "table"
        if re.search(r"^#!?\[|!\[[^\]]*\]\((?:figures|pages)/", body, re.M) or title.startswith("图"):
            if "figures/" in body or title.startswith("图"):
                section_kind = "figure" if section_kind != "table" else section_kind
        if section_kind == "table":
            table_summary = _snippet(f"{title} {body}", 180)
        if section_kind == "figure":
            cap = title if title.startswith("图") else _snippet(body, 80)
            figure_caption = cap
        tags_l = [t.lower() for t in tags]
        chunks.append(
            KnowledgeChunk(
                doc_id=store_rel,
                chunk_id=f"{store_rel}#{anchor}",
                title=title,
                text=body,
                snippet=_snippet(body),
                kind=section_kind,
                scenario=_scenario_from_path(store_rel),
                tags=tags,
                always="always" in tags_l,
                source=source,
                source_label=source_label,
                disclaimer=disclaimer,
                rel_path=store_rel,
                page=page,
                table_id=table_id,
                figure_id=figure_id,
                media_kind=media_kind,
                table_summary=table_summary,
                figure_caption=figure_caption,
            )
        )

    if manifest:
        chunks.extend(_chunks_from_manifest(store_rel, manifest, source, source_label, disclaimer, media_kind))
    return chunks


def _chunks_from_manifest(
    store_rel: str,
    manifest: dict,
    source: str,
    source_label: str,
    disclaimer: str,
    media_kind: str,
) -> list[KnowledgeChunk]:
    extra: list[KnowledgeChunk] = []
    scenario = _scenario_from_path(store_rel)
    for table in manifest.get("tables") or []:
        md = (table.get("markdown") or "").strip()
        if not md:
            continue
        cap = table.get("caption") or f"表格（第 {table.get('page')} 页）"
        text = f"{cap}\n{md}"
        tid = table.get("id") or ""
        extra.append(
            KnowledgeChunk(
                doc_id=store_rel,
                chunk_id=f"{store_rel}#{tid or 'table'}",
                title=cap,
                text=text,
                snippet=_snippet(text),
                kind="table",
                scenario=scenario,
                source=source,
                source_label=source_label,
                disclaimer=disclaimer,
                rel_path=store_rel,
                page=table.get("page"),
                table_id=tid,
                media_kind=media_kind,
                table_summary=table.get("summary") or _snippet(text),
            )
        )
    for fig in manifest.get("figures") or []:
        cap = (fig.get("caption") or "").strip()
        if not cap:
            continue
        fid = fig.get("id") or ""
        extra.append(
            KnowledgeChunk(
                doc_id=store_rel,
                chunk_id=f"{store_rel}#{fid or 'figure'}",
                title=cap,
                text=cap,
                snippet=_snippet(cap),
                kind="figure",
                scenario=scenario,
                source=source,
                source_label=source_label,
                disclaimer=disclaimer,
                rel_path=store_rel,
                page=fig.get("page"),
                figure_id=fid,
                media_kind=media_kind,
                figure_caption=cap,
                asset_url=fig.get("path") or "",
            )
        )
    return extra


def _apply_registry(chunks: list[KnowledgeChunk]) -> list[KnowledgeChunk]:
    try:
        from app.db import knowledge as kstore
        registry = {d["rel_path"]: d for d in kstore.list_documents()}
    except Exception:
        return chunks
    updated: list[KnowledgeChunk] = []
    for chunk in chunks:
        meta = registry.get(chunk.rel_path or chunk.doc_id) or registry.get(chunk.doc_id)
        if not meta:
            updated.append(chunk)
            continue
        kind = chunk.kind if chunk.kind in {"table", "figure"} else (meta.get("doc_type") or chunk.kind)
        data = chunk.as_dict()
        doc_id = meta.get("id") or chunk.doc_id
        anchor = (chunk.chunk_id.split("#", 1)[-1] if "#" in chunk.chunk_id else chunk.chunk_id)
        data["kind"] = kind
        data["doc_id"] = doc_id
        data["chunk_id"] = f"{doc_id}#{anchor}"
        data["rel_path"] = meta.get("rel_path") or chunk.rel_path or chunk.doc_id
        data["source"] = meta.get("source") or chunk.source
        data["source_label"] = meta.get("source_label") or chunk.source_label
        data["media_kind"] = meta.get("media_kind") or chunk.media_kind
        if data["source"] == "user_upload":
            data["disclaimer"] = USER_DISCLAIMER
        if data.get("page"):
            data["preview_url"] = f"/api/knowledge/documents/{doc_id}/assets/pages/page-{int(data['page']):03d}.jpg"
        if data.get("asset_url") and not str(data["asset_url"]).startswith("/api/"):
            data["asset_url"] = f"/api/knowledge/documents/{doc_id}/assets/{data['asset_url']}"
        elif data.get("figure_id"):
            # 详细 URL 在详情接口提供；检索结果给占位路径便于前端拼接
            pass
        updated.append(KnowledgeChunk(**{k: data[k] for k in data if k in KnowledgeChunk.__dataclass_fields__}))
    return updated


def _load(scenario: str) -> list[KnowledgeChunk]:
    root = _knowledge_root()
    if not root.exists():
        return []
    stamp = _stamp(root)
    key = f"{root}:{scenario}"
    cached = _CACHE.get(key)
    if cached and cached[0] == stamp:
        return cached[1]
    chunks: list[KnowledgeChunk] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith("."):
            continue
        rel = path.relative_to(root).as_posix()
        suffix = path.suffix.lower()
        if path.name == "content.md":
            manifest = None
            try:
                from app.core.knowledge.parse import load_manifest
                manifest = load_manifest(path.parent)
            except Exception:
                manifest = None
            chunks.extend(_parse_markdown(path, root, manifest=manifest))
            continue
        if suffix not in {".md", ".markdown", ".txt"}:
            continue
        # PDF 目录内的其它文本（如已生成 content.md）已处理；跳过解析产物旁路文件
        if (path.parent / "original.pdf").is_file() or (path.parent / "manifest.json").is_file():
            continue
        chunks.extend(_parse_markdown(path, root))
    chunks = _apply_registry(chunks)
    scenario = normalize_scenario(scenario, default="") if scenario else ""
    if scenario == SCENARIO_SMT:
        chunks = [c for c in chunks if c.scenario in {SCENARIO_SMT, SCENARIO_GENERAL}]
    elif scenario in {SCENARIO_LED, SCENARIO_PULL_FORCE}:
        chunks = [c for c in chunks if c.scenario in {SCENARIO_LED, SCENARIO_PULL_FORCE, SCENARIO_GENERAL, ""}]
    elif scenario:
        chunks = [c for c in chunks if c.scenario == scenario]
    _CACHE[key] = (stamp, chunks)
    return chunks


def _terms(*parts: Any) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    blob = " ".join(_stringify(p) for p in parts if p is not None)
    if not blob:
        return []
    # 先抽已知短语
    for phrase in KNOWN_PHRASES:
        if phrase.lower() in blob.lower():
            _add(found, seen, phrase)
    # 再按分隔符切开
    for token in _SPLIT.split(blob):
        token = token.strip().strip("#").strip()
        if len(token) < 2:
            continue
        if token.lower() in {"the", "and", "for", "with"}:
            continue
        _add(found, seen, token)
    return found


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return " ".join(_stringify(v) for v in value)
    if isinstance(value, dict):
        return " ".join(_stringify(v) for v in value.values())
    return str(value)


def _add(found: list[str], seen: set[str], token: str) -> None:
    key = token.lower()
    if key not in seen:
        seen.add(key)
        found.append(token)


def _compact(text: str) -> str:
    try:
        from app.core.knowledge.ocr import compact_qai_codes
        return compact_qai_codes(text or "")
    except Exception:
        return text or ""


def _score(chunk: KnowledgeChunk, terms: Iterable[str]) -> float:
    raw = f"{chunk.title}\n{chunk.text}\n{' '.join(chunk.tags)}"
    hay = raw.lower()
    hay_c = _compact(raw).lower()
    score = 0.0
    for term in terms:
        needle = (term or "").lower()
        if not needle:
            continue
        compact_term = _compact(term).lower()
        if needle in chunk.title.lower() or needle in [t.lower() for t in chunk.tags]:
            score += 3.0
        elif compact_term and compact_term != needle and compact_term in _compact(chunk.title).lower():
            score += 3.0
        if needle in hay or (compact_term and compact_term in hay_c):
            blob = hay if needle in hay else hay_c
            key = needle if needle in hay else compact_term
            score += 1.0 + min(blob.count(key), 3) * 0.2
    if chunk.always:
        score += 1.5
    return score


def iter_all_chunks(*, reload: bool = False) -> list[KnowledgeChunk]:
    """不分场景的全部切片，供向量索引使用。"""
    if reload:
        reload_knowledge()
    return _load("")


def search_knowledge(
    *,
    scenario: str = SCENARIO_PULL_FORCE,
    query: str | None = None,
    rules: list[Any] | None = None,
    keywords: list[str] | None = None,
    top_k: int = 5,
    reload: bool = False,
) -> list[dict[str, Any]]:
    """按场景做关键词与本地向量的混合检索，返回带 doc/chunk id 的片段。"""
    if reload:
        reload_knowledge()
    scenario = normalize_scenario(scenario, default=SCENARIO_PULL_FORCE)
    chunks = _load(scenario)
    terms = _terms(query, rules, keywords)
    query_text = " ".join(_stringify(x) for x in (query, keywords) if x).strip()
    vec_scores: dict[str, float] = {}
    try:
        from app.core.knowledge.vectors import score_query, upsert_chunks, vector_index_ready

        if chunks and vector_index_ready():
            upsert_chunks(chunks)
            if query_text:
                vec_scores = score_query(query_text, [c.chunk_id for c in chunks])
    except Exception:
        vec_scores = {}

    kw_raw = {chunk.chunk_id: _score(chunk, terms) for chunk in chunks}
    max_kw = max(kw_raw.values()) if kw_raw else 0.0
    scored: list[KnowledgeChunk] = []
    for chunk in chunks:
        kw = float(kw_raw.get(chunk.chunk_id) or 0.0)
        vec = max(0.0, float(vec_scores.get(chunk.chunk_id) or 0.0))
        kn = (kw / max_kw) if max_kw else 0.0
        hybrid = 0.45 * kn + 0.55 * vec
        # 只要正文命中任意精确关键词（单次正文命中得分 1.2 >= 1.1）即应保留，避免唯一型号/编号查不到
        kw_hit = kw >= 1.1 if not chunk.always else kw > 1.5
        keep = chunk.always or kw_hit or vec >= 0.48 or (hybrid >= 0.42 and vec >= 0.38)
        if not keep:
            continue
        if kw_hit and vec >= 0.48:
            match = "hybrid"
        elif vec >= 0.48 and not kw_hit:
            match = "semantic"
        elif kw_hit:
            match = "keyword"
        elif chunk.always:
            match = "always"
        else:
            match = "hybrid"
        # 排序分：精确词命中靠前，高相似度语义命中也能排进前列
        sort_score = kw + 8.0 * vec
        item = KnowledgeChunk(
            **{
                **chunk.as_dict(),
                "score": sort_score,
                "keyword_score": kw,
                "vector_score": vec,
                "match": match,
            }
        )
        scored.append(item)
    scored.sort(key=lambda c: (c.score, c.vector_score, c.chunk_id), reverse=True)
    picked: list[KnowledgeChunk] = []
    seen: set[str] = set()
    for chunk in scored:
        if chunk.chunk_id in seen:
            continue
        seen.add(chunk.chunk_id)
        picked.append(chunk)
        if len(picked) >= top_k:
            break
    return [c.as_dict() for c in picked]


def knowledge_query_from(prediction: dict[str, Any], evidence: dict[str, Any] | None, rules: dict[str, Any] | None) -> dict[str, Any]:
    """从预测、对照证据和命中规则构造检索词。"""
    evidence = evidence or {}
    keywords = [
        prediction.get("predicted_status"),
        prediction.get("predicted_side"),
        prediction.get("test_type_label"),
        "预测力值",
        "规格",
        "SHAP",
        "对照证据",
    ]
    if int(prediction.get("powder_matched") or prediction.get("has_powder") or 0) == 0:
        keywords.extend(["配粉", "缺失", "未对齐"])
    if not prediction.get("batch_no"):
        keywords.extend(["批次", "缺失"])
    if int(prediction.get("missing_pc") or 0) == 1:
        keywords.extend(["点胶", "过站", "缺失"])
    if int(prediction.get("missing_pb") or 0) == 1:
        keywords.extend(["固晶", "过站", "缺失"])
    spc_rows = (evidence.get("spc") or {}).get("records") or []
    if spc_rows:
        keywords.append("SPC")
        row = spc_rows[0]
        value, lcl, ucl = row.get("spc_value"), row.get("lcl"), row.get("ucl")
        try:
            if value is not None and lcl is not None and ucl is not None and (float(value) < float(lcl) or float(value) > float(ucl)):
                keywords.append("控制限")
        except (TypeError, ValueError):
            pass
    hits = (rules or {}).get("hits") or []
    rule_bits = []
    for hit in hits:
        rule_bits.extend([hit.get("id"), hit.get("name"), hit.get("message")])
    query = " ".join(_stringify(x) for x in keywords + rule_bits if x)
    return {
        "query": query,
        "keywords": [k for k in keywords if k],
        "rules": [h.get("id") for h in hits if h.get("id")],
    }
