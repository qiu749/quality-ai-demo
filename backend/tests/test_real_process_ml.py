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
        "app.db.predictions.get_settings",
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

    # 验证单机定点查询 equip_id
    eq_res = client.get("/api/ml/forecast?equip_id=EQ-01&top_k=10")
    assert eq_res.status_code == 200
    eq_rows = eq_res.json()["data"]["records"]
    assert len(eq_rows) == 3
    assert all(r["equip_id"] == "EQ-01" for r in eq_rows)

    # 验证现场核查回流 -> 写入团队长期记忆 + 48h 降噪消警
    from app.db import copilot as conv_store

    fb_res = client.post(
        "/api/ml/feedback",
        json={
            "equip_id": "EQ-01",
            "check_item": "WP100g",
            "verdict": "false_positive",
            "note": "刚换新瓷嘴前 3 卡磨合，现场复测正常",
            "part_model": "LED-M1",
            "risk_score": 70.0,
            "sync_memory": True,
        },
    )
    assert fb_res.status_code == 200
    fb_data = fb_res.json()["data"]
    assert fb_data["feedback"]["verdict"] == "false_positive"
    assert fb_data["memory_id"]
    mems = conv_store.list_memories(scenario="led", category="verified_note")
    assert any("EQ-01" in m["content"] and "瓷嘴" in m["content"] for m in mems)

    # 48h 内消警后，再次拉取 WP100g 预测：EQ-01 应带 latest_feedback 且 is_recent_dismissed=True
    fc_after = process_ml.run_live_ml_forecast(records=recs, check_item="WP100g", top_k=10)
    assert fc_after["dismissed_recent_count"] >= 1
    eq1_after = [r for r in fc_after["records"] if r["equip_id"] == "EQ-01"][0]
    assert eq1_after["is_recent_dismissed"] is True
    assert eq1_after["latest_feedback"]["verdict"] == "false_positive"

    # 验证模式 1：定时巡检 ML 雷达前置触发（未超阈值跳过 LLM；检出高风险时向 Agent 注入清单）
    from app.core import scheduler

    captured_reqs: list[dict[str, Any]] = []

    def _fake_start_job(req: dict[str, Any], on_complete=None):
        captured_reqs.append(req)
        return {"job_id": "fake-job-1", "status": "running"}

    monkeypatch.setattr("app.core.agent.jobs.start_job", _fake_start_job)

    # 1) 高阈值（95）：无人触发 -> 跳过 AI 深度分析
    t_calm = conv_store.create_scheduled_task(
        {
            "name": "ML 雷达平稳跳过测试",
            "scenario": "led",
            "instruction": "排查高风险漂移机台",
            "ml_radar_trigger": True,
            "ml_min_risk_score": 95.0,
        }
    )
    res_calm = scheduler.execute_task(t_calm["id"], reason="manual")
    assert res_calm["job"] is None
    assert res_calm["run"]["status"] == "succeeded"
    assert res_calm["ml_radar"]["triggered_count"] == 0
    assert len(captured_reqs) == 0

    # 2) 合理阈值（25）：检出活跃漂移机台 -> 唤醒 Agent 并注入 ML 雷达前置检出清单
    t_hit = conv_store.create_scheduled_task(
        {
            "name": "ML 雷达命中触发测试",
            "scenario": "led",
            "instruction": "排查高风险漂移机台",
            "ml_radar_trigger": True,
            "ml_min_risk_score": 25.0,
        }
    )
    res_hit = scheduler.execute_task(t_hit["id"], reason="manual")
    assert res_hit["job"] is not None
    assert res_hit["ml_radar"]["triggered_count"] >= 1
    assert len(captured_reqs) == 1
    assert "ML 雷达前置检出清单" in captured_reqs[0]["task"]
    # 清理 _RUNNING_TASKS 避免残留
    with scheduler._RUN_GUARD:
        scheduler._RUNNING_TASKS.discard(t_hit["id"])

    # 验证 B1：ROI 成效看板统计（含现场核查有效率、ML 雷达巡检平稳跳过次数、训练历史记录）
    fb_conf = client.post(
        "/api/ml/feedback",
        json={
            "equip_id": "EQ-02",
            "check_item": "BS250G",
            "verdict": "confirmed",
            "note": "复测确认偏低",
            "part_model": "LED-M2",
            "sync_memory": False,
        },
    )
    assert fb_conf.status_code == 200
    roi_res = client.get("/api/ml/roi?days=30")
    assert roi_res.status_code == 200
    roi_payload = roi_res.json()["data"]
    roi = roi_payload["roi"]
    assert roi["total_feedback"] == 2
    assert roi["confirmed_count"] == 1
    assert roi["false_positive_count"] == 1
    assert roi["verified_precision_pct"] == 50.0
    assert roi["radar_scans_total"] >= 1
    assert roi["radar_calm_skips"] >= 1
    assert len(roi_payload["training_runs"]) >= 1
    assert roi_payload["training_runs"][0]["metrics"]["WP100g"]["low_margin_accuracy_pct"] >= 0.0

    # 验证 B2：MLOps 定时自动滚动重训配置读写
    put_res = client.put(
        "/api/ml/retrain-schedule",
        json={
            "enabled": True,
            "frequency": "weekly",
            "weekday": "sun",
            "run_time": "03:30",
            "pages_per_process": 40,
        },
    )
    assert put_res.status_code == 200
    cfg = put_res.json()["data"]["config"]
    assert cfg["enabled"] is True
    assert cfg["pages_per_process"] == 40
    assert cfg["next_run_time_shanghai"]

    get_res = client.get("/api/ml/retrain-schedule")
    assert get_res.status_code == 200
    assert get_res.json()["data"]["config"]["enabled"] is True
    assert len(get_res.json()["data"]["training_runs"]) >= 1


def test_dynamic_report_markdown_parser_preserves_sections_and_tables():
    from app.core.agent.tool_agent import _formal_fallback_title, _parse_report_markdown

    sample = """报告标题：G02022474（BS250G）漂移预警专项排查报告

## 异常现状与风险判定
机台 `G02022474` 最近实测最低值 **39.02 g**，保守下界 39.83 g 仅余 4.8% 安全裕量。

## 同型号机台横向对比
| 机台 | 均值 | 离散度 |
| --- | --- | --- |
| G02022474 | 41.2 | 3.8 |
| G0202A456 | 48.5 | 1.9 |

## 建议措施
- 核对 G02022474 近期瓷嘴寿命与金线批号
- 复测同工单下一卡最低值并登记核查结论
"""
    parsed = _parse_report_markdown(sample)
    assert parsed["title"] == "G02022474（BS250G）漂移预警专项排查报告"
    assert len(parsed["sections"]) == 2
    assert parsed["sections"][0]["heading"] == "异常现状与风险判定"
    assert "| G02022474 | 41.2 | 3.8 |" in parsed["body_markdown"]
    assert len(parsed["recommendations"]) == 2
    assert "瓷嘴" in parsed["recommendations"][0]
    assert "建议措施" not in parsed["body_markdown"]
    assert _formal_fallback_title("led", "请排查机台 G02022474 的 BS250G 异常") == "G02022474（BS250G）专项排查报告"
    assert _formal_fallback_title("led", "为机台 G02022474（BS250G）生成标准 8D 异常报告初稿") == "G02022474（BS250G） 8D 异常报告初稿"
