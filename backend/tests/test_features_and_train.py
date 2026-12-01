import numpy as np

from app.core.ml.features import PULL_FORBIDDEN, pull_preprocessor
from app.core.ml.predict import predict_records
from app.core.ml.registry import load_model
from app.core.providers.mock_mom import MockMOMProvider


def test_forbidden_fields_not_in_features():
    pre = pull_preprocessor()
    assert not (PULL_FORBIDDEN & set(pre.feature_names))
    records = [
        {
            "part_model": "LED-2835-A",
            "force": 999,
            "result": "NG",
            "pass_force": 6,
            "wire_diameter": 25,
            "has_powder": 0,
        }
    ]
    pre.fit(records)
    x = pre.transform(records)
    assert x.shape[1] == len(pre.feature_names)
    assert "force" not in pre.feature_names


def test_trained_model_predict_and_shap(prepared_env):
    provider = MockMOMProvider(prepared_env)
    records = provider.list_pull_force(current=1, size=5).records
    loaded = load_model("pull_force")
    preds = predict_records("pull_force", records, loaded)
    assert len(preds) == 5
    for p in preds:
        assert isinstance(p["predicted_force"], float)
        assert p["predicted_status"] in {"预计规格内", "接近边界", "预计超限"}
        assert p["shap"]["features"]
        assert np.isfinite(p["shap"]["base_value"])
    assert any(abs(f["shap"]) > 0 for p in preds for f in p["shap"]["features"])


def test_model_features_exclude_machine_and_setpoints():
    pre = pull_preprocessor()
    names = set(pre.feature_names)
    for banned in {
        "machine_name", "line_name", "ultrasonic", "bond_force", "bond_time",
        "loop", "program_no", "超声", "键合力", "线弧", "程序号",
    }:
        assert banned not in names
    for required in {"part_model", "batch_no", "min_ok_value", "max_ok_value", "has_powder"}:
        assert required in names
