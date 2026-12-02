"""Quality AI Copilot 三层记忆引擎：
- L1 短期工作记忆：按 Codex 风格 Token 预算阈值（75% 自动压缩，保留最近尾窗）增量滚动摘要
- L2 跨会话长期记忆：SQLite 持久化 + 实体/关键词优先 + 可选本机 BGE-small-zh ONNX 混合召回
- L3 历史风险情景记忆：直接联动已有 risk_events 台账，支持按需查询与自动摘要注入
"""

from __future__ import annotations

import json
import logging
import math
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

from app.config import get_settings
from app.core.agent.llm_client import LLMClientError, chat_completion
from app.db import copilot as conv_store

logger = logging.getLogger(__name__)

# ---------- L1 Codex 风格压缩阈值参数（默认开足 1M 上下文） ----------
# 从 Settings.llm_context_window 读取（默认 1,000,000 tokens）；
# 达到 75%（750,000 tokens）触发增量压缩，保留最近 25%（250,000 tokens，且至少保留最近 4 轮 / 8 条消息完整原文），
# 更早轮次折叠进结构化工作摘要。
L1_CONTEXT_BUDGET_TOKENS = 1_000_000
L1_COMPACT_TRIGGER_RATIO = 0.75
L1_KEEP_TAIL_RATIO = 0.25
L1_MIN_TAIL_MESSAGES = 8  # 至少保留最近 4 轮（user+assistant）原文
L1_SUMMARY_MAX_CHARS = 3200

_CODE_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9._-]{1,24}|[0-9]{2,}[A-Za-z][A-Za-z0-9._-]{0,16}")
_GENERIC_ACRONYMS = frozenset({"LED", "SMT", "MOM", "SPC", "CPK", "SOP", "AOI", "SPI", "OK", "NG", "QA", "QC", "AI", "PDF", "DEMO"})
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_DOMAIN_TERMS = (
    "推力", "拉力", "推拉力", "金线", "管芯", "金球", "焊线", "固晶", "点胶", "配粉",
    "机台", "设备", "批次", "工单", "产品", "型号", "合格率", "良率", "不良", "离群",
    "裕量", "下限", "上限", "规格", "停机", "检修", "维护", "换线", "试产", "巡检",
    "偏低", "偏紧", "波动", "趋势", "对比", "追溯", "忽略", "优先", "默认",
)

_COMPACT_SYSTEM_PROMPT = (
    "你是工业质量分析助手的上下文压缩器。请把已有历史摘要与新增较早对话合并为一份精炼、客观的工作记忆摘要。\n"
    "要求：\n"
    "1. 严格保留精确标识与关键数字（如 BS250G、WP100g、机台号、产品型号、批次、合格率、时间窗、风险名称），绝不编造。\n"
    "2. 固定按以下 4 行格式输出，总字数不超过 450 字：\n"
    "- 已查范围：...\n"
    "- 关键数值与风险：...\n"
    "- 人工确认与偏好：...\n"
    "- 待继续排查：...\n"
    "3. 无内容的槽位写“无”。只输出摘要正文，不要额外寒暄。"
)


def estimate_tokens(text: str) -> int:
    """无外部依赖的中英文混合 Token 估算器（保守偏高，避免超窗）。"""
    if not text:
        return 0
    cjk = len(_CJK_RE.findall(text))
    other = len(text) - cjk
    return max(1, int(math.ceil(cjk * 1.5 + other / 4.0)))


def extract_keywords(text: str) -> list[str]:
    """提取精确编号（料号/检验项/机台号）与核心质量领域词，确保实体精确命中不串台。"""
    raw = (text or "").strip()
    if not raw:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for m in _CODE_TOKEN_RE.findall(raw):
        norm = m.strip().upper()
        if len(norm) >= 2 and norm not in _GENERIC_ACRONYMS and norm not in seen:
            seen.add(norm)
            found.append(norm)
    for term in _DOMAIN_TERMS:
        if term in raw and term not in seen:
            seen.add(term)
            found.append(term)
    return found[:24]


def _safe_embed(text: str, *, is_query: bool = False) -> np.ndarray | None:
    """复用知识库已有本机 BGE-small-zh ONNX；模型未就绪时静默返回 None，不影响主链路。"""
    clean = (text or "").strip()
    if not clean:
        return None
    try:
        from app.core.knowledge.vectors import embed_texts, vector_index_ready

        if not vector_index_ready():
            return None
        vecs = embed_texts([clean[:512]], is_query=is_query)
        if vecs.size:
            return np.asarray(vecs[0], dtype=np.float32)
    except Exception:
        return None
    return None


