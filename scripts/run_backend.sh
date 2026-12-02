#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
export PYTHONPATH="$ROOT/backend"
export MPLBACKEND=Agg
MODE="${DATA_SOURCE:-}"
if [ -z "$MODE" ] && [ -f "$ROOT/.env" ]; then
  MODE="$(grep -E '^DATA_SOURCE=' "$ROOT/.env" | tail -n 1 | cut -d= -f2- | tr -d '\r ' || true)"
fi
if [ "${MODE:-mock}" != "real" ]; then
  if [ ! -f "$ROOT/data/mock_mom.sqlite" ]; then
    python -m scripts.init_mock_mom --force
  fi
  if [ ! -f "$ROOT/data/models/pull_force/model.joblib" ]; then
    python -m scripts.train_pull_force || echo "[warn] pull_force 模型训练跳过（若需预测专项请先安装 libomp）"
  fi
fi
exec uvicorn app.main:app --app-dir "$ROOT/backend" --host 127.0.0.1 --port 8000 --reload
