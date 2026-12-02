"""真实 MOM 机器学习模型（三项独立残差/Conformal 分位数 + 无监督 EWMA/CUSUM 漂移预警）单元测试。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.ml import process_ml, real_dataset
from app.core.ml.real_dataset import (
    build_feature_frame,
    parse_force_values,
    parse_spec_lower_limit,
    parse_wire_diameter_um,
    sanitize_record,
)
from app.main import app


def _make_realistic_records(n_per_item: int = 120) -> list[dict[str, Any]]:
    rng = np.random.default_rng(42)
    base_ts = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
    records: list[dict[str, Any]] = []
    specs = {
        "WP100g": (10.5, 6.0, "HA6(Ф25μm)-1000m"),
        "BS250G": (55.0, 38.0, "YF-G1-23(1500m)"),
        "BS5KG": (780.0, 200.0, None),
    }
    idx = 0
    for item, (mu, low, wire) in specs.items():
        for i in range(n_per_item):
            ts = base_ts + timedelta(hours=i * 1.5)
            equip = f"EQ-{(i % 4) + 1:02d}"
            model = f"LED-M{(i % 3) + 1}"
            # 人为给 EQ-01 注入持续向下漂移，验证 CUSUM 与风险评分能精准把它排到前列
            drift = -0.15 * (i / n_per_item) * mu if equip == "EQ-01" else 0.0
            model_shift = (i % 3) * 0.08 * mu
            center = mu + model_shift + drift
            pts = rng.normal(center, mu * 0.05, size=6)
            records.append(
                {
                    "id": f"rec-{idx}",
                    "barcode": "SENSITIVE-BARCODE-999",
                    "check_time": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "check_item": item,
                    "check_method": item,
                    "force": float(np.mean(pts)),
                    "force_values": [round(float(x), 2) for x in pts],
                    "min_ok_value": low,
                    "test_standard": str(low),
                    "result": "Pass,Pass,Pass,Pass,Pass,Pass",
                    "part_model": model,
                    "machine_name": "" if item == "BS5KG" else equip,
                    "produce_desc": equip,
                    "wire_spec": wire,
                    "oven_desc": "18#" if item == "BS5KG" else None,
                    "batch_no": f"B-{i // 10}",
                    "wo_no": f"WO-{i // 15}",
                }
            )
            idx += 1
    return records


def test_physical_feature_parsers_and_sanitization():
    assert parse_wire_diameter_um("HA6(Ф25μm)-1000m（20401020029）") == 25.0
    assert parse_wire_diameter_um("JC204C(Φ18μm*1000m)") == 18.0
    assert parse_wire_diameter_um("YF-G1-23(1500m)") == 23.0
    assert np.isnan(parse_wire_diameter_um(None))

    assert parse_spec_lower_limit("27.00/32.00", 30.0) == 27.0
    assert parse_spec_lower_limit(None, 6.0) == 6.0
    assert parse_force_values("[9.8, 10.2, 11.1]") == [9.8, 10.2, 11.1]

    clean = sanitize_record({"id": "1", "barcode": "SECRET-123", "force": 10.5})
    assert "barcode" not in clean
    assert clean["force"] == 10.5


def test_causal_features_have_no_future_leakage():
    recs = _make_realistic_records(30)
    df = build_feature_frame(recs)
    wp_eq1 = df[(df["check_item_clean"] == "WP100g") & (df["equip_id"] == "EQ-01")].sort_values("ts").reset_index(drop=True)
    assert len(wp_eq1) >= 5
    # 首条记录没有历史，prev_force 必须为 NaN
    assert np.isnan(wp_eq1.loc[0, "eq_prev_force"])
    # 第 k 条的 prev_force 必须严格等于第 k-1 条的 force_val
    assert wp_eq1.loc[1, "eq_prev_force"] == pytest.approx(wp_eq1.loc[0, "force_val"])
    assert wp_eq1.loc[3, "eq_prev_force"] == pytest.approx(wp_eq1.loc[2, "force_val"])


def test_train_forecast_and_ml_api_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def _fake_settings() -> Settings:
        return Settings(
            data_source="mock",
            data_dir=tmp_path,
            models_dir=tmp_path / "models",
            prediction_db=tmp_path / "pred.sqlite",
            auth_mode="off",
        )

    for target in (
        "app.config.get_settings",
        "app.core.ml.real_dataset.get_settings",
        "app.core.ml.process_ml.get_settings",
        "app.core.auth.get_settings",
    ):
        monkeypatch.setattr(target, _fake_settings)

    recs = _make_realistic_records(120)
    summary = process_ml.train_real_process_models(records=recs)
    assert set(summary["models"].keys()) == {"WP100g", "BS250G", "BS5KG"}
    for item in ("WP100g", "BS250G", "BS5KG"):
        m = summary["models"][item]["metrics"]
        assert m["fmin_r2"] > 0.0
        assert 0.5 <= m["p15_coverage"] <= 1.0
        assert len(summary["models"][item]["feature_importances"]) > 0

    fc = process_ml.run_live_ml_forecast(records=recs, check_item="WP100g", top_k=10)
    assert fc["trained"] is True
    assert fc["total_machines"] == 4
    # 注入持续向下漂移的 EQ-01 必须排在第一且 CUSUM 显著偏高
    top = fc["records"][0]
    assert top["equip_id"] == "EQ-01"
    assert top["cusum_lower"] > 1.5
    assert top["risk_score"] > fc["records"][-1]["risk_score"]

    # 验证 HTTP API /api/ml/status 与 /api/ml/forecast
    real_dataset.snapshot_path().write_text(
        __import__("json").dumps({"records": recs, "fetched_at": "2026-12-02T00:00:00Z"}),
        encoding="utf-8",
    )
    client = TestClient(app)
    st = client.get("/api/ml/status")
    assert st.status_code == 200
    assert st.json()["data"]["trained"] is True

    fr = client.get("/api/ml/forecast?check_item=BS250G&top_k=5")
    assert fr.status_code == 200
    assert fr.json()["ok"] is True
    assert fr.json()["data"]["records"][0]["check_item"] == "BS250G"
