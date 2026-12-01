"""训练焊线/固晶 拉力·推力回归模型。默认使用模拟 MOM。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.core.ml.train import train_pull_force  # noqa: E402
from app.core.providers.base import get_provider  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="更少树，便于测试")
    args = parser.parse_args()
    settings = get_settings()
    if settings.is_real:
        print("警告：当前 DATA_SOURCE=real。演示训练应使用模拟 MOM。如继续，将只读拉取真实数据且不写入 MOM。")
    provider = get_provider(settings)
    records = provider.iter_pull_force()
    out = Path(settings.models_dir) / "pull_force"
    meta = train_pull_force(records, out, quick=args.quick)
    print(json.dumps(meta["metrics"], ensure_ascii=False, indent=2))
    print(f"产物目录: {out}")


if __name__ == "__main__":
    main()
