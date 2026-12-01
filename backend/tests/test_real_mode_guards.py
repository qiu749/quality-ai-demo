import os

from fastapi.testclient import TestClient

from app.config import get_settings


def test_real_mode_does_not_silently_fallback_to_mock(prepared_env, monkeypatch):
    os.environ["DATA_SOURCE"] = "real"
    os.environ["MOM_LOGIN_ACCOUNT"] = ""
    os.environ["MOM_LOGIN_PASSWORD"] = ""
    get_settings.cache_clear()
    try:
        from app.core.providers.base import get_provider, reset_provider
        from app.core.providers.http_cache import reset_caches
        from app.core.providers.mom_api import MOMApiProvider

        reset_provider()
        reset_caches()

        provider = get_provider()
        assert isinstance(provider, MOMApiProvider)
        assert provider.source == "real"
        page = provider.list_pull_force(current=1, size=5)
        assert page.connected is False
        assert page.records == []
        assert page.source == "real"
        assert "mock" not in page.source_label.lower()

        tracking = provider.get_process_tracking("BC100000")
        assert tracking.connected is False
        assert tracking.source == "real"

        from app.main import app

        client = TestClient(app)
        pull = client.get("/api/samples", params={"scenario": "pull_force"})
        assert pull.status_code == 503
        assert pull.json()["data_source"] == "real"
        assert pull.json()["data"]["records"] == []
        ev = client.get("/api/evidence", params={"barcode": "BC100000"})
        assert ev.status_code in (503, 200)
        if ev.status_code == 200:
            assert ev.json()["data_source"] == "real"
            assert ev.json()["data"]["tracking"]["connected"] is False
        else:
            assert ev.json()["data_source"] == "real"
    finally:
        os.environ["DATA_SOURCE"] = "mock"
        get_settings.cache_clear()
        from app.core.providers.base import reset_provider
        from app.core.providers.http_cache import reset_caches

        reset_provider()
        reset_caches()


def test_predict_store_is_independent(prepared_env):
    from app.db.predictions import db_path
    from app.config import get_settings

    settings = get_settings()
    assert db_path() != settings.mock_mom_db
    assert "mock_mom" not in str(db_path())
