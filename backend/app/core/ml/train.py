"""时间切分训练、评估并保存 XGBoost 产物。禁止 LLM 或硬编码分数。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import accuracy_score, mean_absolute_error, mean_squared_error, r2_score

from app.constants import SCENARIO_PULL_FORCE
from app.core.ml.features import FeaturePreprocessor, pull_preprocessor
from app.core.ml.status import classify_force_status
from app.timeutil import parse_utc, to_shanghai_iso


def time_split(records: list[dict[str, Any]], time_key: str, test_ratio: float = 0.2) -> tuple[list, list]:
    dated = []
    for rec in records:
        ts = parse_utc(rec.get(time_key))
        dated.append((ts or datetime(1970, 1, 1, tzinfo=timezone.utc), rec))
    dated.sort(key=lambda x: x[0])
    if not dated:
        return [], []
    cut = max(1, int(len(dated) * (1 - test_ratio)))
    if cut >= len(dated):
        cut = len(dated) - 1
    train = [r for _, r in dated[:cut]]
    test = [r for _, r in dated[cut:]]
    return train, test


def _xgb_regressor(quick: bool = False) -> xgb.XGBRegressor:
    return xgb.XGBRegressor(
        n_estimators=80 if quick else 300,
        max_depth=4 if quick else 5,
        learning_rate=0.08,
        subsample=0.85,
        colsample_bytree=0.85,
        min_child_weight=2,
        objective="reg:squarederror",
        n_jobs=2,
        random_state=42,
    )


def train_pull_force(records: list[dict[str, Any]], out_dir: Path, quick: bool = False) -> dict[str, Any]:
    usable = [r for r in records if r.get("force") is not None]
    train, test = time_split(usable, "check_time")
    if len(train) < 20 or len(test) < 5:
        raise ValueError(f"拉力样本不足，无法按时间切分训练（train={len(train)}, test={len(test)}）")
    pre = pull_preprocessor()
    x_train = pre.fit_transform(train)
    y_train = np.array([float(r["force"]) for r in train], dtype=float)
    x_test = pre.transform(test)
    y_test = np.array([float(r["force"]) for r in test], dtype=float)
    model = _xgb_regressor(quick)
    model.fit(x_train, y_train)
    pred = model.predict(x_test)
    rmse = float(np.sqrt(mean_squared_error(y_test, pred)))
    mae = float(mean_absolute_error(y_test, pred))
    r2 = float(r2_score(y_test, pred))
    # 规格判定一致性：用预测力值对照规格，与真实力值对照规格是否同类（超限/不超限）
    actual_over, pred_over = [], []
    rows = []
    for rec, yt, yp in zip(test, y_test, pred, strict=False):
        a = classify_force_status(float(yt), rec.get("min_ok_value"), rec.get("max_ok_value"), rec.get("safe_point"), rec.get("pass_force"))
        p = classify_force_status(float(yp), rec.get("min_ok_value"), rec.get("max_ok_value"), rec.get("safe_point"), rec.get("pass_force"))
        actual_over.append(1 if a["status"] == "预计超限" else 0)
        pred_over.append(1 if p["status"] == "预计超限" else 0)
        rows.append(
            {
                "id": rec.get("id"),
                "barcode": rec.get("barcode"),
                "check_time": rec.get("check_time"),
                "check_time_shanghai": to_shanghai_iso(rec.get("check_time")),
                "actual_force": float(yt),
                "predicted_force": float(yp),
                "actual_status": a["status"],
                "predicted_status": p["status"],
            }
        )
    spec_acc = float(accuracy_score(actual_over, pred_over)) if actual_over else None
    metrics = {
        "task": "regression",
        "n_train": len(train),
        "n_test": len(test),
        "rmse": rmse,
        "mae": mae,
        "r2": r2,
        "spec_over_limit_accuracy": spec_acc,
        "train_start": to_shanghai_iso(train[0].get("check_time")),
        "train_end": to_shanghai_iso(train[-1].get("check_time")),
        "test_start": to_shanghai_iso(test[0].get("check_time")),
        "test_end": to_shanghai_iso(test[-1].get("check_time")),
        "split": "time",
        "note": "评估仅证明工程闭环，不代表产线正式精度。",
    }
    return _save(out_dir, SCENARIO_PULL_FORCE, model, pre, metrics, rows, records_note=len(usable))


def _save(
    out_dir: Path,
    scenario: str,
    model: Any,
    pre: FeaturePreprocessor,
    metrics: dict[str, Any],
    eval_rows: list[dict[str, Any]],
    records_note: int,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / "model.joblib"
    pre_path = out_dir / "preprocessor.joblib"
    joblib.dump(model, model_path)
    joblib.dump(pre, pre_path)
    metadata = {
        "scenario": scenario,
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "feature_names": pre.feature_names,
        "metrics": metrics,
        "n_records": records_note,
        "model_path": str(model_path),
        "preprocessor_path": str(pre_path),
        "data_source_trained_on": "mock",
        "disclaimer": "模型在模拟 MOM 数据上训练。评估只证明工程闭环。",
    }
    (out_dir / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "eval_report.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.DataFrame(eval_rows).to_csv(out_dir / "eval_predictions.csv", index=False, encoding="utf-8-sig")
    return metadata
