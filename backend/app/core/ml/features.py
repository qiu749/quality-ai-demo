"""特征构造。标签与对照字段不得进入预测输入。"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OrdinalEncoder

# 本周特征仅限：产品属性、测试标准、批次，以及可对齐的配粉。
# 线体/机台名称可用于展示，但不入模。机台设定参数因未做数采，不入模、不预留。
# force / result / pass_force / break_point 禁止入模。
PULL_CATEGORICAL = [
    "part_model",
    "part_no",
    "welding_wire_mode",
    "material_type",
    "wire_spec",
    "product_spec",
    "batch_no",
    "check_item",
    "check_method",
    "process_type",
    "test_type",
]
PULL_NUMERIC = [
    "wire_diameter",
    "chip_area",
    "min_ok_value",
    "max_ok_value",
    "safe_point",
    "has_powder",
    "powder_item_count",
    "powder_abs_dev_sum",
    "powder_max_rel_dev",
]
PULL_FORBIDDEN = {
    "force", "result", "pass_force", "break_point", "actual_value", "aoi_result",
    "line_name", "machine_name",
    "ultrasonic", "bond_force", "bond_time", "loop", "program_no",
    "超声", "键合力", "焊接时间", "线弧", "程序号",
}

class FeaturePreprocessor:
    def __init__(self, categorical: list[str], numeric: list[str], forbidden: set[str] | None = None):
        self.categorical = list(categorical)
        self.numeric = list(numeric)
        self.forbidden = set(forbidden or [])
        self.encoder = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
        self.imputer = SimpleImputer(strategy="median", keep_empty_features=True)
        self.feature_names: list[str] = self.categorical + self.numeric
        self.fitted = False

    def _frame(self, records: list[dict[str, Any]] | pd.DataFrame) -> pd.DataFrame:
        df = pd.DataFrame(records)
        for col in self.forbidden:
            if col in df.columns:
                df = df.drop(columns=[col])
        for col in self.categorical + self.numeric:
            if col not in df.columns:
                df[col] = np.nan
        # 类别转字符串，缺失用占位
        for col in self.categorical:
            df[col] = df[col].apply(lambda x: "MISSING" if x is None or (isinstance(x, float) and np.isnan(x)) else str(x))
        for col in self.numeric:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df[self.categorical + self.numeric]

    def fit(self, records: list[dict[str, Any]] | pd.DataFrame) -> "FeaturePreprocessor":
        df = self._frame(records)
        self.encoder.fit(df[self.categorical])
        encoded = self.encoder.transform(df[self.categorical])
        numeric = df[self.numeric].to_numpy(dtype=float)
        self.imputer.fit(np.hstack([encoded, numeric]))
        self.fitted = True
        return self

    def transform(self, records: list[dict[str, Any]] | pd.DataFrame) -> np.ndarray:
        if not self.fitted:
            raise RuntimeError("FeaturePreprocessor 尚未 fit")
        df = self._frame(records)
        encoded = self.encoder.transform(df[self.categorical])
        numeric = df[self.numeric].to_numpy(dtype=float)
        matrix = np.hstack([encoded, numeric])
        return self.imputer.transform(matrix)

    def fit_transform(self, records: list[dict[str, Any]] | pd.DataFrame) -> np.ndarray:
        return self.fit(records).transform(records)

    def to_dict(self) -> dict[str, Any]:
        return {
            "categorical": self.categorical,
            "numeric": self.numeric,
            "forbidden": sorted(self.forbidden),
            "feature_names": self.feature_names,
        }


def pull_preprocessor() -> FeaturePreprocessor:
    return FeaturePreprocessor(PULL_CATEGORICAL, PULL_NUMERIC, PULL_FORBIDDEN)