def _vec_to_blob(vec: np.ndarray | None) -> bytes | None:
    if vec is None:
        return None
    return np.asarray(vec, dtype=np.float32).tobytes()


def _blob_to_vec(blob: bytes | None) -> np.ndarray | None:
    if not blob:
        return None
    try:
        arr = np.frombuffer(blob, dtype=np.float32)
        return arr if arr.size > 0 else None
    except Exception:
        return None


def _cosine(a: np.ndarray | None, b: np.ndarray | None) -> float:
    if a is None or b is None or a.shape != b.shape or a.size == 0:
        return 0.0
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(a, b) / denom)


# ---------- L1 短期会话记忆与 Codex 阈值滚动压缩 ----------

def _format_history_entry(msg: dict[str, Any]) -> dict[str, str] | None:
    role = msg.get("role")
    if role not in {"user", "assistant"}:
        return None
    if role == "user":
        text = (msg.get("text") or "").strip()
        return {"role": "user", "content": text[:12000]} if text else None
    res = msg.get("result") or {}
    if res.get("response_type") == "chat":
        text = (res.get("reply") or msg.get("text") or "").strip()
    else:
        summary_narrative = ((res.get("report") or {}).get("summary") or {}).get("narrative")
        text = (summary_narrative or res.get("diagnosis") or msg.get("text") or "").strip()
        risks = res.get("risks") or []
        if risks:
            risk_titles = "；".join(
                str(r.get("title") or r.get("object") or "") for r in risks[:8] if r.get("title") or r.get("object")
            )
            if risk_titles:
                text = f"{text}\n（上轮识别的重点对象/风险：{risk_titles}）"
        recs = res.get("recommendations") or []
        if recs:
            rec_line = "；".join(str(x).strip() for x in recs[:5] if str(x).strip())
            if rec_line:
                text = f"{text}\n（上轮建议措施：{rec_line}）"
    return {"role": "assistant", "content": text[:16000]} if text else None


def _deterministic_compact(existing_summary: str, messages: list[dict[str, str]]) -> str:
    """当 LLM 不可用或压缩失败时的确定性兜底摘要，保证永不丢失关键信息。"""
    codes: list[str] = []
    seen_codes: set[str] = set()
    user_points: list[str] = []
    asst_points: list[str] = []
    for m in messages:
        c = (m.get("content") or "").strip()
        if not c:
            continue
        for kw in _CODE_TOKEN_RE.findall(c):
            u = kw.upper()
            if u not in seen_codes:
                seen_codes.add(u)
                codes.append(u)
        first_line = c.splitlines()[0][:90]
        if m.get("role") == "user":
            user_points.append(first_line)
        else:
            asst_points.append(first_line)
    parts: list[str] = []
    if existing_summary.strip():
        parts.append(existing_summary.strip()[:400])
    parts.append(
        "\n".join(
            [
                f"- 已查范围：涉及对象 {', '.join(codes[:8]) if codes else '见历史问答'}；用户提问要点：{'；'.join(user_points[-3:]) or '无'}",
                f"- 关键数值与风险：{'；'.join(asst_points[-3:]) or '无'}",
                "- 人工确认与偏好：见历史对话记录",
                "- 待继续排查：按最新追问延续分析",
            ]
        )
    )
    return "\n".join(parts).strip()[:L1_SUMMARY_MAX_CHARS]


def compact_messages(existing_summary: str, messages: list[dict[str, str]]) -> str:
    """将旧对话增量合并进结构化滚动摘要；LLM 失败时自动退化为确定性摘要。"""
    if not messages:
        return (existing_summary or "").strip()
    transcript = "\n".join(
        f"{'用户' if m['role'] == 'user' else '助手'}：{m['content'][:2000]}" for m in messages
    )
    user_prompt = (
        f"【已有历史摘要】\n{existing_summary.strip() or '（无）'}\n\n"
        f"【新增待压缩的较早对话】\n{transcript}\n\n"
        "请合并输出更新后的 4 槽位工作摘要："
    )
    settings = get_settings()
    if settings.llm_api_key and settings.llm_base_url and settings.llm_model:
        try:
            text = chat_completion(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": _COMPACT_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.1,
                max_tokens=1500,
                timeout=25.0,
            )
            clean = (text or "").strip()
            if clean:
                return clean[:L1_SUMMARY_MAX_CHARS]
        except (LLMClientError, Exception) as exc:  # noqa: BLE001
            logger.info("L1 对话压缩降级为确定性摘要：%s", exc)
    return _deterministic_compact(existing_summary, messages)


