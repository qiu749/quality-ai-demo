from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ["DATA_SOURCE"] = "mock"


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO


@pytest.fixture(scope="session")
def prepared_env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("qaidemo")
    data_dir = tmp / "data"
    data_dir.mkdir()
    mock_db = data_dir / "mock_mom.sqlite"
    pred_db = data_dir / "predictions.sqlite"
    models = data_dir / "models"
    os.environ["DATA_SOURCE"] = "mock"
    os.environ["MOCK_MOM_DB"] = str(mock_db)
    os.environ["PREDICTION_DB"] = str(pred_db)
    os.environ["MODELS_DIR"] = str(models)
    os.environ["DATA_DIR"] = str(data_dir)
    os.environ["ARTIFACTS_DIR"] = str(data_dir / "artifacts")
    os.environ["MOM_LOGIN_ACCOUNT"] = ""
    os.environ["MOM_LOGIN_PASSWORD"] = ""

    from app.config import get_settings
    from app.core.providers.base import reset_provider
    from app.core.providers.http_cache import reset_caches
    from app.core.agent.analyze import reset_analyze_graph
    from app.core.agent.checkpoint import reset_checkpointer

    get_settings.cache_clear()
    reset_provider()
    reset_caches()
    reset_analyze_graph()
    reset_checkpointer()
    settings = get_settings()

    from scripts.init_mock_mom import main as init_main
    import sys as _sys

    argv = _sys.argv
    _sys.argv = ["init_mock_mom", "--pull-n", "180", "--seed", "42"]
    try:
        init_main()
    finally:
        _sys.argv = argv

    from app.core.ml.train import train_pull_force
    from app.core.providers.mock_mom import MockMOMProvider

    provider = MockMOMProvider(settings)
    train_pull_force(provider.iter_pull_force(), models / "pull_force", quick=True)
    get_settings.cache_clear()
    reset_analyze_graph()
    reset_checkpointer()
    yield settings
    get_settings.cache_clear()
    reset_provider()
    reset_caches()
    reset_analyze_graph()
    reset_checkpointer()
