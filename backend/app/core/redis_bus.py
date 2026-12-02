"""Redis 跨进程总线（任务队列 + 跨进程 SSE 事件流 + HITL 双向控制 + 共享缓存 + Session 缓存 + 分布式锁）。

- 当 REDIS_URL 为空时，所有读取返回 None / 未启用，系统自动回落本机内存模式，零外部依赖；
- 当 REDIS_URL 配置后，API 多进程、独立 Analysis Worker 池、独立 Scheduler 进程完全解耦，彻底消除“串 Worker”问题。
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from typing import Any

from app.config import get_settings

logger = logging.getLogger(__name__)

_CLIENT_LOCK = threading.Lock()
_REDIS_CLIENT: Any = None
_REDIS_URL_CACHED: str = ""

JOB_TTL_SEC = 7200
SESSION_CACHE_TTL_SEC = 300

QUEUE_ANALYSIS = "qai:queue:analysis"
QUEUE_PATROL = "qai:queue:patrol"


def redis_enabled() -> bool:
    return bool((get_settings().redis_url or "").strip())


def get_redis() -> Any | None:
    """懒加载并复用线程安全的 Redis 连接池客户端。"""
    global _REDIS_CLIENT, _REDIS_URL_CACHED
    url = (get_settings().redis_url or "").strip()
    if not url:
        return None
    if _REDIS_CLIENT is not None and _REDIS_URL_CACHED == url:
        return _REDIS_CLIENT
    with _CLIENT_LOCK:
        if _REDIS_CLIENT is not None and _REDIS_URL_CACHED == url:
            return _REDIS_CLIENT
        try:
            import redis
        except ImportError as exc:
            raise RuntimeError(
                "已配置 REDIS_URL，但缺少 redis 依赖，请执行 pip install 'redis>=5.0.0'"
            ) from exc
        _REDIS_CLIENT = redis.Redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=20,
            health_check_interval=30,
        )
        _REDIS_URL_CACHED = url
        return _REDIS_CLIENT


def reset_redis_client() -> None:
    """仅供单元测试重置客户端句柄。"""
    global _REDIS_CLIENT, _REDIS_URL_CACHED
    with _CLIENT_LOCK:
        _REDIS_CLIENT = None
        _REDIS_URL_CACHED = ""


def redis_ping() -> dict[str, Any]:
    r = get_redis()
    if r is None:
        return {"enabled": False, "connected": False}
    try:
        ok = bool(r.ping())
        return {"enabled": True, "connected": ok}
    except Exception as exc:  # noqa: BLE001
        return {"enabled": True, "connected": False, "error": exc.__class__.__name__}


# ---------- 1. Session 快缓存 & 秒级踢下线 ----------


def get_cached_session_user(session_id: str) -> dict[str, Any] | None:
    r = get_redis()
    if r is None or not session_id:
        return None
    try:
        raw = r.get(f"qai:sess:{session_id}")
        if raw is None:
            return None
        return json.loads(raw)
    except Exception:
        return None


def set_cached_session_user(session_id: str, user_dict: dict[str, Any], ttl_sec: int = SESSION_CACHE_TTL_SEC) -> None:
    r = get_redis()
    if r is None or not session_id:
        return
    try:
        r.setex(f"qai:sess:{session_id}", max(10, int(ttl_sec)), json.dumps(user_dict, ensure_ascii=False, default=str))
    except Exception:
        pass


def evict_cached_session(session_id: str) -> None:
    r = get_redis()
    if r is None or not session_id:
        return
    try:
        r.delete(f"qai:sess:{session_id}")
    except Exception:
        pass


# ---------- 2. 跨进程共享 MOM Token / 只读数据缓存 ----------


def shared_cache_get(namespace: str, key: str) -> dict[str, Any] | None:
    r = get_redis()
    if r is None:
        return None
    try:
        raw = r.get(f"qai:cache:{namespace}:{key}")
        if raw is None:
            return None
        return json.loads(raw)
    except Exception:
        return None


def shared_cache_set(namespace: str, key: str, payload: dict[str, Any], ttl_sec: int) -> None:
    r = get_redis()
    if r is None or ttl_sec <= 0:
        return
    try:
        r.setex(
            f"qai:cache:{namespace}:{key}",
            max(1, int(ttl_sec)),
            json.dumps(payload, ensure_ascii=False, default=str),
        )
    except Exception:
        pass


# ---------- 3. 分布式锁（防止多实例巡检重复触发 / MOM 并发重复登录） ----------


def acquire_lock(name: str, *, ttl_sec: int = 60) -> str | None:
    r = get_redis()
    if r is None:
        return "local"
    token = uuid.uuid4().hex
    try:
        ok = r.set(f"qai:lock:{name}", token, nx=True, ex=max(5, int(ttl_sec)))
        return token if ok else None
    except Exception:
        return None


def release_lock(name: str, token: str | None) -> None:
    if not token or token == "local":
        return
    r = get_redis()
    if r is None:
        return
    key = f"qai:lock:{name}"
    lua = """
    if redis.call('get', KEYS[1]) == ARGV[1] then
        return redis.call('del', KEYS[1])
    else
        return 0
    end
    """
    try:
        r.eval(lua, 1, key, token)
    except Exception:
        pass


# ---------- 4. 跨进程任务状态、队列、SSE 事件流与 HITL 控制总线 ----------


def _meta_key(job_id: str) -> str:
    return f"qai:job:{job_id}:meta"


def _events_key(job_id: str) -> str:
    return f"qai:job:{job_id}:events"


def _notify_channel(job_id: str) -> str:
    return f"qai:job:{job_id}:notify"


def _hitl_key(job_id: str) -> str:
    return f"qai:job:{job_id}:hitl"


def _cancel_key(job_id: str) -> str:
    return f"qai:job:{job_id}:cancel"


def save_job_state(job_id: str, state: dict[str, Any], ttl_sec: int = JOB_TTL_SEC) -> None:
    r = get_redis()
    if r is None:
        return
    r.setex(_meta_key(job_id), ttl_sec, json.dumps(state, ensure_ascii=False, default=str))


def load_job_state(job_id: str) -> dict[str, Any] | None:
    r = get_redis()
    if r is None:
        return None
    raw = r.get(_meta_key(job_id))
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def enqueue_job(job_id: str, request_payload: dict[str, Any], *, queue: str = QUEUE_ANALYSIS) -> int:
    """将可序列化的任务请求推入 Redis 队列，返回当前排队长度。"""
    r = get_redis()
    if r is None:
        return 0
    item = {"job_id": job_id, "request": request_payload, "enqueued_at": time.time()}
    qlen = int(r.rpush(queue, json.dumps(item, ensure_ascii=False, default=str)))
    return qlen


def dequeue_job(*, queues: tuple[str, ...] = (QUEUE_ANALYSIS, QUEUE_PATROL), timeout_sec: int = 5) -> dict[str, Any] | None:
    r = get_redis()
    if r is None:
        return None
    res = r.blpop(list(queues), timeout=max(1, int(timeout_sec)))
    if not res:
        return None
    _qname, raw = res
    try:
        return json.loads(raw)
    except Exception:
        return None


def append_job_event(job_id: str, event_type: str, data: dict[str, Any], ttl_sec: int = JOB_TTL_SEC) -> int:
    """追加 SSE 事件到 Redis List 并通过 Pub/Sub 唤醒正在阻塞等待的任意 API 节点。"""
    r = get_redis()
    if r is None:
        return 0
    ev_key = _events_key(job_id)
    # 先用占位计算 seq（单 Worker 写同一 job_id，保证严格递增）
    seq = int(r.llen(ev_key)) + 1
    event_obj = {"seq": seq, "type": event_type, "data": data}
    r.rpush(ev_key, json.dumps(event_obj, ensure_ascii=False, default=str))
    r.expire(ev_key, ttl_sec)
    r.publish(_notify_channel(job_id), str(seq))
    return seq


def read_job_events_blocking(job_id: str, *, after_seq: int = 0, timeout_sec: float = 12.0) -> tuple[list[dict[str, Any]], bool]:
    """跨进程读取增量 SSE 事件：优先立即返回已缓冲事件，否则通过 Pub/Sub 等待新事件唤醒。"""
    r = get_redis()
    if r is None:
        return [], True

    def _fetch() -> tuple[list[dict[str, Any]], bool]:
        raw_items = r.lrange(_events_key(job_id), max(0, int(after_seq)), -1)
        events = []
        for raw in raw_items:
            try:
                events.append(json.loads(raw))
            except Exception:
                continue
        meta = load_job_state(job_id)
        finished = bool(meta and meta.get("finished"))
        if meta is None and not events:
            return [], True
        done = finished and (after_seq + len(events) >= int(r.llen(_events_key(job_id))))
        return events, done

    events, done = _fetch()
    if events or done:
        return events, done

    pubsub = r.pubsub(ignore_subscribe_messages=True)
    try:
        pubsub.subscribe(_notify_channel(job_id))
        # 订阅后二次检查，防止 subscribe 间隙丢通知
        events, done = _fetch()
        if events or done:
            return events, done
        deadline = time.monotonic() + max(0.5, float(timeout_sec))
        while time.monotonic() < deadline:
            rem = max(0.1, min(1.0, deadline - time.monotonic()))
            msg = pubsub.get_message(timeout=rem)
            if msg is not None:
                return _fetch()
            meta = load_job_state(job_id)
            if meta and meta.get("finished"):
                return _fetch()
        return _fetch()
    finally:
        try:
            pubsub.close()
        except Exception:
            pass


def push_hitl_response(job_id: str, response_payload: dict[str, Any], ttl_sec: int = JOB_TTL_SEC) -> None:
    r = get_redis()
    if r is None:
        return
    key = _hitl_key(job_id)
    r.rpush(key, json.dumps(response_payload, ensure_ascii=False, default=str))
    r.expire(key, ttl_sec)


def wait_hitl_response(job_id: str, *, timeout_sec: float = 1.0) -> dict[str, Any] | None:
    r = get_redis()
    if r is None:
        return None
    res = r.blpop(_hitl_key(job_id), timeout=max(1, int(round(timeout_sec))))
    if not res:
        return None
    _k, raw = res
    try:
        return json.loads(raw)
    except Exception:
        return None


def mark_job_cancelled(job_id: str, ttl_sec: int = JOB_TTL_SEC) -> None:
    r = get_redis()
    if r is None:
        return
    r.setex(_cancel_key(job_id), ttl_sec, "1")
    push_hitl_response(job_id, {"decision": "cancelled", "cancelled": True}, ttl_sec=ttl_sec)


def is_job_cancelled(job_id: str) -> bool:
    r = get_redis()
    if r is None:
        return False
    try:
        return bool(r.exists(_cancel_key(job_id)))
    except Exception:
        return False