def load_conversation_memory(
    conversation_id: str | None,
    *,
    current_user_text: str,
    budget_tokens: int | None = None,
    trigger_ratio: float | None = None,
    keep_tail_ratio: float | None = None,
    min_tail_messages: int = L1_MIN_TAIL_MESSAGES,
) -> tuple[str | None, list[dict[str, str]]]:
    """按 Codex 75% 预算阈值加载并按需增量压缩短期会话记忆（默认开足 1M 上下文）。

    返回 `(rolling_summary, recent_messages)`：
    - 当累计 Token 低于 75% 预算时，保留完整原文不压缩；
    - 当达到或超过 75% 预算时，将较早轮次压缩合并进 `conversations.summary` 并保留最近尾窗原文。
    """
    settings = get_settings()
    eff_budget = int(budget_tokens if budget_tokens is not None else settings.llm_context_window or L1_CONTEXT_BUDGET_TOKENS)
    eff_trigger = float(trigger_ratio if trigger_ratio is not None else settings.llm_compact_trigger_ratio or L1_COMPACT_TRIGGER_RATIO)
    eff_keep = float(keep_tail_ratio if keep_tail_ratio is not None else settings.llm_keep_tail_ratio or L1_KEEP_TAIL_RATIO)
    if not conversation_id:
        return None, []
    try:
        conv = conv_store.get_conversation(conversation_id)
    except Exception:
        return None, []
    if not conv:
        return None, []

    raw_msgs = list(conv.get("messages") or [])
    while raw_msgs and raw_msgs[-1].get("role") == "assistant" and raw_msgs[-1].get("status") in {
        "queued",
        "running",
        "waiting_input",
    }:
        raw_msgs.pop()
    if (
        raw_msgs
        and raw_msgs[-1].get("role") == "user"
        and (raw_msgs[-1].get("text") or "").strip() == (current_user_text or "").strip()
    ):
        raw_msgs.pop()

    existing_summary = (conv.get("summary") or "").strip()
    upto_id = conv.get("summary_upto_message_id")
    start_idx = 0
    if upto_id:
        for idx, m in enumerate(raw_msgs):
            if m.get("id") == upto_id:
                start_idx = idx + 1
                break

    active_pairs: list[tuple[str, dict[str, str]]] = []
    for m in raw_msgs[start_idx:]:
        entry = _format_history_entry(m)
        if entry:
            active_pairs.append((str(m.get("id") or ""), entry))

    total_tokens = estimate_tokens(existing_summary) + sum(estimate_tokens(e["content"]) for _, e in active_pairs)
    trigger_tokens = max(200, int(eff_budget * eff_trigger))

    if total_tokens >= trigger_tokens and len(active_pairs) > min_tail_messages:
        keep_budget = max(200, int(eff_budget * eff_keep))
        tail_count = 0
        tail_tokens = 0
        for _, entry in reversed(active_pairs):
            t = estimate_tokens(entry["content"])
            if tail_count < min_tail_messages or (tail_tokens + t <= keep_budget):
                tail_count += 1
                tail_tokens += t
            else:
                break
        # 尽量从 user 消息边界切分，避免截断成孤立的 assistant 回复
        split_idx = len(active_pairs) - tail_count
        if split_idx > 0 and split_idx < len(active_pairs) and active_pairs[split_idx][1]["role"] == "assistant":
            if split_idx > 1:
                split_idx -= 1
        if split_idx > 0:
            to_compact = active_pairs[:split_idx]
            tail_pairs = active_pairs[split_idx:]
            new_summary = compact_messages(existing_summary, [e for _, e in to_compact])
            new_upto_id = to_compact[-1][0] or None
            try:
                conv_store.update_conversation_summary(
                    conversation_id,
                    summary=new_summary,
                    upto_message_id=new_upto_id,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("保存 L1 会话摘要失败：%s", exc)
            return new_summary or None, [e for _, e in tail_pairs]

    return existing_summary or None, [e for _, e in active_pairs]


def _extract_active_history(conv: dict[str, Any]) -> tuple[str, list[tuple[str, dict[str, str]]]]:
    raw_msgs = list(conv.get("messages") or [])
    existing_summary = (conv.get("summary") or "").strip()
    upto_id = conv.get("summary_upto_message_id")
    start_idx = 0
    if upto_id:
        for idx, m in enumerate(raw_msgs):
            if m.get("id") == upto_id:
                start_idx = idx + 1
                break
    active_pairs: list[tuple[str, dict[str, str]]] = []
    for m in raw_msgs[start_idx:]:
        if m.get("role") == "assistant" and m.get("status") in {"queued", "running", "waiting_input"}:
            continue
        entry = _format_history_entry(m)
        if entry:
            active_pairs.append((str(m.get("id") or ""), entry))
    return existing_summary, active_pairs


def get_conversation_context_stats(
    conversation_id: str,
    *,
    keep_tail_messages: int = 4,
) -> dict[str, Any] | None:
    """计算会话当前上下文用量与可手动压缩状态，用于前端实时用量指示与 /compact 按钮。"""
    conv = conv_store.get_conversation(conversation_id)
    if not conv:
        return None
    settings = get_settings()
    context_window = int(settings.llm_context_window or L1_CONTEXT_BUDGET_TOKENS)
    trigger_ratio = float(settings.llm_compact_trigger_ratio or L1_COMPACT_TRIGGER_RATIO)
    compact_trigger_tokens = max(200, int(context_window * trigger_ratio))

    existing_summary, active_pairs = _extract_active_history(conv)
    summary_tokens = estimate_tokens(existing_summary) if existing_summary else 0
    active_tokens = sum(estimate_tokens(e["content"]) for _, e in active_pairs)
    total_tokens = summary_tokens + active_tokens
    usage_ratio = round(min(1.0, total_tokens / max(1, context_window)), 4)

    return {
        "conversation_id": conversation_id,
        "message_count": len(conv.get("messages") or []),
        "active_message_count": len(active_pairs),
        "summary_tokens": summary_tokens,
        "active_tokens": active_tokens,
        "total_tokens": total_tokens,
        "context_window": context_window,
        "compact_trigger_tokens": compact_trigger_tokens,
        "usage_ratio": usage_ratio,
        "has_summary": bool(existing_summary),
        "summary_preview": existing_summary[:240] if existing_summary else "",
        "summary_updated_at": conv.get("summary_updated_at"),
        "can_compact": len(active_pairs) > keep_tail_messages,
    }


def force_compact_conversation(
    conversation_id: str,
    *,
    keep_tail_messages: int = 4,
) -> dict[str, Any] | None:
    """人工一键压缩（类似 Codex /compact）：保留最近 2 轮（4 条）原文，将更早历史折叠入滚动摘要。"""
    conv = conv_store.get_conversation(conversation_id)
    if not conv:
        return None
    existing_summary, active_pairs = _extract_active_history(conv)
    before_tokens = (estimate_tokens(existing_summary) if existing_summary else 0) + sum(
        estimate_tokens(e["content"]) for _, e in active_pairs
    )
    if len(active_pairs) <= keep_tail_messages:
        stats = get_conversation_context_stats(conversation_id, keep_tail_messages=keep_tail_messages) or {}
        return {
            **stats,
            "compacted": False,
            "compacted_messages": 0,
            "tokens_before": before_tokens,
            "tokens_after": stats.get("total_tokens", before_tokens),
            "message": "当前未压缩对话较少（不超过 2 轮），无需压缩",
        }

    split_idx = len(active_pairs) - keep_tail_messages
    if split_idx > 1 and active_pairs[split_idx][1]["role"] == "assistant":
        split_idx -= 1
    to_compact = active_pairs[:split_idx]
    new_summary = compact_messages(existing_summary, [e for _, e in to_compact])
    new_upto_id = to_compact[-1][0] or None
    conv_store.update_conversation_summary(
        conversation_id,
        summary=new_summary,
        upto_message_id=new_upto_id,
    )
    stats = get_conversation_context_stats(conversation_id, keep_tail_messages=keep_tail_messages) or {}
    after_tokens = int(stats.get("total_tokens", before_tokens))
    saved_tokens = max(0, before_tokens - after_tokens)
    return {
        **stats,
        "compacted": True,
        "compacted_messages": len(to_compact),
        "tokens_before": before_tokens,
        "tokens_after": after_tokens,
        "tokens_saved": saved_tokens,
        "message": f"已将较早 {len(to_compact)} 条消息折叠进工作摘要，释放约 {saved_tokens} tokens",
    }


# ---------- L2 跨会话长期记忆（写入、去重、混合召回） ----------

def save_long_term_memory(
    *,
    content: str,
    category: str = "preference",
    scenario: str = "general",
    source: str = "agent",
    source_conversation_id: str | None = None,
    ttl_days: int | None = None,
    scope: str | None = None,
    owner_user_id: str | None = None,
    created_by: str | None = None,
) -> dict[str, Any]:
    """写入或去重更新一条跨会话长期记忆（支持个人私有/团队共享隔离）。"""
    clean = (content or "").strip()[:600]
    if not clean:
        raise ValueError("记忆内容不能为空")
    cat = category if category in conv_store.MEMORY_CATEGORY_LABELS else "preference"
    sc = scenario if scenario in conv_store.MEMORY_SCENARIO_LABELS else "general"
    norm_scope = (
        scope.strip().lower()
        if scope in {"personal", "team"}
        else ("personal" if owner_user_id and cat == "preference" else "team")
    )
    eff_owner = owner_user_id if norm_scope == "personal" else None
    expires_at: str | None = None
    if ttl_days is not None:
        try:
            days = max(1, min(int(ttl_days), 365))
            expires_at = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError):
            expires_at = None

    keywords = extract_keywords(clean)
    vec = _safe_embed(clean, is_query=False)
    blob = _vec_to_blob(vec)

    # 去重：同一归属作用域 + 场景 + 分类下，若字面高度重合或向量余弦 >= 0.88，则更新原条目而不是重复堆叠
    existing = conv_store.list_memories(
        category=cat,
        scenario=sc,
        scope=norm_scope,
        visible_to_user_id=eff_owner,
        include_disabled=False,
        include_expired=False,
        include_embedding=True,
        limit=100,
    )
    norm_new = re.sub(r"\s+", "", clean).lower()
    dup_id: str | None = None
    for row in existing:
        norm_old = re.sub(r"\s+", "", str(row.get("content") or "")).lower()
        if norm_old == norm_new:
            dup_id = row["id"]
            break
        if vec is not None and row.get("embedding"):
            sim = _cosine(vec, _blob_to_vec(row.get("embedding")))
            if sim >= 0.88:
                dup_id = row["id"]
                break

    if dup_id:
        updated = conv_store.update_memory(
            dup_id,
            {
                "content": clean,
                "keywords": keywords,
                "embedding": blob,
                "expires_at": expires_at,
                "enabled": True,
            },
        )
        return {"action": "updated", "memory": updated}

    created = conv_store.create_memory(
        content=clean,
        category=cat,
        scenario=sc,
        keywords=keywords,
        source=source,
        source_conversation_id=source_conversation_id,
        embedding=blob,
        enabled=True,
        expires_at=expires_at,
        scope=norm_scope,
        owner_user_id=eff_owner,
        created_by=created_by,
    )
    return {"action": "created", "memory": created}


