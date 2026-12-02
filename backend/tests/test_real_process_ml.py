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
    normalize_primary_equip,
    parse_force_values,
    parse_package_geometry,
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

    # 封装几何尺寸解析与主工位归一化
    series, pkg, length, width, area = parse_package_geometry("FM-DP7020WS-460W-S55-12(Y)")
    assert series == "FM"
    assert pkg == "7020"
    assert length == pytest.approx(7.0)
    assert width == pytest.approx(2.0)
    assert area == pytest.approx(14.0)

    s2, pkg2, l2, w2, a2 = parse_package_geometry("FM-4012WS-320W-11")
    assert pkg2 == "4012"
    assert l2 == pytest.approx(4.0)
    assert w2 == pytest.approx(1.2)
    assert a2 == pytest.approx(4.8)

    s3, pkg3, l3, w3, a3 = parse_package_geometry("UNKNOWN")
    assert pkg3 == "OTHER"
    assert np.isnan(a3)

    assert normalize_primary_equip("", "G20#,G13#,") == "G20#"
    assert normalize_primary_equip("WB-08", "G20#,") == "WB-08"


def test_shrunk_group_baseline_falls_back_to_package_code():
    import pandas as pd

    train_df = pd.DataFrame(
        {
            "part_model_clean": ["FM-4012WS-A"] * 10 + ["FM-7020WS-B"] * 10,
            "spec_group": ["FM-4012WS-A|BS5KG|NONE"] * 10 + ["FM-7020WS-B|BS5KG|NONE"] * 10,
            "pkg_code": ["4012"] * 10 + ["7020"] * 10,
        }
    )
    y = np.array([300.0] * 10 + [1200.0] * 10)
    base = process_ml.ShrunkGroupBaseline(prior_strength=2.0).fit(train_df, y)

    unseen_df = pd.DataFrame(
        {
            "part_model_clean": ["FM-4012WS-NEW", "FM-7020WS-NEW"],
            "spec_group": ["FM-4012WS-NEW|BS5KG|NONE", "FM-7020WS-NEW|BS5KG|NONE"],
            "pkg_code": ["4012", "7020"],
        }
    )
    preds = base.predict(unseen_df)
    # 未见过的 7020 料号必须借用 7020 封装层基线，显著高于未见过的 4012 料号
    assert preds[1] > preds[0] + 400.0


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
        assert m["fmin_mape_pct"] >= 0.0
        assert 0.0 <= m["low_margin_accuracy_pct"] <= 100.0
        assert 0.0 <= m["top20_hit_rate_pct"] <= 100.0
        assert len(summary["models"][item]["feature_importances"]) > 0
    bs5_art = process_ml._load_artifact("BS5KG")
    assert bs5_art is not None and bs5_art["use_log_target"] is True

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
