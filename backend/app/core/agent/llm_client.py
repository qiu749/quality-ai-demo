"""OpenAI 兼容的 Chat Completions 客户端。优先 stream=true，支持普通文本与原生 tool_calls。"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

USER_AGENT = "quality-ai-demo/1.0"
DEFAULT_TIMEOUT = 90.0

_LEAKED_BLOCK_PATTERNS = [
    re.compile(r"<tool_calls(?::[\w-]+)?>[\s\S]*?</tool_calls(?::[\w-]+)?>", re.I),
    re.compile(r"<tool_call(?::[\w-]+)?>[\s\S]*?</tool_call(?::[\w-]+)?>", re.I),
    re.compile(r"<function_calls?>[\s\S]*?</function_calls?>", re.I),
    re.compile(r"<invoke\b[^>]*>[\s\S]*?</invoke>", re.I),
    re.compile(r"<think(?:ing)?>[\s\S]*?</think(?:ing)?>", re.I),
]
_LEAKED_UNCLOSED_RE = re.compile(r"<(?:tool_calls?|function_calls?|think(?:ing)?)(?::[\w-]+)?>[\s\S]*$", re.I)
_LEAKED_ORPHAN_TAG_RE = re.compile(r"</?(?:tool_calls?|arg_key|arg_value|function_calls?|invoke|think(?:ing)?)(?::[\w-]+)?>", re.I)
_INLINE_TOOL_CALL_RE = re.compile(r"<tool_call(?::([\w-]+))?>([\s\S]*?)</tool_call(?::[\w-]+)?>", re.I)
_INLINE_ARG_PAIR_RE = re.compile(
    r"<arg_key(?::[\w-]+)?>([\s\S]*?)</arg_key(?::[\w-]+)?>\s*<arg_value(?::[\w-]+)?>([\s\S]*?)</arg_value(?::[\w-]+)?>",
    re.I,
)
_STREAM_SUPPRESS_START_RE = re.compile(r"<(?:tool_calls?|function_calls?|think(?:ing)?)(?::[\w-]+)?>", re.I)


def strip_leaked_tool_markup(text: str) -> str:
    """移除部分 OpenAI 兼容网关泄露到正文中的伪 XML 工具调用或思考标签。"""
    out = text or ""
    if "<" not in out:
        return out
    for pat in _LEAKED_BLOCK_PATTERNS:
        out = pat.sub("", out)
    out = _LEAKED_UNCLOSED_RE.sub("", out)
    out = _LEAKED_ORPHAN_TAG_RE.sub("", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def extract_inline_xml_tool_calls(text: str) -> tuple[str, list[dict[str, Any]]]:
    """将模型误输出在 content 里的 <tool_calls:id><tool_call:id>...</tool_call:id></tool_calls:id>
    解析为标准 OpenAI tool_calls，并从面向用户的正文中彻底清除。
    """
    raw = text or ""
    if "<tool_call" not in raw.lower():
        return strip_leaked_tool_markup(raw), []
    parsed_calls: list[dict[str, Any]] = []
    for idx, match in enumerate(_INLINE_TOOL_CALL_RE.finditer(raw)):
        tag_id = (match.group(1) or "").strip()
        body = (match.group(2) or "").strip()
        if not body:
            continue
        # 工具名位于首个 <arg_key 之前
        first_arg = body.find("<arg_key")
        tool_name = (body[:first_arg] if first_arg >= 0 else body).strip()
        tool_name = re.sub(r"\s+", "", tool_name)
        if not tool_name or not re.match(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$", tool_name):
            continue
        args: dict[str, Any] = {}
        for k_raw, v_raw in _INLINE_ARG_PAIR_RE.findall(body):
            k = k_raw.strip()
            v_str = v_raw.strip()
            if not k:
                continue
            try:
                args[k] = json.loads(v_str)
            except Exception:
                args[k] = v_str
        parsed_calls.append(
            {
                "id": f"inline_{tag_id or idx}_{idx}",
                "type": "function",
                "function": {
                    "name": tool_name,
                    "arguments": json.dumps(args, ensure_ascii=False),
                },
            }
        )
    return strip_leaked_tool_markup(raw), parsed_calls


class LLMClientError(Exception):
    """LLM 调用失败。异常消息中不得包含密钥。"""


def _chat_url(base_url: str) -> str:
    return base_url.rstrip("/") + "/chat/completions"


def _headers(api_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }


def _redact(text: str, api_key: str = "") -> str:
    out = text or ""
    if api_key:
        out = out.replace(api_key, "[redacted]")
    return out


def _choice_text(payload: dict[str, Any]) -> str:
    choices = payload.get("choices") or []
    if not choices:
        return ""
    choice = choices[0] or {}
    delta = choice.get("delta")
    if isinstance(delta, dict) and delta.get("content"):
        return str(delta["content"])
    message = choice.get("message")
    if isinstance(message, dict) and message.get("content"):
        return str(message["content"])
    if choice.get("text"):
        return str(choice["text"])
    return ""


def _merge_tool_call_deltas(acc: dict[int, dict[str, Any]], raw_calls: list[Any]) -> None:
    for pos, tc in enumerate(raw_calls):
        if not isinstance(tc, dict):
            continue
        idx = tc.get("index")
        key = int(idx) if isinstance(idx, int) else pos
        slot = acc.setdefault(
            key,
            {
                "id": "",
                "type": "function",
                "function": {"name": "", "arguments": ""},
            },
        )
        if tc.get("id"):
            slot["id"] = str(tc["id"])
        if tc.get("type"):
            slot["type"] = str(tc["type"])
        fn = tc.get("function")
        if isinstance(fn, dict):
            if fn.get("name"):
                slot["function"]["name"] += str(fn["name"])
            if fn.get("arguments") is not None:
                slot["function"]["arguments"] += str(fn["arguments"])


def _finalize_tool_calls(acc: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx in sorted(acc.keys()):
        item = acc[idx]
        fn = item.get("function") or {}
        name = str(fn.get("name") or "").strip()
        if not name:
            continue
        out.append(
            {
                "id": item.get("id") or f"call_{idx}",
                "type": item.get("type") or "function",
                "function": {
                    "name": name,
                    "arguments": str(fn.get("arguments") or "{}"),
                },
            }
        )
    return out


def _parse_sse_turn(body: str) -> dict[str, Any]:
    parts: list[str] = []
    tool_acc: dict[int, dict[str, Any]] = {}
    finish_reason = ""
    for raw in body.splitlines():
        line = raw.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            payload = json.loads(data)
        except json.JSONDecodeError:
            continue
        choices = payload.get("choices") or []
        if not choices:
            continue
        choice = choices[0] or {}
        if choice.get("finish_reason"):
            finish_reason = str(choice["finish_reason"])
        delta = choice.get("delta")
        if isinstance(delta, dict):
            # 绝不将 reasoning_content 混入面向用户的 content
            if delta.get("content"):
                parts.append(str(delta["content"]))
            if isinstance(delta.get("tool_calls"), list):
                _merge_tool_call_deltas(tool_acc, delta["tool_calls"])
        else:
            piece = _choice_text(payload)
            if piece:
                parts.append(piece)
            msg = choice.get("message")
            if isinstance(msg, dict) and isinstance(msg.get("tool_calls"), list):
                _merge_tool_call_deltas(tool_acc, msg["tool_calls"])
    return {
        "content": "".join(parts).strip(),
        "tool_calls": _finalize_tool_calls(tool_acc),
        "finish_reason": finish_reason,
    }


def parse_completion_turn(body: str) -> dict[str, Any]:
    """从 SSE 或普通 JSON 响应体中取出助手文本与 tool_calls（忽略 reasoning_content）。"""
    raw = (body or "").strip()
    if not raw:
        return {"content": "", "tool_calls": [], "finish_reason": ""}
    if "data:" in raw:
        turn = _parse_sse_turn(raw)
        if turn["content"] or turn["tool_calls"]:
            return turn
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return _parse_sse_turn(raw)
    choices = payload.get("choices") or []
    choice = choices[0] if choices else {}
    msg = choice.get("message") if isinstance(choice, dict) else {}
    tool_acc: dict[int, dict[str, Any]] = {}
    if isinstance(msg, dict) and isinstance(msg.get("tool_calls"), list):
        _merge_tool_call_deltas(tool_acc, msg["tool_calls"])
    return {
        "content": _choice_text(payload).strip(),
        "tool_calls": _finalize_tool_calls(tool_acc),
        "finish_reason": str(choice.get("finish_reason") or "") if isinstance(choice, dict) else "",
    }


def parse_completion_body(body: str) -> str:
    """从 SSE 或普通 JSON 响应体中取出助手文本。"""
    return parse_completion_turn(body).get("content") or ""


def _read_response_text(resp: httpx.Response) -> str:
    chunks: list[str] = []
    for part in resp.iter_text():
        chunks.append(part)
    return "".join(chunks)


def chat_completion_turn(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    tool_choice: Any = None,
    timeout: float = DEFAULT_TIMEOUT,
    temperature: float = 0.2,
    max_tokens: int | None = None,
    client: httpx.Client | None = None,
    on_delta: Any = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """执行一次支持原生 tool_calls 的流式 Chat Completion，返回 {content, tool_calls, finish_reason}。"""
    if not base_url or not api_key or not model:
        raise LLMClientError("LLM 配置不完整：需要 LLM_BASE_URL、LLM_API_KEY 和 LLM_MODEL。")

    url = _chat_url(base_url)
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": True,
        "temperature": temperature,
    }
    if max_tokens is not None and int(max_tokens) > 0:
        payload["max_tokens"] = int(max_tokens)
    if tools:
        payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice
    close = client is None
    http = client or httpx.Client(timeout=timeout)
    try:
        with http.stream("POST", url, headers=_headers(api_key), json=payload) as resp:
            if resp.status_code >= 400:
                raw = _read_response_text(resp)
                snippet = _redact(raw[:400], api_key)
                raise LLMClientError(
                    f"LLM 接口返回 HTTP {resp.status_code}" + (f"：{snippet}" if snippet else "")
                )
            parts: list[str] = []
            tool_acc: dict[int, dict[str, Any]] = {}
            finish_reason = ""
            saw_sse = False
            raw_lines: list[str] = []
            suppress_stream = False
            for raw_line in resp.iter_lines():
                if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
                    return {
                        "content": strip_leaked_tool_markup("".join(parts)),
                        "tool_calls": [],
                        "finish_reason": "cancelled",
                    }
                raw_lines.append(raw_line)
                line = raw_line.strip()
                if not line.startswith("data:"):
                    continue
                saw_sse = True
                data = line[5:].strip()
                if not data or data == "[DONE]":
                    continue
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                choice = choices[0] or {}
                if choice.get("finish_reason"):
                    finish_reason = str(choice["finish_reason"])
                delta = choice.get("delta")
                if isinstance(delta, dict):
                    # 绝不将 reasoning_content 混入面向用户的 content 或流式吐字
                    piece = delta.get("content")
                    if piece:
                        piece_str = str(piece)
                        parts.append(piece_str)
                        if not suppress_stream and _STREAM_SUPPRESS_START_RE.search("".join(parts)):
                            suppress_stream = True
                        if callable(on_delta) and not suppress_stream:
                            try:
                                on_delta(piece_str)
                            except Exception:
                                pass
                    if isinstance(delta.get("tool_calls"), list):
                        _merge_tool_call_deltas(tool_acc, delta["tool_calls"])
                else:
                    piece = _choice_text(chunk)
                    if piece:
                        parts.append(piece)
                        if not suppress_stream and _STREAM_SUPPRESS_START_RE.search("".join(parts)):
                            suppress_stream = True
                        if callable(on_delta) and not suppress_stream:
                            try:
                                on_delta(piece)
                            except Exception:
                                pass
                    msg = choice.get("message")
                    if isinstance(msg, dict) and isinstance(msg.get("tool_calls"), list):
                        _merge_tool_call_deltas(tool_acc, msg["tool_calls"])
            if saw_sse:
                turn = {
                    "content": "".join(parts).strip(),
                    "tool_calls": _finalize_tool_calls(tool_acc),
                    "finish_reason": finish_reason,
                }
            else:
                turn = parse_completion_turn("\n".join(raw_lines))
                clean_preview = strip_leaked_tool_markup(turn.get("content") or "")
                if clean_preview and callable(on_delta):
                    try:
                        on_delta(clean_preview)
                    except Exception:
                        pass
        # 兜底解析/清理模型误把伪 XML 工具调用输出到正文的情况
        if tools and not turn["tool_calls"] and turn.get("content"):
            clean_text, inline_calls = extract_inline_xml_tool_calls(turn["content"])
            turn["content"] = clean_text
            if inline_calls:
                turn["tool_calls"] = inline_calls
        elif turn.get("content"):
            turn["content"] = strip_leaked_tool_markup(turn["content"])
        if not turn["content"] and not turn["tool_calls"]:
            raise LLMClientError("LLM 返回空内容。")
        return turn
    except LLMClientError:
        raise
    except httpx.TimeoutException as exc:
        raise LLMClientError("LLM 接口超时。") from exc
    except httpx.HTTPError as exc:
        raise LLMClientError(f"LLM 接口请求失败：{exc.__class__.__name__}") from exc
    finally:
        if close:
            http.close()


def chat_completion(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    timeout: float = DEFAULT_TIMEOUT,
    temperature: float = 0.2,
    max_tokens: int | None = None,
    client: httpx.Client | None = None,
) -> str:
    turn = chat_completion_turn(
        base_url=base_url,
        api_key=api_key,
        model=model,
        messages=messages,
        timeout=timeout,
        temperature=temperature,
        max_tokens=max_tokens,
        client=client,
    )
    text = turn.get("content") or ""
    if not text:
        raise LLMClientError("LLM 返回空内容。")
    return text