def retrieve_long_term_memories(
    *,
    query: str,
    scenario: str,
    limit: int = 6,
    touch: bool = True,
    user_id: str | None = None,
    team_only: bool = False,
) -> list[dict[str, Any]]:
    """混合召回跨会话长期记忆（支持个人私有 + 团队共享隔离；定时巡检 team_only=True 仅召回团队记忆）：
    1. 当前场景/通用的 preference（分析偏好）优先保底召回（最多 3 条）；
    2. 其余条目按【精确编号/实体词命中（强权重）+ 中文领域词命中 + 可选本地 BGE 向量相似度】综合排序。
    """
    sc = scenario if scenario in {"led", "smt"} else "general"
    scopes = [sc, "general"] if sc != "general" else ["general"]
    candidates = conv_store.list_memories(
        scenarios=scopes,
        visible_to_user_id=user_id,
        team_only=team_only,
        include_disabled=False,
        include_expired=False,
        include_embedding=True,
        limit=200,
    )
    if not candidates:
        return []

    q_text = (query or "").strip()
    q_upper = q_text.upper()
    q_codes = {m.upper() for m in _CODE_TOKEN_RE.findall(q_text) if m.upper() not in _GENERIC_ACRONYMS}
    q_terms = {t for t in _DOMAIN_TERMS if t in q_text}
    q_vec = _safe_embed(q_text, is_query=True)

    scored: list[tuple[float, dict[str, Any]]] = []
    for row in candidates:
        content = str(row.get("content") or "")
        row_kws = [str(k) for k in (row.get("keywords") or [])]
        score = 0.0
        # 场景精确匹配略高于通用
        if row.get("scenario") == sc and sc != "general":
            score += 0.12
        # 全局分析偏好保底基础分
        if row.get("category") == "preference":
            score += 0.42
        # 精确编号命中（如 BS250G / WB-01）给予最高区分度，防止向量串台
        row_codes = {
            k.upper()
            for k in row_kws
            if _CODE_TOKEN_RE.fullmatch(k) and k.upper() not in _GENERIC_ACRONYMS
        }
        code_hits = q_codes & row_codes
        if code_hits:
            score += 0.65 * len(code_hits)
        elif row.get("category") != "preference" and q_codes and row_codes and not code_hits:
            # 非全局偏好且查询和记忆明确指向不同编号时适度降权，减少串台
            score -= 0.18
        # 领域词 / 字面子串命中
        term_hits = q_terms & {k for k in row_kws if k in _DOMAIN_TERMS}
        if term_hits:
            score += 0.18 * min(3, len(term_hits))
        if q_upper and any(c in content.upper() for c in q_codes):
            score += 0.25
        # 本机 BGE-small-zh 语义加分（可选）
        if q_vec is not None and row.get("embedding"):
            cos = _cosine(q_vec, _blob_to_vec(row.get("embedding")))
            if cos > 0.35:
                score += 0.45 * cos

        clean_row = dict(row)
        clean_row.pop("embedding", None)
        clean_row["relevance_score"] = round(score, 3)
        if score >= 0.35:
            scored.append((score, clean_row))

    scored.sort(key=lambda pair: (pair[0], pair[1].get("updated_at") or ""), reverse=True)
    picked = [item for _, item in scored[: max(1, limit)]]
    if touch and picked:
        try:
            conv_store.touch_memories_used([p["id"] for p in picked])
        except Exception:
            pass
    return picked


