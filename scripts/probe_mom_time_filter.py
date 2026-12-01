#!/usr/bin/env python3
"""只读探测拉力分页接口是否支持服务端时间过滤。不打印 token、密码或完整条码。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.providers.http_cache import reset_caches  # noqa: E402
from app.core.providers.mom_api import MOMApiProvider, _extract_records  # noqa: E402
from app.core.providers.normalize import first_present  # noqa: E402


def _mask(value):
    if value is None:
        return None
    text = str(value)
    if len(text) <= 6:
        return "***"
    return text[:2] + "***" + text[-2:]


def _times(rows):
    out = []
    for row in rows:
        ts = first_present(row, "checkTime", "check_time")
        if ts:
            out.append(str(ts))
    return out


def _summarize(payload, label, extra=None):
    rows, total = _extract_records(payload)
    times = _times(rows)
    keys = sorted(rows[0].keys()) if rows else []
    info_keys = []
    if rows:
        info = rows[0].get("info") or rows[0].get("Info")
        if isinstance(info, dict):
            info_keys = sorted(info.keys())
        elif isinstance(info, str) and info.startswith("{"):
            try:
                parsed = json.loads(info)
                if isinstance(parsed, dict):
                    info_keys = sorted(parsed.keys())
            except json.JSONDecodeError:
                info_keys = ["<unparsed-string>"]
    data = payload.get("data") if isinstance(payload, dict) else None
    data_keys = sorted(data.keys()) if isinstance(data, dict) else []
    return {
        "label": label,
        "http_top_keys": sorted(payload.keys()) if isinstance(payload, dict) else type(payload).__name__,
        "data_keys": data_keys,
        "record_field_names": keys,
        "info_field_names": info_keys,
        "declared_total": total,
        "page_rows": len(rows),
        "check_time_first": times[0] if times else None,
        "check_time_last": times[-1] if times else None,
        "check_time_min": min(times) if times else None,
        "check_time_max": max(times) if times else None,
        "test_types": sorted({str(first_present(r, "testType", "test_type")) for r in rows}),
        "process_types_in_row": sorted({str(first_present(r, "type", "processType")) for r in rows}),
        "has_force": any(first_present(r, "force", "Force") is not None for r in rows),
        "has_pass_force": any(first_present(r, "passForce", "pass_force") is not None for r in rows),
        "has_min_ok": any(first_present(r, "minOkValue", "min_ok_value") is not None for r in rows),
        "has_max_ok": any(first_present(r, "maxOkValue", "max_ok_value") is not None for r in rows),
        "has_part_model": any(first_present(r, "partModel", "part_model") is not None for r in rows),
        "has_machine": any(first_present(r, "machineName", "machine_name") is not None for r in rows),
        "has_batch": any(first_present(r, "batchNo", "batch_no") is not None for r in rows),
        "sample_id": _mask(first_present(rows[0], "id") if rows else None),
        "extra": extra or {},
    }


def _try(provider, body, label):
    try:
        payload = provider._request("POST", "/pull-push-force/page", json_body=body)
        return {"ok": True, **_summarize(payload, label)}
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "label": label,
            "error_type": exc.__class__.__name__,
            "error": str(exc)[:200],
        }


def main():
    reset_caches()
    provider = MOMApiProvider()
    health = provider.health()
    report = {
        "connected": bool(health.get("connected")),
        "message": health.get("message"),
        "probes": [],
        "conclusion": "",
    }
    if not health.get("connected"):
        report["conclusion"] = "真实 MOM 未连接，无法核实时间过滤。"
        Path(ROOT / "docs" / "mom-time-filter-probe.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    base_body = {"type": 1, "current": 1, "size": 20}
    base = _try(provider, base_body, "baseline_type1_p1_size20")
    report["probes"].append(base)
    page2 = _try(provider, {"type": 1, "current": 2, "size": 20}, "baseline_type1_p2_size20")
    report["probes"].append(page2)
    type2 = _try(provider, {"type": 2, "current": 1, "size": 20}, "baseline_type2_p1_size20")
    report["probes"].append(type2)

    # 用远离当前页时间范围的窗口：若服务端过滤生效，总量或页内时间应明显变化。
    window_end = datetime(2024, 1, 15, 0, 0, tzinfo=timezone.utc)
    window_start = window_end - timedelta(days=1)
    iso = (window_start.strftime("%Y-%m-%dT%H:%M:%SZ"), window_end.strftime("%Y-%m-%dT%H:%M:%SZ"))
    local = (window_start.strftime("%Y-%m-%d %H:%M:%S"), window_end.strftime("%Y-%m-%d %H:%M:%S"))
    date_only = ("2024-01-14", "2024-01-15")

    candidates = [
        ("startTime/endTime ISO", {"startTime": iso[0], "endTime": iso[1]}),
        ("startTime/endTime local", {"startTime": local[0], "endTime": local[1]}),
        ("start_time/end_time ISO", {"start_time": iso[0], "end_time": iso[1]}),
        ("checkTimeStart/End ISO", {"checkTimeStart": iso[0], "checkTimeEnd": iso[1]}),
        ("beginTime/endTime local", {"beginTime": local[0], "endTime": local[1]}),
        ("startCheckTime/endCheckTime ISO", {"startCheckTime": iso[0], "endCheckTime": iso[1]}),
        ("checkStartTime/checkEndTime local", {"checkStartTime": local[0], "checkEndTime": local[1]}),
        ("params.startTime ISO", {"params": {"startTime": iso[0], "endTime": iso[1]}}),
        ("startDate/endDate", {"startDate": date_only[0], "endDate": date_only[1]}),
        ("checkTime date range local", {"checkTime": [local[0], local[1]]}),
    ]
    for name, extra in candidates:
        body = dict(base_body)
        body.update(extra)
        report["probes"].append(_try(provider, body, name))

    # 用当前页已出现的时间做“应能命中”的对照，避免“旧窗口本来就没数据”的误判。
    if base.get("ok") and base.get("check_time_min") and base.get("check_time_max"):
        hit = {
            "startTime": base["check_time_min"],
            "endTime": base["check_time_max"],
        }
        report["probes"].append(_try(provider, {**base_body, **hit}, "startTime/endTime matching_current_page"))

    def _same_page(a, b):
        if not a.get("ok") or not b.get("ok"):
            return False
        return (
            a.get("declared_total") == b.get("declared_total")
            and a.get("check_time_min") == b.get("check_time_min")
            and a.get("check_time_max") == b.get("check_time_max")
            and a.get("page_rows") == b.get("page_rows")
        )

    supported = []
    ignored = []
    errors = []
    for probe in report["probes"]:
        if probe.get("label", "").startswith("baseline"):
            continue
        if not probe.get("ok"):
            errors.append(probe.get("label"))
            continue
        if base.get("ok") and _same_page(base, probe) and "matching_current_page" not in probe.get("label", ""):
            ignored.append(probe.get("label"))
        elif base.get("ok") and not _same_page(base, probe):
            supported.append(
                {
                    "label": probe.get("label"),
                    "declared_total": probe.get("declared_total"),
                    "check_time_min": probe.get("check_time_min"),
                    "check_time_max": probe.get("check_time_max"),
                }
            )
        elif "matching_current_page" in probe.get("label", ""):
            # 命中当前页窗口却变化，也记录
            if not _same_page(base, probe):
                supported.append({"label": probe.get("label"), "note": "matching window changed page"})
            else:
                ignored.append(probe.get("label") + " (same as baseline, inconclusive alone)")

    report["supported_candidates"] = supported
    report["ignored_candidates"] = ignored
    report["error_candidates"] = errors
    if supported:
        report["conclusion"] = (
            "部分请求体字段使分页结果或声明总量发生变化，需人工复核是否为真正的服务端时间过滤，"
            "再决定是否采用。未复核前不得写入生产查询。"
        )
    else:
        report["conclusion"] = (
            "已试探的常见时间字段均未使分页结果相对基线明显变化，或请求失败。"
            "在未发现已核实的服务端时间过滤字段前，继续本地筛选并标注覆盖范围。"
        )

    out = ROOT / "docs" / "mom-time-filter-probe.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    # 控制台只打结论与字段名，不打原始行
    slim = {
        "connected": report["connected"],
        "message": report["message"],
        "baseline_fields": base.get("record_field_names") if base.get("ok") else None,
        "info_fields": base.get("info_field_names") if base.get("ok") else None,
        "baseline_total": base.get("declared_total") if base.get("ok") else None,
        "baseline_time": {
            "min": base.get("check_time_min"),
            "max": base.get("check_time_max"),
            "first": base.get("check_time_first"),
            "last": base.get("check_time_last"),
        }
        if base.get("ok")
        else None,
        "has_force": base.get("has_force"),
        "has_pass_force": base.get("has_pass_force"),
        "has_min_ok": base.get("has_min_ok"),
        "has_max_ok": base.get("has_max_ok"),
        "has_part_model": base.get("has_part_model"),
        "has_machine": base.get("has_machine"),
        "has_batch": base.get("has_batch"),
        "page2_time": {
            "min": page2.get("check_time_min"),
            "max": page2.get("check_time_max"),
            "first": page2.get("check_time_first"),
            "last": page2.get("check_time_last"),
            "total": page2.get("declared_total"),
        }
        if page2.get("ok")
        else page2,
        "supported_candidates": supported,
        "ignored_candidates": ignored,
        "error_candidates": errors,
        "conclusion": report["conclusion"],
        "written": str(out),
    }
    print(json.dumps(slim, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
