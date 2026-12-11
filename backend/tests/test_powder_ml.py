"""配粉比例异常检测与智能参考配方 ML 单元测试（不依赖外网 VPN）。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi.testclient import TestClient


def _make_synth_powder_snapshot(n_orders: int = 36) -> dict:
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
                    "CreateTime": f"2026-11-{(i % 28) + 1:02d}T09:00:00",
                    "HolderSize": "YZ2835(2236)PCT(2050LP)红铜方杯(0.2mm)-0.65H(无孔)40U",
                    "PlanQty": 500000.0,
                    "WorkCenter": "WC-01",
                },
                "detail": {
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
                    ]
                },
            }
        )
    return {"fetched_at": "2026-12-10T09:00:00+08:00", "order_count": len(orders), "orders": orders}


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