def format_memories_for_prompt(memories: list[dict[str, Any]]) -> str:
    if not memories:
        return ""
    lines = [
        "[长期记忆与用户偏好（仅用于聚焦排查方向、输出风格与背景参考；严禁把记忆当作当前批次 MOM 实测事实或直接根因，一切结论必须以本轮工具查询到的实时数据为准）]"
    ]
    for m in memories:
        cat = m.get("category_label") or m.get("category") or "记忆"
        sc = m.get("scenario_label") or m.get("scenario") or "通用"
        exp = f"，有效期至 {m['expires_at'][:10]}" if m.get("expires_at") else ""
        lines.append(f"- [{cat} · {sc}{exp}] {m.get('content')}")
    return "\n".join(lines)


# ---------- L3 历史风险情景记忆（联动 risk_events） ----------

def search_historical_risks(
    *,
    scenario: str | None = None,
    status: str | None = None,
    query: str | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    """查询历史风险台账，让 Agent 跨会话感知已发现、跟踪中或已关闭的质量风险。"""
    sc = scenario if scenario in {"led", "smt"} else None
    st = status if status in {"pending", "tracking", "closed"} else None
    data = conv_store.list_risk_events(
        scenario=sc,
        status=st,
        keyword=(query or "").strip() or None,
        page=1,
        page_size=max(1, min(int(limit), 20)),
    )
    records = data.get("records") or []
    compact = []
    for r in records:
        compact.append(
            {
                "id": r.get("id"),
                "title": r.get("title"),
                "object": r.get("object_display") or r.get("object"),
                "check_item": r.get("check_item"),
                "scenario": r.get("scenario_label") or r.get("scenario"),
                "severity": r.get("severity_label") or r.get("severity"),
                "status": r.get("status_label") or r.get("status"),
                "occurrence_count": r.get("occurrence_count"),
                "last_seen_at": r.get("last_seen_at"),
                "evidence_source": r.get("evidence_source"),
                "evidence": str(r.get("evidence") or "")[:180],
            }
        )
    return {
        "total": data.get("total", len(compact)),
        "overview": data.get("overview") or {},
        "records": compact,
    }


def format_active_risks_for_prompt(scenario: str, *, limit: int = 5) -> str:
    """将当前场景近期活跃（待确认/跟踪中）历史风险整理为精简背景注入上下文。"""
    try:
        pending = conv_store.list_risk_events(scenario=scenario, status="pending", page=1, page_size=limit).get("records") or []
        tracking = conv_store.list_risk_events(scenario=scenario, status="tracking", page=1, page_size=limit).get("records") or []
    except Exception:
        return ""
    merged = (tracking + pending)[:limit]
    if not merged:
        return ""
    lines = [
        "[历史风险台账摘要（跨会话情景记忆：用于对比本轮是新增风险、持续存在还是已缓解；若需明细可调用 search_historical_risks）]"
    ]
    for r in merged:
        title = r.get("title") or "未命名风险"
        obj = r.get("object_display") or r.get("object") or ""
        st = r.get("status_label") or r.get("status") or ""
        sev = r.get("severity_label") or r.get("severity") or ""
        cnt = r.get("occurrence_count") or 1
        src = r.get("evidence_source") or ""
        lines.append(f"- [{st}/{sev}风险 · 已出现{cnt}次] {title}（对象：{obj}；来源：{src}）")
    return "\n".join(lines)


# ---------- Post-turn 异步隐式记忆提取器（防漏记 + 严防幻觉污染） ----------

# 仅当用户原话中出现偏好/产线状态/已核实结论的线索词时才触发后台提取，避免纯查数/寒暄浪费 Token 与误提取
_EXTRACTION_CUE_RE = re.compile(
    r"(记住|记一下|备注|以后|平时|默认|优先|重点看|习惯|只看|排除|忽略|"
    r"停机|检修|维修|保养|换线|试产|新换|刚换|已确认|已经确认|核实了|核实过|现场情况|补充一下|顺便说)",
)

# 明显是纯疑问/猜测且无陈述性偏好时，提取提示词会拒绝写入
_POST_TURN_EXTRACT_PROMPT = (
    "你是工业质量分析助手的长期记忆审核提取器。请从「用户原话」中判断是否包含值得跨会话保存的长期记忆。\n"
    "严格规则（宁缺毋滥）：\n"
    "1. 只提取以下 3 类明确陈述：\n"
    "   - preference：用户明确表达的长期分析偏好/输出习惯（如“以后默认优先看 BS250G”“每次帮我按设备对比”）。\n"
    "   - line_context：用户陈述的明确产线背景/设备状态（如“WB-03 这周停机检修”“新换了一批金线试产”），此类必须设置合理 ttl_days（如 7 或 14）。\n"
    "   - verified_note：用户明确宣布已在现场核实确认的结论（如“现场确认 WB-01 是来料批次问题”）。\n"
    "2. **严禁提取**：\n"
    "   - 未经核实的猜测或提问（如“是不是劈刀磨损了？”“可能是胶水问题吗？”）；\n"
    "   - 助手的推理结论或本轮临时统计数字（如合格率、样本数）；\n"
    "   - 一次性查询指令（如“帮我查近7天良率”）。\n"
    "3. 严格只输出 JSON 数组，没有可提取内容时输出 `[]`。每项格式：\n"
    '   `[{"category": "preference|line_context|verified_note", "scenario": "led|smt|general", "content": "简洁明确的中文陈述(10-80字)", "ttl_days": null或整数}]`\n'
    "4. 绝不输出任何解释文字或 Markdown 代码围栏。"
)


def _should_run_post_turn_extraction(user_text: str, *, tool_names: list[str] | None = None) -> bool:
    clean = (user_text or "").strip()
    if len(clean) < 6:
        return False
    # 若当轮 Agent 已经显式调用了 save_memory，避免重复提取
    if tool_names and "save_memory" in tool_names:
        return False
    return bool(_EXTRACTION_CUE_RE.search(clean))


def _parse_extracted_items(raw_text: str) -> list[dict[str, Any]]:
    text = (raw_text or "").strip()
    if not text:
        return []
    text = re.sub(r"^```(?:json)?\s*\n?|\n?```\s*$", "", text, flags=re.I).strip()
    m = re.search(r"\[[\s\S]*\]", text)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    if not isinstance(arr, list):
        return []
    out: list[dict[str, Any]] = []
    for item in arr[:3]:
        if not isinstance(item, dict):
            continue
        content = str(item.get("content") or "").strip()
        cat = str(item.get("category") or "").strip()
        if not content or len(content) < 6 or cat not in conv_store.MEMORY_CATEGORY_LABELS:
            continue
        # 防污染兜底：拒收问句或明显推测口吻
        if content.endswith(("?", "？")) or any(w in content for w in ("是不是", "可能因为", "猜测", "怀疑是")):
            continue
        sc = str(item.get("scenario") or "general").strip().lower()
        if sc not in conv_store.MEMORY_SCENARIO_LABELS:
            sc = "general"
        ttl = item.get("ttl_days")
        if cat == "line_context" and ttl is None:
            ttl = 7
        out.append({"category": cat, "scenario": sc, "content": content[:200], "ttl_days": ttl})
    return out


def extract_post_turn_memories(
    *,
    user_text: str,
    assistant_text: str = "",
    scenario: str = "led",
    conversation_id: str | None = None,
    tool_names: list[str] | None = None,
    owner_user_id: str | None = None,
    created_by: str | None = None,
) -> list[dict[str, Any]]:
    """同步执行单次 Post-turn 隐式记忆提取并去重落库。"""
    if not _should_run_post_turn_extraction(user_text, tool_names=tool_names):
        return []
    settings = get_settings()
    if not (settings.llm_api_key and settings.llm_base_url and settings.llm_model):
        return []

    prompt = (
        f"当前业务场景：{scenario}\n"
        f"用户原话：{user_text[:1000]}\n"
        f"助手回复摘要（仅辅助理解上下文，严禁把助手推测写入记忆）：{(assistant_text or '')[:400]}\n"
        "请判断用户原话中是否有应长期保存的记忆，严格输出 JSON 数组："
    )
    try:
        raw = chat_completion(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": _POST_TURN_EXTRACT_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.0,
            max_tokens=500,
            timeout=25.0,
        )
    except (LLMClientError, Exception) as exc:  # noqa: BLE001
        logger.info("Post-turn 记忆提取跳过：%s", exc)
        return []

    items = _parse_extracted_items(raw)
    saved: list[dict[str, Any]] = []
    for item in items:
        try:
            # 隐式自动提取永远写入个人私有记忆（当存在登录用户时），杜绝污染团队共享记忆
            res = save_long_term_memory(
                content=item["content"],
                category=item["category"],
                scenario=item["scenario"] if item["scenario"] != "general" else (scenario if scenario in {"led", "smt"} else "general"),
                source="auto_extract",
                source_conversation_id=conversation_id,
                ttl_days=item.get("ttl_days"),
                scope="personal" if owner_user_id else "team",
                owner_user_id=owner_user_id,
                created_by=created_by,
            )
            if res.get("memory"):
                saved.append(res["memory"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("Post-turn 记忆保存失败：%s", exc)
    return saved


def maybe_extract_memories_after_turn(
    *,
    user_text: str,
    assistant_text: str = "",
    scenario: str = "led",
    conversation_id: str | None = None,
    tool_names: list[str] | None = None,
    owner_user_id: str | None = None,
    created_by: str | None = None,
    background: bool = True,
) -> list[dict[str, Any]]:
    """分析/对话完成后按需异步补提取用户夹带的隐式偏好或产线背景，不阻塞主回复。"""
    if not _should_run_post_turn_extraction(user_text, tool_names=tool_names):
        return []
    if not background:
        return extract_post_turn_memories(
            user_text=user_text,
            assistant_text=assistant_text,
            scenario=scenario,
            conversation_id=conversation_id,
            tool_names=tool_names,
            owner_user_id=owner_user_id,
            created_by=created_by,
        )

    def _bg() -> None:
        try:
            extract_post_turn_memories(
                user_text=user_text,
                assistant_text=assistant_text,
                scenario=scenario,
                conversation_id=conversation_id,
                tool_names=tool_names,
                owner_user_id=owner_user_id,
                created_by=created_by,
            )
        except Exception:
            logger.exception("后台 Post-turn 记忆提取异常")

    threading.Thread(target=_bg, name="mem-extract", daemon=True).start()
    return []
