#!/usr/bin/env python3
"""Inspect force/passForce shapes only. No tokens, barcodes, or wo numbers."""
from __future__ import annotations
import json, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.providers.http_cache import reset_caches
from app.core.providers.mom_api import MOMApiProvider, _extract_records
from app.core.providers.normalize import first_present, to_float

def shape(value):
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, list):
        return f"list[{len(value)}]"
    if isinstance(value, dict):
        return "dict:" + ",".join(list(value.keys())[:8])
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return "empty-str"
        if s.startswith("{") or s.startswith("["):
            return "json-str:" + s[:40]
        if "," in s:
            return "csv-str:" + str(len(s.split(","))) + "parts"
        return "str"
    return type(value).__name__

def main():
    reset_caches()
    p = MOMApiProvider()
    payload = p._request("POST", "/pull-push-force/page", json_body={"type": 1, "current": 1, "size": 20})
    rows, _ = _extract_records(payload)
    shapes = Counter()
    pass_shapes = Counter()
    samples = []
    for row in rows:
        f = first_present(row, "force", "Force")
        pf = first_present(row, "passForce", "pass_force")
        shapes[shape(f)] += 1
        pass_shapes[shape(pf)] += 1
        if len(samples) < 6:
            samples.append({
                "force_shape": shape(f),
                "force_preview": (str(f)[:80] if f is not None else None),
                "force_float": to_float(f if not isinstance(f, (list, dict, str)) or (isinstance(f, str) and "," not in f and not str(f).startswith(("{","["))) else None),
                "pass_force_shape": shape(pf),
                "pass_force_preview": (str(pf)[:80] if pf is not None else None),
                "pass_force_float": to_float(pf),
                "result": str(first_present(row, "result"))[:40],
                "check_item": first_present(row, "checkItem"),
                "info_force": None if not isinstance(row.get("info"), dict) else str(row["info"].get("Force"))[:80],
            })
    print(json.dumps({
        "force_shapes": shapes.most_common(),
        "pass_force_shapes": pass_shapes.most_common(),
        "samples": samples,
    }, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    raise SystemExit(main())
