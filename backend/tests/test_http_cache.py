from __future__ import annotations

import httpx
import pytest

from app.config import get_settings
from app.core.providers.base import reset_provider
from app.core.providers.http_cache import (
    HttpTtlCache,
    get_http_cache,
    make_cache_key,
    reset_caches,
)
from app.core.providers.mom_api import MOMApiProvider


def test_make_cache_key_stable_for_same_body():
    a = make_cache_key("POST", "http://example/page", body={"size": 5, "current": 1})
    b = make_cache_key("POST", "http://example/page", body={"current": 1, "size": 5})
    c = make_cache_key("POST", "http://example/page", body={"current": 2, "size": 5})
    assert a == b
    assert a != c


def test_ttl_expiry_refetches_from_store():
    now = [1000.0]
    cache = HttpTtlCache(clock=lambda: now[0])
    cache.set("k", {"ok": True}, ttl_sec=120)
    assert cache.get("k") is not None
    now[0] += 119
    assert cache.get("k") is not None
    now[0] += 2
    assert cache.get("k") is None


@pytest.fixture
def install_real_settings(monkeypatch):
    def _install(ttl: int = 120):
        monkeypatch.setenv("DATA_SOURCE", "real")
        monkeypatch.setenv("MOM_LOGIN_ACCOUNT", "demo-account")
        monkeypatch.setenv("MOM_LOGIN_PASSWORD", "demo-password")
        monkeypatch.setenv("CACHE_TTL_SEC", str(ttl))
        monkeypatch.setenv("STANDARDS_CACHE_TTL_SEC", "600")
        monkeypatch.setenv("TOKEN_TTL_SEC", "1200")
        get_settings.cache_clear()
        reset_provider()
        reset_caches()
        return get_settings()

    yield _install
    get_settings.cache_clear()
    reset_provider()
    reset_caches()


def _client_factory(handler):
    def factory(**kwargs):
        timeout = kwargs.get("timeout")
        return httpx.Client(transport=httpx.MockTransport(handler), timeout=timeout)

    return factory


def _force_payload():
    return {
        "data": {
            "records": [
                {
                    "id": "PF-1",
                    "barcode": "BCTEST001",
                    "woNo": "WO-REAL-100",
                    "testType": 2,
                    "force": 88,
                    "checkTime": "2026-12-01T00:00:00Z",
                }
            ],
            "total": 1,
        }
    }


def test_second_identical_request_hits_cache(monkeypatch, install_real_settings):
    settings = install_real_settings()
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(f"{request.method} {url}")
        if "auth/login" in url:
            return httpx.Response(200, json={"data": {"token": "fake-token"}})
        if "pull-push-force/page" in url:
            return httpx.Response(200, json=_force_payload())
        if "standard-config" in url:
            return httpx.Response(200, json={"data": {"records": [], "total": 0}})
        if "KanBanHandler" in url:
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404, json={"message": "unexpected"})

    monkeypatch.setattr("app.core.providers.mom_api.build_http_client", _client_factory(handler))
    provider = MOMApiProvider(settings)
    first = provider.list_pull_force(process_type=1, current=1, size=5)
    assert first.connected is True
    assert first.extras.get("cached") is False
    first_calls = len(calls)
    assert first_calls >= 2  # login + force list (+ maybe standards/powder)

    second = provider.list_pull_force(process_type=1, current=1, size=5)
    assert second.connected is True
    assert second.extras.get("cached") is True
    assert second.extras.get("cached_at")
    assert int(second.extras.get("cache_ttl_sec") or 0) == 120
    assert len(calls) == first_calls  # no extra HTTP
    assert second.records[0]["wo_no"] == first.records[0]["wo_no"]


def test_ttl_expiry_refetches_http(monkeypatch, install_real_settings):
    settings = install_real_settings(ttl=120)
    now = [5000.0]
    reset_caches(clock=lambda: now[0])
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(f"{request.method} {url}")
        if "auth/login" in url:
            return httpx.Response(200, json={"data": {"token": "fake-token"}})
        if "pull-push-force/page" in url:
            return httpx.Response(200, json=_force_payload())
        if "standard-config" in url:
            return httpx.Response(200, json={"data": {"records": [], "total": 0}})
        if "KanBanHandler" in url:
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404, json={"message": "unexpected"})

    monkeypatch.setattr("app.core.providers.mom_api.build_http_client", _client_factory(handler))
    provider = MOMApiProvider(settings)
    first = provider.list_pull_force(process_type=1, current=1, size=5)
    assert first.extras.get("cached") is False
    mid = len(calls)
    now[0] += 119
    still = provider.list_pull_force(process_type=1, current=1, size=5)
    assert still.extras.get("cached") is True
    assert len(calls) == mid
    now[0] += 2
    refreshed = provider.list_pull_force(process_type=1, current=1, size=5)
    assert refreshed.connected is True
    assert refreshed.extras.get("cached") is False
    assert len(calls) > mid


def test_errors_are_not_stored_as_data(monkeypatch, install_real_settings):
    settings = install_real_settings()
    calls: list[str] = []
    force_calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(f"{request.method} {url}")
        if "auth/login" in url:
            return httpx.Response(200, json={"data": {"token": "fake-token"}})
        if "pull-push-force/page" in url:
            force_calls["n"] += 1
            if force_calls["n"] == 1:
                return httpx.Response(500, json={"message": "upstream error"})
            return httpx.Response(200, json=_force_payload())
        if "standard-config" in url:
            return httpx.Response(200, json={"data": {"records": [], "total": 0}})
        if "KanBanHandler" in url:
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404, json={"message": "unexpected"})

    monkeypatch.setattr("app.core.providers.mom_api.build_http_client", _client_factory(handler))
    provider = MOMApiProvider(settings)
    failed = provider.list_pull_force(process_type=1, current=1, size=5)
    assert failed.connected is False
    assert failed.records == []
    assert failed.source == "real"
    assert get_http_cache().size() == 0

    ok = provider.list_pull_force(process_type=1, current=1, size=5)
    assert ok.connected is True
    assert ok.records
    assert force_calls["n"] == 2  # error was not reused from cache

    cached = provider.list_pull_force(process_type=1, current=1, size=5)
    assert cached.extras.get("cached") is True
    assert force_calls["n"] == 2
