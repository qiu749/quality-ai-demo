#!/usr/bin/env python3
"""汇总归一化后字段可用率。不打印条码、工单、token。"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.providers.http_cache import reset_caches
from app.core.providers.mom_api import MOMApiProvider


def rate(rows, pred):
    if not rows:
        return 0.0
    return round(100.0 * sum(1 for r in rows if pred(r)) / len(rows), 1)


def main():
    reset_caches()
    provider = MOMApiProvider()
    recs = []
    for ptype in (1, 2):
        page = provider.list_pull_force(process_type=ptype, current=1, size=50)
        if not page.connected:
            print(json.dumps({"ok": False, "message": page.message}, ensure_ascii=False))
            return 1
        recs.extend(page.records)
    standards = provider.list_standards()
    items = Counter(str(r.get("check_item") or "") for r in recs)
    tests = Counter(str(r.get("test_type_label") or r.get("test_type") or "未知") for r in recs)
    results = Counter(str(r.get("result") or "") for r in recs)
    report = {
        "ok": True,
        "sample_size": len(recs),
        "standards_connected": standards.connected,
        "standards_count": len(standards.records or []),
        "check_item_counts": items.most_common(10),
        "test_type_counts": tests.most_common(),
        "result_counts": results.most_common(),
        "present_pct": {
            "force": rate(recs, lambda r: r.get("force") is not None),
            "pass_force": rate(recs, lambda r: r.get("pass_force") is not None),
            "min_ok_value": rate(recs, lambda r: r.get("min_ok_value") is not None),
            "max_ok_value": rate(recs, lambda r: r.get("max_ok_value") is not None),
            "safe_point": rate(recs, lambda r: r.get("safe_point") is not None),
            "part_model": rate(recs, lambda r: r.get("part_model") not in (None, "")),
            "machine_name": rate(recs, lambda r: r.get("machine_name") not in (None, "")),
            "batch_no": rate(recs, lambda r: r.get("batch_no") not in (None, "")),
            "check_time": rate(recs, lambda r: r.get("check_time") not in (None, "")),
            "test_type": rate(recs, lambda r: r.get("test_type") is not None),
            "wo_no": rate(recs, lambda r: r.get("wo_no") not in (None, "")),
        },
        "unique_machines": sorted({r.get("machine_name") for r in recs if r.get("machine_name")})[:12],
        "unique_products": sorted({r.get("part_model") for r in recs if r.get("part_model")})[:12],
        "unique_batches": sorted({str(r.get("batch_no")) for r in recs if r.get("batch_no")})[:8],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
