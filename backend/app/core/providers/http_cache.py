"""进程内短时只读缓存：仅缓存成功的 MOM / 配粉 HTTP 响应，以及登录 token。

不把 token、密码写入日志或文件。失败响应不当成成功数据缓存。
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from app.timeutil import SHANGHAI


def now_shanghai_iso() -> str:
    return datetime.now(SHANGHAI).isoformat(timespec="seconds")


def make_cache_key(
    method: str,
    url: str,
    *,
    body: Any = None,
    params: Any = None,
) -> str:
    def canon(obj: Any) -> str:
        if obj is None:
            return ""
        return json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False)

    raw = f"{method.upper()}\n{url}\n{canon(params)}\n{canon(body)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass
class CacheEntry:
    value: Any
    cached_at: str
    ttl_sec: float
    expires_at: float

    def as_meta(self, *, cached: bool = True) -> dict[str, Any]:
        return {
            "cached": cached,
            "cache_ttl_sec": int(self.ttl_sec) if self.ttl_sec == int(self.ttl_sec) else self.ttl_sec,
            "cached_at": self.cached_at,
        }


class HttpTtlCache:
    def __init__(self, clock: Callable[[], float] | None = None, max_entries: int = 512):
        self._clock = clock or time.monotonic
        self._max_entries = max(1, int(max_entries))
        self._store: dict[str, CacheEntry] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> CacheEntry | None:
        now = self._clock()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            if now >= entry.expires_at:
                self._store.pop(key, None)
                return None
            return entry

    def set(self, key: str, value: Any, ttl_sec: float, *, cached_at: str | None = None) -> CacheEntry:
        ttl_sec = float(ttl_sec)
        now = self._clock()
        entry = CacheEntry(
            value=value,
            cached_at=cached_at or now_shanghai_iso(),
            ttl_sec=ttl_sec,
            expires_at=now + ttl_sec,
        )
        with self._lock:
            self._store[key] = entry
            if len(self._store) > self._max_entries:
                expired = [k for k, e in self._store.items() if now >= e.expires_at]
                for k in expired:
                    self._store.pop(k, None)
                if len(self._store) > self._max_entries:
                    # 淘汰最早过期的条目，控制内存上限
                    oldest = sorted(self._store.items(), key=lambda kv: kv[1].expires_at)
                    for k, _ in oldest[: len(self._store) - self._max_entries]:
                        self._store.pop(k, None)
        return entry

    def delete(self, key: str) -> None:
        with self._lock:
            self._store.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def size(self) -> int:
        now = self._clock()
        with self._lock:
            expired = [k for k, e in self._store.items() if now >= e.expires_at]
            for k in expired:
                self._store.pop(k, None)
            return len(self._store)


class TokenCache:
    """内存中的登录 token。只保存是否存在与过期时间，调用方不要把 token 打到日志。"""

    def __init__(self, clock: Callable[[], float] | None = None):
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._tokens: dict[str, tuple[str, float]] = {}

    def get(self, key: str) -> str | None:
        now = self._clock()
        with self._lock:
            item = self._tokens.get(key)
            if not item:
                return None
            token, expires_at = item
            if now >= expires_at:
                self._tokens.pop(key, None)
                return None
            return token

    def set(self, key: str, token: str, ttl_sec: float) -> None:
        with self._lock:
            self._tokens[key] = (token, self._clock() + float(ttl_sec))

    def invalidate(self, key: str) -> None:
        with self._lock:
            self._tokens.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._tokens.clear()

    def has_valid(self, key: str) -> bool:
        return self.get(key) is not None


_http_cache = HttpTtlCache()
_token_cache = TokenCache()


def get_http_cache() -> HttpTtlCache:
    return _http_cache


def get_token_cache() -> TokenCache:
    return _token_cache


def reset_caches(clock: Callable[[], float] | None = None) -> None:
    """测试或切换配置时清空进程内缓存。"""
    global _http_cache, _token_cache
    _http_cache = HttpTtlCache(clock=clock)
    _token_cache = TokenCache(clock=clock)
