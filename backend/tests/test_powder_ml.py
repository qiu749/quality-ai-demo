"""配粉比例异常检测与智能参考配方 ML 单元测试（不依赖外网 VPN）。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.timeutil import SHANGHAI, to_shanghai_iso


def _make_synth_powder_snapshot(n_orders: int = 36) -> dict:
    now_sh = datetime.now(SHANGHAI)
    base_dt = now_sh - timedelta(days=n_orders + 2)
    orders = []
    for i in range(n_orders):
        ono = f"5101-2611{i + 1:05d}"
        is_wls = i % 2 == 0
        pt = "FM-TP3528WLS-455QH2-R90-AWXSSJ-QTJ5-3" if is_wls else "FM-DP3528WNS-455W-R809-AWOs-WLY5-3"
        base_b, base_a = (240.0, 24.0) if is_wls else (100.0, 10.0)
        base_y, base_r = (40.0, 5.0) if is_wls else (60.0, 2.5)
        k = 10.0 + (i % 5)
        # 注入 2 笔明显配比异常工单
        if i == n_orders - 1:
            act_r = base_r * k * 1.25  # 红粉偏多 +25%
            act_a = base_a * k * 0.88  # A/B 胶比例失调
        elif i == n_orders - 2:
            act_r = base_r * k * 1.0
            act_a = base_a * k * 1.0
            base_y_mult = 0.85  # 黄粉偏少 -15%
        else:
            act_r = base_r * k * (1.0 + ((i % 3) - 1) * 0.002)
            act_a = base_a * k
            base_y_mult = 1.0
        act_y = base_y * k * (base_y_mult if i == n_orders - 2 else 1.0)
        create_ts = (base_dt + timedelta(days=i)).strftime("%Y-%m-%dT09:00:00")
        orders.append(
            {
                "OrderNo": ono,
                "ProductType": pt,
                "items": [
                    {"ID": i * 10 + 1, "MaterialNo": "GE11B-K", "ActuralNum": round(base_b * k, 3)},
                    {"ID": i * 10 + 2, "MaterialNo": "GE11A-K", "ActuralNum": round(act_a, 3)},
                    {"ID": i * 10 + 3, "MaterialNo": "2BE560-A1-2", "ActuralNum": round(act_y, 3)},
                    {"ID": i * 10 + 4, "MaterialNo": "6BE599-A2-1", "ActuralNum": round(act_r, 3)},
                ],
                "master": {
                    "OrderID": f"guid-{i}",
                    "OrderNo": ono,
                    "CreateTime": create_ts,
                    "HolderSize": "YZ2835(2236)PCT(2050LP)红铜方杯(0.2mm)-0.65H(无孔)40U",
                    "PlanQty": 500000.0,
                    "WorkCenter": "WC-01",
                },
                "detail": {
                    "prdTaskDetails": [
                        {
                            "MaterialName": "蓝光芯片1530",
                            "MaterialSpec": "F1530J-C-452-280" if is_wls else "F1024D-B-455-195",
                        }
                    ],
                    "orderList": [
                        {
                            "OrderNo": f"{ono}-01",
                            "orderDetails": [
                                {"MaterialNo": "GE11B-K", "MaterialTypeName": "B胶", "MaterialDef": "", "BaseNum": base_b, "Accuracy": 0.003},
                                {"MaterialNo": "GE11A-K", "MaterialTypeName": "A胶", "MaterialDef": "", "BaseNum": base_a, "Accuracy": 0.003},
                                {"MaterialNo": "2BE560-A1-2", "MaterialTypeName": "荧光粉", "MaterialDef": "黄粉", "BaseNum": base_y, "Accuracy": 0.001},
                                {"MaterialNo": "6BE599-A2-1", "MaterialTypeName": "荧光粉", "MaterialDef": "红粉", "BaseNum": base_r, "Accuracy": 0.001},
                            ],
                        }
                    ],
                },
            }
        )
    return {"fetched_at": to_shanghai_iso(now_sh), "order_count": len(orders), "orders": orders}


def test_powder_ml_train_forecast_recommend_and_routes(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    (data_dir / "ml_cache").mkdir(parents=True)
    (data_dir / "models").mkdir(parents=True)
    snap_path = data_dir / "ml_cache" / "real_powder_snapshot.json"
    snap_path.write_text(json.dumps(_make_synth_powder_snapshot(36), ensure_ascii=False), encoding="utf-8")

    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MODELS_DIR", str(data_dir / "models"))
    monkeypatch.setenv("PREDICTION_DB", str(data_dir / "predictions.sqlite"))
    monkeypatch.setenv("AUTH_MODE", "off")
    monkeypatch.setenv("DATA_SOURCE", "mock")

    from app.config import get_settings

    get_settings.cache_clear()

    from app.core.ml.powder_ml import recommend_powder_recipe, run_powder_ml_forecast, train_powder_ml_models

    summary = train_powder_ml_models(refresh_snapshot=False)
    assert summary["order_count"] == 36
    assert summary["recipe_models"]["phosphor_glue_ratio"]["mae_pp"] >= 0

    fc = run_powder_ml_forecast(top_k=10)
    assert fc["total_orders"] == 36
    assert fc["high_risk_count"] >= 1
    top_order = fc["records"][0]
    assert top_order["order_no"] == "5101-261100036"
    assert top_order["risk_level"] == "high"
    assert any("A/B" in s or "红粉" in s for s in top_order["signals"])

    rec = recommend_powder_recipe(product_type="FM-TP3528WLS-455QH2-R90-AWXSSJ-QTJ5-3")
    assert rec["predicted_pg_ratio_pct"] > 0
    assert len(rec["similar_recipes"]) >= 1

    # API 路由端到端验证
    from app.main import app

    client = TestClient(app)
    r_st = client.get("/api/ml/powder/status")
    assert r_st.status_code == 200 and r_st.json()["data"]["trained"] is True

    r_fc = client.get("/api/ml/powder/forecast?top_k=5")
    assert r_fc.status_code == 200 and r_fc.json()["data"]["total_orders"] == 36

    r_rec = client.post("/api/ml/powder/recommend", json={"product_type": "FM-TP3528WLS-455QH2-R90-AWXSSJ-QTJ5-3"})
    assert r_rec.status_code == 200 and r_rec.json()["data"]["predicted_pg_ratio_pct"] > 0
    assert r_rec.json()["data"]["recommendation_source"] == "history_exact"


def test_powder_recipe_exact_bom_guards_missing_info_and_leak_free_eval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    (data_dir / "ml_cache").mkdir(parents=True)
    (data_dir / "models").mkdir(parents=True)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MODELS_DIR", str(data_dir / "models"))
    monkeypatch.setenv("PREDICTION_DB", str(data_dir / "predictions.sqlite"))
    monkeypatch.setenv("AUTH_MODE", "off")
    monkeypatch.setenv("DATA_SOURCE", "mock")

    from app.config import get_settings
    from app.core.ml import powder_ml

    get_settings.cache_clear()

    # 1) 模拟模式无缓存与显式重训绝不能触发真实配粉接口
    with pytest.raises(RuntimeError, match="模拟模式"):
        powder_ml.train_powder_ml_models(refresh_snapshot=False)
    with pytest.raises(RuntimeError, match="模拟模式"):
        powder_ml.train_powder_ml_models(refresh_snapshot=True)

    # 2) 构造带两套不同 BOM 的同型号历史 + 仅出现在未来测试集的新型号（验证零泄漏）
    snap = _make_synth_powder_snapshot(32)
    orders = snap["orders"]
    now_sh = datetime.now(SHANGHAI)
    # 在训练集里给 WLS 型号加入 3 单不同胶水/支架版本（GE22B-M + EMC 圆杯 0.90H，粉胶比 50%）
    for j in range(3):
        ono = f"5101-BOMALT-{j}"
        orders.insert(
            5 + j,
            {
                "OrderNo": ono,
                "ProductType": "FM-TP3528WLS-455QH2-R90-AWXSSJ-QTJ5-3",
                "items": [
                    {"ID": 9000 + j * 10 + 1, "MaterialNo": "GE22B-M", "ActuralNum": 1000.0},
                    {"ID": 9000 + j * 10 + 2, "MaterialNo": "GE22A-M", "ActuralNum": 100.0},
                    {"ID": 9000 + j * 10 + 3, "MaterialNo": "2BE560-A1-2", "ActuralNum": 440.0},
                    {"ID": 9000 + j * 10 + 4, "MaterialNo": "6BE599-A2-1", "ActuralNum": 110.0},
                ],
                "master": {
                    "OrderID": f"alt-{j}",
                    "OrderNo": ono,
                    "CreateTime": (now_sh - timedelta(days=25 - j)).strftime("%Y-%m-%dT09:00:00"),
                    "HolderSize": "YZ2835(3030)EMC圆杯-0.90H(有孔)20U",
                    "PlanQty": 200000.0,
                    "WorkCenter": "WC-02",
                },
                "detail": {
                    "prdTaskDetails": [{"MaterialName": "蓝光芯片1530", "MaterialSpec": "F1530J-C-452-280"}],
                    "orderList": [
                        {
                            "OrderNo": f"{ono}-01",
                            "orderDetails": [
                                {"MaterialNo": "GE22B-M", "MaterialTypeName": "B胶", "MaterialDef": "", "BaseNum": 100.0, "Accuracy": 0.003},
                                {"MaterialNo": "GE22A-M", "MaterialTypeName": "A胶", "MaterialDef": "", "BaseNum": 10.0, "Accuracy": 0.003},
                                {"MaterialNo": "2BE560-A1-2", "MaterialTypeName": "荧光粉", "MaterialDef": "黄粉", "BaseNum": 44.0, "Accuracy": 0.001},
                                {"MaterialNo": "6BE599-A2-1", "MaterialTypeName": "荧光粉", "MaterialDef": "红粉", "BaseNum": 11.0, "Accuracy": 0.001},
                            ],
                        }
                    ],
                },
            },
        )
    # 在最后 3 单放仅存在于未来留出集的新型号（严格时间切分下必须算 unseen）
    for j in range(3):
        ono = f"5101-FUTURE-{j}"
        orders.append(
            {
                "OrderNo": ono,
                "ProductType": "FM-FUTURE5050WWS-450W-R95-TEST",
                "items": [
                    {"ID": 9500 + j * 10 + 1, "MaterialNo": "GE11B-K", "ActuralNum": 1000.0},
                    {"ID": 9500 + j * 10 + 2, "MaterialNo": "GE11A-K", "ActuralNum": 100.0},
                    {"ID": 9500 + j * 10 + 3, "MaterialNo": "2BE560-A1-2", "ActuralNum": 220.0},
                    {"ID": 9500 + j * 10 + 4, "MaterialNo": "6BE599-A2-1", "ActuralNum": 88.0},
                ],
                "master": {
                    "OrderID": f"fut-{j}",
                    "OrderNo": ono,
                    "CreateTime": (now_sh - timedelta(hours=3 - j)).strftime("%Y-%m-%dT09:00:00"),
                    "HolderSize": "5050 PCT 方杯 0.70H",
                    "PlanQty": 100000.0,
                    "WorkCenter": "WC-01",
                },
                "detail": {
                    "prdTaskDetails": [{"MaterialName": "蓝光芯片1530", "MaterialSpec": "F1530J-C-450-260"}],
                    "orderList": [
                        {
                            "OrderNo": f"{ono}-01",
                            "orderDetails": [
                                {"MaterialNo": "GE11B-K", "MaterialTypeName": "B胶", "MaterialDef": "", "BaseNum": 100.0, "Accuracy": 0.003},
                                {"MaterialNo": "GE11A-K", "MaterialTypeName": "A胶", "MaterialDef": "", "BaseNum": 10.0, "Accuracy": 0.003},
                                {"MaterialNo": "2BE560-A1-2", "MaterialTypeName": "荧光粉", "MaterialDef": "黄粉", "BaseNum": 22.0, "Accuracy": 0.001},
                                {"MaterialNo": "6BE599-A2-1", "MaterialTypeName": "荧光粉", "MaterialDef": "红粉", "BaseNum": 8.8, "Accuracy": 0.001},
                            ],
                        }
                    ],
                },
            }
        )

    snap_path = data_dir / "ml_cache" / "real_powder_snapshot.json"
    snap_path.write_text(json.dumps({"fetched_at": to_shanghai_iso(now_sh), "order_count": len(orders), "orders": orders}, ensure_ascii=False), encoding="utf-8")

    summary = powder_ml.train_powder_ml_models(refresh_snapshot=False)
    pg_m = summary["recipe_models"]["phosphor_glue_ratio"]
    assert pg_m["product_median_baseline_mae_pp"] >= 0.0
    assert pg_m["seen_product_count"] >= 1
    assert pg_m["unseen_product_count"] == 3
    assert pg_m["seen_mae_pp"] is not None
    assert pg_m["unseen_mae_pp"] is not None
    assert summary["eval_split_policy"] == "strict_time_holdout_80_20_no_test_leakage"

    # 3) 完整型号精确匹配 + BOM 过滤避免混用不匹配配方
    rec_ge22 = powder_ml.recommend_powder_recipe(
        product_type="FM-TP3528WLS-455QH2-R90-AWXSSJ-QTJ5-3",
        glue_family="GE22",
    )
    assert rec_ge22["recommendation_source"] == "history_exact"
    assert rec_ge22["exact_match_count"] == 3
    assert rec_ge22["bom_mismatch_excluded_count"] == 16
    assert rec_ge22["predicted_pg_ratio_pct"] == pytest.approx(50.0, abs=0.2)
    assert rec_ge22["pg_ratio_range"] is not None
    assert "仅按已输入字段匹配" in rec_ge22["match_scope_note"]

    # 4) 同系列不同完整胶号 / 不同芯片亮度档不能混作同款
    rec_diff_full_glue = powder_ml.recommend_powder_recipe(
        product_type="FM-TP3528WLS-455QH2-R90-AWXSSJ-QTJ5-3",
        glue_family="GE11B-Z",
    )
    assert rec_diff_full_glue["recommendation_source"] == "insufficient_info"
    assert rec_diff_full_glue["predicted_pg_ratio_pct"] is None

    rec_diff_chip_bin = powder_ml.recommend_powder_recipe(
        product_type="FM-TP3528WLS-455QH2-R90-AWXSSJ-QTJ5-3",
        chip_spec="F1530J-C-452-180",
    )
    assert rec_diff_chip_bin["recommendation_source"] == "insufficient_info"
    assert rec_diff_chip_bin["predicted_pg_ratio_pct"] is None

    # 4b) 同款型号传入无效胶水占位（unknown / abc）不可跳过校验误判为 history_exact，必须按冲突/缺项处理
    for bad_glue in ("unknown", "abc"):
        rec_same_bad_glue = powder_ml.recommend_powder_recipe(
            product_type="FM-TP3528WLS-455QH2-R90-AWXSSJ-QTJ5-3",
            glue_family=bad_glue,
        )
        assert rec_same_bad_glue["recommendation_source"] == "insufficient_info"
        assert rec_same_bad_glue["predicted_pg_ratio_pct"] is None
        assert "glue_family" in rec_same_bad_glue["missing_fields"]

    # 5) 新型号传入无效占位（unknown / xxxx / abc）必须拒绝并报缺项 + null 数值，且不编造无关相似案例
    rec_invalid = powder_ml.recommend_powder_recipe(
        product_type="ZZ-UNRELATED-9999",
        chip_spec="unknown",
        holder_size="xxxx",
        glue_family="abc",
    )
    assert rec_invalid["recommendation_source"] == "insufficient_info"
    assert rec_invalid["predicted_pg_ratio_pct"] is None
    assert rec_invalid["predicted_red_share_pct"] is None
    assert set(rec_invalid["missing_fields"]) == {"chip_spec", "holder_size", "glue_family"}
    assert rec_invalid["similar_recipes"] == []

    # 6) 新型号提供完整可解析芯片/支架/胶水 -> ML 仅输出点估计 + 独立离线误差说明（不拼凑误差区间）
    rec_ml = powder_ml.recommend_powder_recipe(
        product_type="FM-TP3528WLS-455QH2-R90-NEW2026",
        chip_spec="F1530J-C-452-280",
        holder_size="2835 PCT 方杯 0.65H",
        glue_family="GE11",
    )
    assert rec_ml["recommendation_source"] == "ml_estimate"
    assert rec_ml["predicted_pg_ratio_pct"] is not None
    assert rec_ml["predicted_red_share_pct"] is not None
    assert rec_ml["pg_ratio_range"] is None
    assert rec_ml["red_share_range"] is None
    assert rec_ml["offline_error_note"]
    assert len(rec_ml["similar_recipes"]) >= 1
    get_settings.cache_clear()
