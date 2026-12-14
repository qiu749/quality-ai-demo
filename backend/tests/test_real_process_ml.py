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


def _make_realistic_records(n_per_item: int = 120, *, anchor_end: datetime | None = None) -> list[dict[str, Any]]:
    rng = np.random.default_rng(42)
    end_ts = (anchor_end or datetime.now(timezone.utc)) - timedelta(hours=1)
    base_ts = end_ts - timedelta(hours=(n_per_item - 1) * 1.5)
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
        __import__("json").dumps(
            {
                "records": recs,
                "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "complete": True,
                "partial": False,
            }
        ),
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


def test_missing_machine_fallback_and_unknown_equip_isolation():
    import pandas as pd

    for bad_m in (None, float("nan"), np.nan, pd.NA, "", "   ", "nan", "None", "<NA>"):
        assert normalize_primary_equip(bad_m, " , nan, G20#，G13#, ") == "G20#"
        assert normalize_primary_equip(bad_m, None) == "UNKNOWN"
        assert normalize_primary_equip(bad_m, pd.NA) == "UNKNOWN"

    now = datetime.now(timezone.utc)
    recs = []
    # 6 条无法辨识机台的记录 + 6 条通过 produce_desc 回退到 G20# 的记录
    for i in range(6):
        ts = (now - timedelta(hours=12 - i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        recs.append(
            {
                "id": f"unk-{i}",
                "check_time": ts,
                "check_item": "BS5KG",
                "force": 500.0 + i * 20.0,
                "force_values": [480.0 + i * 20.0, 520.0 + i * 20.0],
                "min_ok_value": 200.0,
                "test_standard": "200",
                "result": "Pass,Pass",
                "part_model": "FM-4012WS-A",
                "machine_name": pd.NA if i % 2 == 0 else float("nan"),
                "produce_desc": None if i % 2 == 0 else "nan, ,",
            }
        )
        recs.append(
            {
                "id": f"fb-{i}",
                "check_time": ts,
                "check_item": "BS5KG",
                "force": 600.0 + i * 10.0,
                "force_values": [580.0 + i * 10.0, 620.0 + i * 10.0],
                "min_ok_value": 200.0,
                "test_standard": "200",
                "result": "Pass,Pass",
                "part_model": "FM-4012WS-A",
                "machine_name": pd.NA if i % 2 == 0 else "",
                "produce_desc": " , G20#, G13#,",
            }
        )

    df = build_feature_frame(recs)
    unk = df[df["equip_id"] == "UNKNOWN"]
    assert len(unk) == 6
    assert (unk["equip_known"] == False).all()  # noqa: E712
    # 未知机台不得混成同一台计算任何 eq_* 历史或漂移特征
    for col in ("eq_prev_force", "eq_r5_force", "eq_r5_std", "eq_ewma_f_min", "eq_hours_since_prev"):
        assert unk[col].isna().all(), f"{col} 不应为未知机台计算跨记录历史特征"

    known = df[df["equip_id"] == "G20#"].sort_values("ts").reset_index(drop=True)
    assert len(known) == 6
    assert known["equip_known"].all()
    assert known.loc[1, "eq_prev_force"] == pytest.approx(known.loc[0, "force_val"])

    fc = process_ml.run_live_ml_forecast(records=recs, check_item="BS5KG", top_k=10)
    assert fc["unknown_equip_record_count"] == 6
    assert all(r["equip_id"] != "UNKNOWN" for r in fc["records"])
    assert [r["equip_id"] for r in fc["records"]] == ["G20#"]
    # 无训练模型时不能把原始实测值伪装成预测输出，也不能标成“过程平稳”
    assert fc["records"][0]["model_used"] is False
    assert fc["records"][0]["pred_next_fmin_p50"] is None
    assert fc["records"][0]["pred_next_fmin_p15"] is None
    assert "过程平稳" not in fc["records"][0]["risk_level_label"]
    assert fc["can_judge_calm"] is False


def test_process_ml_freshness_guards_and_scheduler_no_false_calm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import json

    from app.core import scheduler
    from app.db import copilot as conv_store

    mode = {"source": "mock"}

    def _fake_settings() -> Settings:
        return Settings(
            data_source=mode["source"],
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

    # 1) 模拟模式无缓存：绝不打真实接口
    real_fetch_called = {"n": 0}

    def _forbid_fetch(*args, **kwargs):
        real_fetch_called["n"] += 1
        raise AssertionError("模拟模式绝不可调用真实 MOM 刷新接口")

    monkeypatch.setattr(process_ml, "fetch_real_mom_snapshot", _forbid_fetch)
    fc_empty = process_ml.run_live_ml_forecast(top_k=10)
    assert fc_empty["data_status"] == "no_valid_data"
    assert fc_empty["can_judge_calm"] is False
    assert real_fetch_called["n"] == 0

    # 训练模型供后续边界验证
    fresh_recs = _make_realistic_records(90)
    process_ml.train_real_process_models(records=fresh_recs)

    # 2) 模拟模式过期缓存：返回过期状态，不打真实接口，且调度器不可判平稳跳过
    stale_time = (datetime.now(timezone.utc) - timedelta(hours=72)).strftime("%Y-%m-%dT%H:%M:%SZ")
    stale_recs = _make_realistic_records(90, anchor_end=datetime.now(timezone.utc) - timedelta(hours=72))
    real_dataset.snapshot_path().write_text(
        json.dumps({"records": stale_recs, "fetched_at": stale_time, "complete": True}),
        encoding="utf-8",
    )
    fc_stale_mock = process_ml.run_live_ml_forecast(top_k=10)
    assert fc_stale_mock["data_status"] == "stale"
    assert fc_stale_mock["is_stale"] is True
    assert fc_stale_mock["can_judge_calm"] is False
    assert fc_stale_mock["can_ingest_as_new_risk"] is False
    assert real_fetch_called["n"] == 0

    captured_jobs: list[dict[str, Any]] = []
    monkeypatch.setattr("app.core.agent.jobs.start_job", lambda req, on_complete=None: captured_jobs.append(req) or {"job_id": f"j-{len(captured_jobs)}", "status": "running"})

    t_stale = conv_store.create_scheduled_task(
        {"name": "过期不跳过", "scenario": "led", "instruction": "常规巡检", "ml_radar_trigger": True, "ml_min_risk_score": 95.0}
    )
    res_stale = scheduler.execute_task(t_stale["id"], reason="manual")
    assert res_stale["job"] is not None
    assert res_stale["ml_radar"]["fallback"] is True
    assert res_stale["ml_radar"]["data_status"] == "stale"
    with scheduler._RUN_GUARD:
        scheduler._RUNNING_TASKS.discard(t_stale["id"])

    # 3) 未来时间超时钟容差 -> incomplete（不可当作新鲜/平稳）
    future_time = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    real_dataset.snapshot_path().write_text(
        json.dumps({"records": fresh_recs, "fetched_at": future_time, "complete": True}),
        encoding="utf-8",
    )
    fc_future = process_ml.run_live_ml_forecast(top_k=10)
    assert fc_future["data_status"] == "incomplete"
    assert fc_future["can_judge_calm"] is False

    # 4) 全局最新一条不能掩盖旧机台：单机超期从当前告警排除并明确计数
    mixed_recs = [r for r in fresh_recs if not (r["check_item"] == "WP100g" and r["machine_name"] == "EQ-04")]
    old_eq4 = [r for r in stale_recs if r["check_item"] == "WP100g" and r["machine_name"] == "EQ-04"]
    fc_mixed = process_ml.run_live_ml_forecast(records=mixed_recs + old_eq4, check_item="WP100g", top_k=10)
    assert fc_mixed["stale_excluded_machines"] == 1
    assert all(r["equip_id"] != "EQ-04" for r in fc_mixed["records"])

    # 5) 指定机台过滤无结果 -> 不可判平稳
    fc_no_hit = process_ml.run_live_ml_forecast(records=fresh_recs, equip_id="NO-SUCH-EQ", top_k=10)
    assert fc_no_hit["total_machines"] == 0
    assert fc_no_hit["can_judge_calm"] is False

    # 6) 真实模式过期 -> 尝试只读刷新；刷新失败返回脱敏错误 + 过期历史数据
    mode["source"] = "real"
    real_dataset.snapshot_path().write_text(
        json.dumps({"records": stale_recs, "fetched_at": stale_time, "complete": True}),
        encoding="utf-8",
    )

    def _fail_real_fetch(*args, **kwargs):
        raise RuntimeError("GET http://192.0.2.1:8080/mock-upstream/pull-force failed Authorization: Bearer secret-token-123")

    monkeypatch.setattr(process_ml, "fetch_real_mom_snapshot", _fail_real_fetch)
    fc_real_fail = process_ml.run_live_ml_forecast(top_k=10)
    assert fc_real_fail["data_status"] == "stale"
    assert fc_real_fail["refresh_attempted"] is True
    assert fc_real_fail["refresh_succeeded"] is False
    assert "192.0.2.1" not in (fc_real_fail["refresh_error"] or "")
    assert "secret-token-123" not in (fc_real_fail["refresh_error"] or "")
    assert len(fc_real_fail["records"]) > 0

    # 6b) sanitize_error_message 对 Authorization/Bearer、带引号 JSON 密钥、Cookie 一律返回通用安全提示，不透传任何秘密
    for raw_err, secret_needle in (
        ("Authorization: Bearer eyJhbGciOi.fake-jwt-payload", "fake-jwt-payload"),
        ('{"password": "my-quoted-password-99", "code": 401}', "my-quoted-password-99"),
        ("Set-Cookie: qai_session=sess-secret-888; HttpOnly", "sess-secret-888"),
        ('{"api_key": "sk-test-777"}', "sk-test-777"),
    ):
        safe_msg = real_dataset.sanitize_error_message(RuntimeError(raw_err))
        assert secret_needle not in safe_msg
        assert "敏感明细" in safe_msg

    # 7) 真实模式刷新若某工序中断/空，不覆盖已有完整缓存
    complete_marker = {"records": fresh_recs, "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "complete": True}
    real_dataset.snapshot_path().write_text(json.dumps(complete_marker), encoding="utf-8")

    class _PartialProv:
        source = "real"
        source_label = "真实 MOM（只读）"

        def list_pull_force(self, *, process_type, current=1, size=100):
            from types import SimpleNamespace

            if process_type == 1:
                return SimpleNamespace(connected=True, total=3, records=fresh_recs[:3], message="ok")
            return SimpleNamespace(connected=False, total=0, records=[], message="http://192.0.2.1:8080/mock-upstream timeout")

    partial_res = real_dataset.fetch_real_mom_snapshot(pages_per_process=1, pb_pages=1, provider=_PartialProv(), save_cache=True)
    assert partial_res["complete"] is False
    assert "PB" in partial_res["missing_processes"]
    assert partial_res["cache_preserved"] is True
    # 完整缓存未被覆盖
    saved_after = real_dataset.load_cached_snapshot()
    assert saved_after is not None and len(saved_after["records"]) == len(fresh_recs)

    # 8) 真实工序数据不完整时禁止训练覆盖旧模型
    monkeypatch.setattr(process_ml, "fetch_real_mom_snapshot", real_dataset.fetch_real_mom_snapshot)
    with pytest.raises(RuntimeError, match="不完整"):
        process_ml.train_real_process_models(refresh_snapshot=True, pages_per_process=1, provider=_PartialProv())

    # 9) 仅重训部分检验项时，未参与本次训练的旧 artifact（如 BS5KG）不得冒充已训练模型；
    #    且当 summary 带有 training_run_id 时，缺失 training_run_id 的旧 artifact 也必须拒绝（仅旧摘要无 run_id 时兼容）
    only_wp_recs = [r for r in fresh_recs if r["check_item"] == "WP100g"]
    partial_summary = process_ml.train_real_process_models(records=only_wp_recs)
    assert "WP100g" in partial_summary["models"]
    assert "BS5KG" in partial_summary["skipped"]
    assert process_ml._load_artifact("BS5KG", summary=partial_summary) is None

    import joblib

    legacy_wp = dict(joblib.load(process_ml._artifact_path("WP100g")))
    legacy_wp.pop("training_run_id", None)
    joblib.dump(legacy_wp, process_ml._artifact_path("WP100g"))
    assert process_ml._load_artifact("WP100g", summary=partial_summary) is None
    legacy_summary = {k: v for k, v in partial_summary.items() if k != "training_run_id"}
    assert process_ml._load_artifact("WP100g", summary=legacy_summary) is not None

    # 恢复带 run_id 的 WP100g artifact 继续校验部分缺模型预测行为
    legacy_wp["training_run_id"] = partial_summary["training_run_id"]
    joblib.dump(legacy_wp, process_ml._artifact_path("WP100g"))
    fc_partial_model = process_ml.run_live_ml_forecast(records=fresh_recs, top_k=20)
    bs5_rows = [r for r in fc_partial_model["records"] if r["check_item"] == "BS5KG"]
    assert bs5_rows and all(r["model_used"] is False and r["pred_next_fmin_p50"] is None for r in bs5_rows)
    assert fc_partial_model["can_judge_calm"] is False


def test_patrol_and_tool_agent_block_stale_risks_and_no_none_percent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import json

    from app.config import get_settings
    from app.core.agent.patrol import run_patrol_workflow
    from app.core.agent.tool_agent import run_tool_calling_agent

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("DATA_SOURCE", "mock")
    monkeypatch.setenv("AUTH_MODE", "off")
    monkeypatch.setenv("MOCK_MOM_DB", str(data_dir / "mock_mom.sqlite"))
    monkeypatch.setenv("PREDICTION_DB", str(data_dir / "predictions.sqlite"))
    monkeypatch.setenv("MODELS_DIR", str(data_dir / "models"))
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("ARTIFACTS_DIR", str(data_dir / "artifacts"))
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://192.0.2.1:9999/mock-llm/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    get_settings.cache_clear()

    from scripts.init_mock_mom import main as init_main
    import sys

    old_argv = sys.argv
    sys.argv = ["init_mock_mom", "--pull-n", "60", "--seed", "42"]
    try:
        init_main()
    finally:
        sys.argv = old_argv

    stale_fc = {
        "trained": True,
        "model_available": True,
        "data_status": "stale",
        "data_status_label": "历史快照已过期",
        "data_status_message": "历史快照已过期（距今 72 小时），不可作为新增风险入账",
        "is_stale": True,
        "can_ingest_as_new_risk": False,
        "snapshot_fetched_at": "2026-12-01T00:00:00Z",
        "total_machines": 1,
        "high_risk_count": 1,
        "active_high_risk_count": 1,
        "medium_risk_count": 0,
        "dismissed_recent_count": 0,
        "records": [
            {
                "equip_id": "STALE-EQ-99",
                "check_item": "WP100g",
                "part_model": "LED-X",
                "sample_count": 10,
                "latest_f_min": 5.1,
                "spec_low": 6.0,
                "pred_next_fmin_p50": 5.2,
                "pred_next_fmin_p15": 4.9,
                "risk_score": 88.0,
                "risk_level": "high",
                "risk_level_label": "高风险预警",
                "cusum_lower": 4.2,
                "signals": ["历史过期测试告警"],
                "is_recent_dismissed": False,
            }
        ],
    }
    monkeypatch.setattr("app.core.ml.process_ml.run_live_ml_forecast", lambda **kwargs: stale_fc)

    # 1) patrol.py：过期快照绝不能把 STALE-EQ-99 写入 risks
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    patrol_res = run_patrol_workflow(scenario="led", task="每日巡检", thread_id="th-stale-patrol")
    assert not any(r.get("object") == "STALE-EQ-99" for r in patrol_res["risks"])
    ml_call = next(c for c in patrol_res["tool_calls"] if c["tool"] == "predict_quality_ml")
    assert ml_call["data_quality"] == "stale"

    # 2) tool_agent.py：过期 ML 不入账为 risks；缺 BOM 配粉查询消息不出现 None%
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    get_settings.cache_clear()
    monkeypatch.setattr(
        "app.core.ml.powder_ml.recommend_powder_recipe",
        lambda **kwargs: {
            "recommendation_source": "insufficient_info",
            "recommendation_source_label": "资料不足（待补充 BOM）",
            "is_sufficient": False,
            "predicted_pg_ratio_pct": None,
            "predicted_red_share_pct": None,
            "missing_fields": ["chip_spec", "holder_size", "glue_family"],
            "missing_field_details": [{"field": "chip_spec", "label": "芯片规格", "hint": "..."}],
            "similar_recipes": [],
            "hint": "缺少芯片规格、支架结构、胶水系列，暂不估算",
        },
    )
    step = {"n": 0}

    def _fake_turn(**kwargs):
        step["n"] += 1
        if step["n"] == 1:
            return {
                "content": "",
                "finish_reason": "tool_calls",
                "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "predict_quality_ml", "arguments": "{}"}},
                    {
                        "id": "c2",
                        "type": "function",
                        "function": {
                            "name": "predict_powder_ml",
                            "arguments": json.dumps({"mode": "recommend", "product_type": "NEW-UNKNOWN-999"}),
                        },
                    },
                ],
            }
        return {
            "content": "报告标题：过期快照与缺资料降级说明\n\n## 核心定性\n- 过程快照已过期未计入新增风险；配粉缺 BOM 暂不估算。\n\n## 建议措施\n- 刷新快照并补充 BOM。",
            "finish_reason": "stop",
            "tool_calls": [],
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", _fake_turn)
    ta_res = run_tool_calling_agent(scenario="led", task="排查高风险并查新型号配粉", thread_id="th-stale-ta")
    assert not any(r.get("object") == "STALE-EQ-99" for r in ta_res["risks"])
    powder_call = next(c for c in ta_res["tool_calls"] if c["tool"] == "predict_powder_ml")
    assert "None%" not in (powder_call.get("message") or "")
    assert "缺少" in (powder_call.get("message") or "")
    get_settings.cache_clear()
