"""推理并写入独立预测库。"""

from __future__ import annotations

from typing import Any

from app.constants import SCENARIO_PULL_FORCE
from app.core.ml.explain import explain_matrix
from app.core.ml.registry import LoadedModel, load_model
from app.core.ml.status import classify_force_status


def predict_records(scenario: str, records: list[dict[str, Any]], loaded: LoadedModel | None = None) -> list[dict[str, Any]]:
    if not records:
        return []
    if scenario != SCENARIO_PULL_FORCE:
        raise ValueError(f"未知场景: {scenario}。本 Demo 只提供焊线/固晶拉力推力回归。")
    loaded = loaded or load_model(scenario)
    matrix = loaded.preprocessor.transform(records)
    preds = [float(x) for x in loaded.model.predict(matrix)]
    shaps = explain_matrix(loaded, matrix, records)
    out = []
    for rec, pred, shap in zip(records, preds, shaps, strict=False):
        status = classify_force_status(
            pred,
            rec.get("min_ok_value"),
            rec.get("max_ok_value"),
            rec.get("safe_point"),
            rec.get("pass_force"),
        )
        actual_status = None
        if rec.get("force") is not None:
            actual_status = classify_force_status(
                float(rec["force"]),
                rec.get("min_ok_value"),
                rec.get("max_ok_value"),
                rec.get("safe_point"),
                rec.get("pass_force"),
            )
        out.append(
            {
                **_public_pull(rec),
                "predicted_force": pred,
                "predicted_value": pred,
                "predicted_status": status["status"],
                "predicted_side": status["side"],
                "predicted_reason": status["reason"],
                "actual_force": rec.get("force"),
                "actual_status": None if not actual_status else actual_status["status"],
                "shap": shap,
                "unit": "gf",
            }
        )
    return out


def _public_pull(rec: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "id", "object_id", "process_type", "process_type_label", "test_type", "test_type_label",
        "wo_no", "wo_no_key", "part_no", "part_model", "barcode", "check_item", "check_method",
        "check_time", "pass_force", "result", "machine_name", "line_name", "batch_no",
        "product_spec", "wire_spec", "welding_wire_mode", "material_type", "wire_diameter",
        "chip_area", "min_ok_value", "max_ok_value", "safe_point", "has_powder",
        "powder_item_count", "powder_abs_dev_sum", "powder_max_rel_dev", "powder_order_no",
    ]
    return {k: rec.get(k) for k in keys}
