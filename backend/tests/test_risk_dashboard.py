"""合成回归测试：GET /api/risk-events/dashboard 全量统计、上海自然日 30 日趋势、按日钻取与权限隔离。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import auth_store, copilot as copilot_store
from app.db.engine import translate_sql_for_postgres
from app.db.predictions import connect
from app.main import app
from app.timeutil import SHANGHAI, to_utc_z


def _patch_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, auth_mode: str = "off") -> Path:
    pred_db = tmp_path / f"risk_dashboard_{auth_mode}.sqlite"
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir(parents=True, exist_ok=True)

    def _fake_settings() -> Settings:
        return Settings(
            _env_file=None,
            data_source="mock",
            data_dir=tmp_path,
            artifacts_dir=tmp_path / "artifacts",
            models_dir=tmp_path / "models",
            knowledge_dir=kb_dir,
            prediction_db=pred_db,
            database_url="",
            auth_mode=auth_mode,
            bootstrap_admin_username="admin",
            bootstrap_admin_password="InitPassword@2026",
            llm_api_key="test-key",
            llm_base_url="http://127.0.0.1:9999/v1",
            llm_model="test-model",
            redis_url="",
            job_broker="memory",
            run_scheduler=False,
        )

    for target in (
        "app.config.get_settings",
        "app.db.predictions.get_settings",
        "app.db.engine.get_settings",
        "app.db.auth_store.get_settings",
        "app.db.knowledge.get_settings",
        "app.core.auth.get_settings",
        "app.api.envelope.get_settings",
        "app.api.routes_auth.get_settings",
        "app.api.routes_meta.get_settings",
        "app.api.routes_skills.get_settings",
        "app.core.redis_bus.get_settings",
    ):
        monkeypatch.setattr(target, _fake_settings)
    copilot_store._COPILOT_INIT_PATHS.clear()
    auth_store._INIT_PATHS.clear()
    return pred_db


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _patch_settings(monkeypatch, tmp_path, auth_mode="off")
    yield tmp_path
    copilot_store._COPILOT_INIT_PATHS.clear()
    auth_store._INIT_PATHS.clear()


@pytest.fixture()
def auth_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _patch_settings(monkeypatch, tmp_path, auth_mode="local")
    auth_store.ensure_bootstrap_admin()
    yield tmp_path
    copilot_store._COPILOT_INIT_PATHS.clear()
    auth_store._INIT_PATHS.clear()


def _insert_risk(
    *,
    scenario: str,
    title: str,
    obj: str = "WB-01",
    severity: str = "medium",
    status: str = "pending",
    first_seen_at: str,
    last_seen_at: str | None = None,
    check_item: str = "金线拉力",
    evidence: str = "合成测试证据",
    occurrence_count: int = 1,
) -> str:
    rid = uuid.uuid4().hex
    fp = f"fp-{rid}"
    last_ts = last_seen_at or first_seen_at
    conn = connect()
    try:
        copilot_store._ensure(conn)
        conn.execute(
            """INSERT INTO risk_events(
                    id, fingerprint, scenario, title, object, kind, severity, status,
                    evidence, evidence_source, check_item, first_seen_at, last_seen_at,
                    updated_at, occurrence_count, last_relation
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                rid,
                fp,
                scenario,
                title,
                obj,
                "潜在风险",
                severity,
                status,
                evidence,
                "模拟 MOM",
                check_item,
                first_seen_at,
                last_ts,
                last_ts,
                occurrence_count,
                "new",
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return rid


def _login_client(username: str, password: str) -> TestClient:
    client = TestClient(app)
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return client


def test_risk_dashboard_full_counts_beyond_100_and_scenario_isolation(isolated_db: Path):
    now_sh = datetime.now(SHANGHAI).replace(hour=10, minute=0, second=0, microsecond=0)
    today_ts = to_utc_z(now_sh)
    prev_ts = to_utc_z(now_sh - timedelta(days=3))

    # 115 LED events (>100 to verify full-table aggregation without 100-row cap)
    # 60 pending (12 high, 48 medium), 30 tracking (6 high, 24 low), 25 closed (5 high, 20 medium)
    for i in range(60):
        _insert_risk(
            scenario="led",
            title=f"LED待确认-{i}",
            obj=f"WB-{i:02d}",
            severity="high" if i < 12 else "medium",
            status="pending",
            first_seen_at=today_ts if i < 4 else prev_ts,
            last_seen_at=to_utc_z(now_sh - timedelta(minutes=i)),
        )
    for i in range(30):
        _insert_risk(
            scenario="led",
            title=f"LED跟踪中-{i}",
            obj=f"PB-{i:02d}",
            severity="high" if i < 6 else "low",
            status="tracking",
            first_seen_at=prev_ts,
            last_seen_at=to_utc_z(now_sh - timedelta(hours=1, minutes=i)),
        )
    for i in range(25):
        _insert_risk(
            scenario="led",
            title=f"LED已关闭-{i}",
            obj=f"PC-{i:02d}",
            severity="high" if i < 5 else "medium",
            status="closed",
            first_seen_at=today_ts if i < 2 else prev_ts,
            last_seen_at=to_utc_z(now_sh + timedelta(minutes=5)),
        )

    # 12 SMT events to verify strict scenario isolation
    for i in range(12):
        _insert_risk(
            scenario="smt",
            title=f"SMT风险-{i}",
            obj=f"LINE-{i % 3 + 1}",
            severity="high" if i < 3 else "medium",
            status="pending" if i < 7 else "closed",
            first_seen_at=today_ts if i < 1 else prev_ts,
        )

    client = TestClient(app)
    res = client.get("/api/risk-events/dashboard", params={"scenario": "led", "priority_limit": 6})
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    data = body["data"]
    assert data["scenario"] == "led"
    assert data["timezone"] == "Asia/Shanghai"
    assert data["summary"]["total_count"] == 115
    assert data["summary"]["pending_count"] == 60
    assert data["summary"]["tracking_count"] == 30
    assert data["summary"]["closed_count"] == 25
    assert data["summary"]["open_count"] == 90
    assert data["summary"]["open_high_count"] == 18
    assert data["summary"]["today_new_count"] == 6  # 4 pending + 2 closed first seen today
    assert data["priority_total"] == 90
    assert data["priority_limit"] == 6
    assert data["priority_has_more"] is True
    assert len(data["priority_events"]) == 6
    assert all(ev["scenario"] == "led" and ev["status"] != "closed" for ev in data["priority_events"])
    assert all(ev["severity"] == "high" for ev in data["priority_events"])

    smt_res = client.get("/api/risk-events/dashboard", params={"scenario": "smt"})
    assert smt_res.status_code == 200
    smt_data = smt_res.json()["data"]
    assert smt_data["scenario"] == "smt"
    assert smt_data["summary"]["total_count"] == 12
    assert smt_data["summary"]["pending_count"] == 7
    assert smt_data["summary"]["closed_count"] == 5
    assert smt_data["summary"]["open_high_count"] == 3
    assert smt_data["summary"]["today_new_count"] == 1


def test_risk_dashboard_priority_ordering(isolated_db: Path):
    base = datetime(2026, 6, 15, 8, 0, 0, tzinfo=timezone.utc)
    id_low_new = _insert_risk(
        scenario="led",
        title="低风险最新",
        severity="low",
        status="pending",
        first_seen_at=to_utc_z(base),
        last_seen_at=to_utc_z(base + timedelta(hours=5)),
    )
    id_med_old = _insert_risk(
        scenario="led",
        title="中风险较早",
        severity="medium",
        status="tracking",
        first_seen_at=to_utc_z(base),
        last_seen_at=to_utc_z(base + timedelta(hours=1)),
    )
    id_med_new = _insert_risk(
        scenario="led",
        title="中风险较新",
        severity="medium",
        status="pending",
        first_seen_at=to_utc_z(base),
        last_seen_at=to_utc_z(base + timedelta(hours=4)),
    )
    id_high_old = _insert_risk(
        scenario="led",
        title="高风险较早",
        severity="high",
        status="tracking",
        first_seen_at=to_utc_z(base),
        last_seen_at=to_utc_z(base + timedelta(hours=2)),
    )
    id_high_new = _insert_risk(
        scenario="led",
        title="高风险最新",
        severity="high",
        status="pending",
        first_seen_at=to_utc_z(base),
        last_seen_at=to_utc_z(base + timedelta(hours=3)),
    )
    id_closed_high = _insert_risk(
        scenario="led",
        title="高风险已关闭",
        severity="high",
        status="closed",
        first_seen_at=to_utc_z(base),
        last_seen_at=to_utc_z(base + timedelta(hours=10)),
    )

    data = copilot_store.risk_dashboard("led", priority_limit=10, now=base + timedelta(hours=12))
    ordered_ids = [ev["id"] for ev in data["priority_events"]]
    assert ordered_ids == [id_high_new, id_high_old, id_med_new, id_med_old, id_low_new]
    assert id_closed_high not in ordered_ids
    assert data["priority_total"] == 5
    assert data["priority_has_more"] is False


def test_risk_dashboard_shanghai_30d_trend_boundaries_and_day_drilldown(isolated_db: Path):
    # Fixed reference: 2026-06-15 10:00:00 Asia/Shanghai == 2026-06-15 02:00:00 UTC
    fixed_now = datetime(2026, 6, 15, 2, 0, 0, tzinfo=timezone.utc)

    # 2026-06-14T15:59:59Z -> Shanghai 2026-06-14 23:59:59 (yesterday)
    id_yest_edge = _insert_risk(
        scenario="led",
        title="上海昨日边界事件",
        severity="medium",
        status="pending",
        first_seen_at="2026-06-14T15:59:59Z",
    )
    # 2026-06-14T16:00:00Z -> Shanghai 2026-06-15 00:00:00 (today)
    id_today_edge = _insert_risk(
        scenario="led",
        title="上海今日零点事件",
        severity="high",
        status="pending",
        first_seen_at="2026-06-14T16:00:00Z",
    )
    # Closed event first seen today (must be included in today_new_count and day drilldown!)
    id_today_closed = _insert_risk(
        scenario="led",
        title="上海今日已关闭事件",
        severity="low",
        status="closed",
        first_seen_at="2026-06-15T01:30:00Z",
    )
    # Exactly 29 days before 2026-06-15 -> 2026-05-17 (earliest day in 30d window)
    _insert_risk(
        scenario="led",
        title="第30天边界内事件",
        severity="low",
        status="pending",
        first_seen_at="2026-05-17T00:00:00+08:00",
    )
    # 30 days before 2026-06-15 -> 2026-05-16 (outside 30d trend window, still in total_count)
    _insert_risk(
        scenario="led",
        title="超过30天历史事件",
        severity="medium",
        status="closed",
        first_seen_at="2026-05-16T15:00:00Z",
    )

    data = copilot_store.risk_dashboard("led", day="2026-06-15", day_limit=1, now=fixed_now)
    trend = data["daily_trend"]
    assert len(trend) == 30
    assert trend[0]["date"] == "2026-05-17"
    assert trend[0]["count"] == 1
    assert trend[-2]["date"] == "2026-06-14"
    assert trend[-2]["count"] == 1
    assert trend[-1]["date"] == "2026-06-15"
    assert trend[-1]["count"] == 2
    # Zero-filled middle days
    assert sum(p["count"] for p in trend) == 4
    assert data["summary"]["today_new_count"] == 2
    assert data["summary"]["trend_7d_total"] == 3
    assert data["summary"]["trend_30d_total"] == 4
    assert data["summary"]["total_count"] == 5

    # Day drilldown with day_limit=1 reports full day_total=2 and day_has_more=True
    assert data["selected_day"] == "2026-06-15"
    assert data["day_total"] == 2
    assert data["day_has_more"] is True
    assert len(data["day_events"]) == 1
    assert data["day_events"][0]["id"] == id_today_edge

    # With larger day_limit, both open and closed events for 2026-06-15 are returned; yesterday edge excluded
    full_day = copilot_store.risk_dashboard("led", day="2026-06-15", day_limit=10, now=fixed_now)
    day_ids = [ev["id"] for ev in full_day["day_events"]]
    assert day_ids == [id_today_edge, id_today_closed]
    assert id_yest_edge not in day_ids
    assert full_day["day_has_more"] is False


def test_risk_dashboard_validation_and_route_precedence(isolated_db: Path):
    client = TestClient(app)

    # Route must match /risk-events/dashboard before /risk-events/{risk_id}
    ok_res = client.get("/api/risk-events/dashboard")
    assert ok_res.status_code == 200
    assert ok_res.json()["ok"] is True
    assert ok_res.json()["data"]["scenario"] == "led"
    assert len(ok_res.json()["data"]["daily_trend"]) == 30

    # Invalid scenarios rejected
    assert client.get("/api/risk-events/dashboard", params={"scenario": "invalid"}).status_code == 400
    assert client.get("/api/risk-events/dashboard", params={"scenario": "general"}).status_code == 400
    assert client.get("/api/risk-events/dashboard", params={"scenario": "pull_force"}).status_code == 400

    # Invalid day format, invalid calendar date, or extreme boundary dates rejected with 400
    assert client.get("/api/risk-events/dashboard", params={"scenario": "led", "day": "2026/06/15"}).status_code == 400
    assert client.get("/api/risk-events/dashboard", params={"scenario": "led", "day": "20260615"}).status_code == 400
    assert client.get("/api/risk-events/dashboard", params={"scenario": "led", "day": "2026-02-30"}).status_code == 400
    assert client.get("/api/risk-events/dashboard", params={"scenario": "led", "day": "0001-01-01"}).status_code == 400
    assert client.get("/api/risk-events/dashboard", params={"scenario": "led", "day": "9999-12-30"}).status_code == 400
    assert client.get("/api/risk-events/dashboard", params={"scenario": "led", "day": "9999-12-31"}).status_code == 400

    # Direct store calls with extreme calendar boundaries must not raise OverflowError
    edge_min = copilot_store.risk_dashboard("led", day="0001-01-01")
    assert edge_min["selected_day"] == "0001-01-01"
    assert edge_min["day_total"] == 0
    edge_max = copilot_store.risk_dashboard("led", day="9999-12-31")
    assert edge_max["selected_day"] == "9999-12-31"
    assert edge_max["day_total"] == 0


def test_risk_dashboard_auth_rbac_and_scenario_access(auth_db: Path):
    anon = TestClient(app)
    assert anon.get("/api/risk-events/dashboard", params={"scenario": "led"}).status_code == 401

    admin = _login_client("admin", "InitPassword@2026")
    for uname, role, scenarios in (
        ("led_viewer", "viewer", ["led"]),
        ("smt_eng", "engineer", ["smt"]),
    ):
        r = admin.post(
            "/api/admin/users",
            json={
                "username": uname,
                "display_name": uname,
                "password": "UserPass@2026",
                "role": role,
                "allowed_scenarios": scenarios,
                "must_change_password": False,
            },
        )
        assert r.status_code == 200, r.text

    led_viewer = _login_client("led_viewer", "UserPass@2026")
    smt_eng = _login_client("smt_eng", "UserPass@2026")

    assert led_viewer.get("/api/risk-events/dashboard", params={"scenario": "led"}).status_code == 200
    assert led_viewer.get("/api/risk-events/dashboard", params={"scenario": "smt"}).status_code == 403

    assert smt_eng.get("/api/risk-events/dashboard", params={"scenario": "smt"}).status_code == 200
    assert smt_eng.get("/api/risk-events/dashboard", params={"scenario": "led"}).status_code == 403


def test_risk_dashboard_postgres_sql_translation():
    agg_sql = """SELECT
        COUNT(*) AS total_count,
        SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending_count,
        SUM(CASE WHEN COALESCE(status, '') != 'closed' AND LOWER(COALESCE(severity, '')) = 'high' THEN 1 ELSE 0 END) AS open_high_count
    FROM risk_events
    WHERE scenario = ?"""
    translated = translate_sql_for_postgres(agg_sql)
    assert "WHERE scenario = %s" in translated
    assert "'pending'" in translated
    assert "'closed'" in translated
    assert "'high'" in translated
    assert "?" not in translated
