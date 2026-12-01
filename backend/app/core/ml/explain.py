"""SHAP 解释。使用 TreeExplainer，禁止用 LLM 或硬编码分数代替。"""

from __future__ import annotations

from typing import Any

import numpy as np
import shap

from app.core.ml.registry import LoadedModel

_explainers: dict[str, shap.TreeExplainer] = {}


def get_explainer(loaded: LoadedModel) -> shap.TreeExplainer:
    key = str(loaded.dir)
    if key not in _explainers:
        _explainers[key] = shap.TreeExplainer(loaded.model)
    return _explainers[key]


def explain_matrix(loaded: LoadedModel, matrix: np.ndarray, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    explainer = get_explainer(loaded)
    shap_values = explainer.shap_values(matrix)
    if isinstance(shap_values, list):
        # 二分类取正类
        shap_values = shap_values[1] if len(shap_values) > 1 else shap_values[0]
    expected = explainer.expected_value
    if isinstance(expected, (list, np.ndarray)):
        expected = expected[1] if np.size(expected) > 1 else expected[0]
    names = loaded.feature_names
    results = []
    for i, row in enumerate(matrix):
        values = np.array(shap_values[i], dtype=float).reshape(-1)
        features = []
        for name, feat_value, shap_v in zip(names, row, values, strict=False):
            features.append(
                {
                    "name": name,
                    "value": _to_python(feat_value),
                    "shap": float(shap_v),
                    "raw": _raw_feature(records[i] if i < len(records) else {}, name),
                }
            )
        features_sorted = sorted(features, key=lambda x: abs(x["shap"]), reverse=True)
        results.append(
            {
                "base_value": float(expected),
                "features": features,
                "top": features_sorted[:8],
                "top_positive": [f for f in features_sorted if f["shap"] > 0][:5],
                "top_negative": [f for f in features_sorted if f["shap"] < 0][:5],
            }
        )
    return results


def _raw_feature(record: dict[str, Any], name: str) -> Any:
    value = record.get(name)
    if hasattr(value, "item"):
        return value.item()
    return value


def _to_python(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (np.floating, np.integer)):
        return float(value)
    try:
        if np.isnan(value):
            return None
    except Exception:
        return value
    return float(value) if isinstance(value, (int, float, np.number)) else value
