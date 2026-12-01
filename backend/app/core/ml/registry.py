"""加载已训练产物。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib

from app.config import Settings, get_settings
from app.constants import SCENARIO_PULL_FORCE


@dataclass
class LoadedModel:
    scenario: str
    model: Any
    preprocessor: Any
    metadata: dict[str, Any]
    dir: Path

    @property
    def feature_names(self) -> list[str]:
        return list(self.metadata.get("feature_names") or getattr(self.preprocessor, "feature_names", []))


class ModelNotFoundError(FileNotFoundError):
    pass


def model_dir(scenario: str, settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    return Path(settings.models_dir) / scenario


def load_model(scenario: str, settings: Settings | None = None) -> LoadedModel:
    directory = model_dir(scenario, settings)
    meta_path = directory / "metadata.json"
    model_path = directory / "model.joblib"
    pre_path = directory / "preprocessor.joblib"
    if not (meta_path.exists() and model_path.exists() and pre_path.exists()):
        name = "焊线/固晶拉力推力"
        raise ModelNotFoundError(f"{name} 模型产物不存在，请先运行训练脚本: {directory}")
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    return LoadedModel(
        scenario=scenario,
        model=joblib.load(model_path),
        preprocessor=joblib.load(pre_path),
        metadata=metadata,
        dir=directory,
    )


def load_eval_report(scenario: str, settings: Settings | None = None) -> dict[str, Any] | None:
    path = model_dir(scenario, settings) / "eval_report.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
