"""确定性质量统计：良率、趋势、分布、分组、对比与趋势异常。"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

from app.timeutil import parse_utc, to_shanghai_iso

TARGET_YIELD = {"led": 0.92, "smt": 0.96}


def yield_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    known = [r for r in records if r.get("passed") is not None]
    qty = len(known)
    pass_qty = sum(1 for r in known if r["passed"])
    fail_qty = qty - pass_qty
    rate = (pass_qty / qty) if qty else None
    return {
        "qty": qty,
        "inspected": qty,
        "pass_qty": pass_qty,
        "fail_qty": fail_qty,
        "unknown_qty": len(records) - qty,
        "yield_rate": None if rate is None else round(rate, 4),
        "defect_rate": None if rate is None else round(1 - rate, 4),
        "unit": "%",
    }


def _bucket(ts: datetime, grain: str) -> datetime:
    ts = ts.astimezone(timezone.utc)
    if grain == "hour":
        return ts.replace(minute=0, second=0, microsecond=0)
    if grain == "week":
        start = ts - timedelta(days=ts.weekday())
        return start.replace(hour=0, minute=0, second=0, microsecond=0)
    return ts.replace(hour=0, minute=0, second=0, microsecond=0)


def trend_points(records: list[dict[str, Any]], *, grain: str = "day") -> list[dict[str, Any]]:
    buckets: dict[datetime, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        ts = parse_utc(rec.get("inspect_time") or rec.get("check_time"))
        if ts is None or rec.get("passed") is None:
            continue
        buckets[_bucket(ts, grain)].append(rec)
    points = []
    for key in sorted(buckets):
        stats = yield_stats(buckets[key])
        points.append(
            {
                "period": to_shanghai_iso(key),
                "period_utc": key.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "qty": stats["qty"],
                "pass_qty": stats["pass_qty"],
                "fail_qty": stats["fail_qty"],
                "yield_rate": stats["yield_rate"],
            }
        )
    return points


def defect_distribution(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    fails = [r for r in records if r.get("passed") is False]
    counts: dict[str, int] = defaultdict(int)
    for rec in fails:
        name = str(rec.get("defect_type") or "未分类不良").strip() or "未分类不良"
        counts[name] += int(rec.get("defect_qty") or 1)
    total = sum(counts.values()) or 1
    items = [
        {"defect_type": name, "qty": qty, "share": round(qty / total, 4)}
        for name, qty in sorted(counts.items(), key=lambda x: x[1], reverse=True)
    ]
    return items


_GROUP_FIELDS = {
    "equipment": "machine_name",
    "machine": "machine_name",
    "process": ("process_name", "process_type_label"),
    "product": "part_model",
    "batch": ("batch_no", "material_lot"),
    "line": "line_name",
    "defect_type": "defect_type",
}


def _group_key(rec: dict[str, Any], group_by: str) -> str:
    field = _GROUP_FIELDS.get(group_by, group_by)
    if isinstance(field, tuple):
        for name in field:
            val = rec.get(name)
            if val not in (None, ""):
                return str(val)
        return "未标注"
    val = rec.get(field)
    return "未标注" if val in (None, "") else str(val)


def group_metrics(records: list[dict[str, Any]], group_by: str) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        buckets[_group_key(rec, group_by)].append(rec)
    total_fail = sum(1 for r in records if r.get("passed") is False) or 1
    groups = []
    for key, items in buckets.items():
        stats = yield_stats(items)
        machines = sorted({str(r.get("machine_name")) for r in items if r.get("machine_name")})
        groups.append(
            {
                "key": key,
                "name": key,
                "group_by": group_by,
                **stats,
                "share": round(stats["fail_qty"] / total_fail, 4) if stats["fail_qty"] else 0.0,
                "machines": machines,
                "machine_count": len(machines),
            }
        )
    groups.sort(key=lambda x: (x["yield_rate"] is None, x["yield_rate"] if x["yield_rate"] is not None else 1, -x["qty"]))
    return groups


def compare_groups(records: list[dict[str, Any]], dimension: str = "equipment") -> dict[str, Any]:
    groups = group_metrics(records, dimension)
    with_rate = [g for g in groups if g.get("yield_rate") is not None and g["qty"] > 0]
    if not with_rate:
        return {"dimension": dimension, "groups": groups, "outlier": None, "peer_mean": None}
    rates = [g["yield_rate"] for g in with_rate]
    peer_mean = float(np.mean(rates))
    outlier = min(with_rate, key=lambda g: g["yield_rate"])
    return {
        "dimension": dimension,
        "groups": groups,
        "peer_mean": round(peer_mean, 4),
        "outlier": outlier,
        "delta_to_peer": round(outlier["yield_rate"] - peer_mean, 4),
    }


def compare_windows(
    current: list[dict[str, Any]],
    baseline: list[dict[str, Any]],
) -> dict[str, Any]:
    cur = yield_stats(current)
    base = yield_stats(baseline)
    delta = None
    if cur["yield_rate"] is not None and base["yield_rate"] is not None:
        delta = round(cur["yield_rate"] - base["yield_rate"], 4)
    return {"current": cur, "baseline": base, "delta_yield": delta}


def detect_trend_anomalies(points: list[dict[str, Any]], *, min_points: int = 3) -> dict[str, Any]:
    usable = [p for p in points if p.get("yield_rate") is not None and (p.get("qty") or 0) > 0]
    anomalies: list[dict[str, Any]] = []
    if len(usable) < min_points:
        return {
            "anomalies": anomalies,
            "consecutive_drops": 0,
            "message": "趋势点不足，无法判断下降或偏移",
            "method": "statistical_rule",
        }
    drops = 0
    max_run = 0
    for prev, curr in zip(usable, usable[1:]):
        if curr["yield_rate"] < prev["yield_rate"] - 1e-9:
            drops += 1
            max_run = max(max_run, drops)
        else:
            drops = 0
    if max_run >= 2:
        anomalies.append(
            {
                "type": "yield_drop",
                "kind": "已发生异常" if usable[-1]["yield_rate"] < usable[0]["yield_rate"] else "潜在风险",
                "message": f"良率连续 {max_run} 个统计周期下降（统计规则，不是已验证的机器学习预测）",
                "consecutive_drops": max_run,
                "from": usable[-(max_run + 1)]["yield_rate"],
                "to": usable[-1]["yield_rate"],
            }
        )
    rates = np.array([p["yield_rate"] for p in usable], dtype=float)
    if len(rates) >= 4:
        mid = len(rates) // 2
        early, late = rates[:mid], rates[mid:]
        if late.size and early.size and float(np.mean(early) - np.mean(late)) >= 0.03:
            anomalies.append(
                {
                    "type": "level_shift",
                    "kind": "潜在风险",
                    "message": "后期平均良率较前期下降超过 3 个百分点（统计对比，不是已验证的机器学习预测）",
                    "early_mean": round(float(np.mean(early)), 4),
                    "late_mean": round(float(np.mean(late)), 4),
                }
            )
        std = float(np.std(rates))
        if std >= 0.04:
            anomalies.append(
                {
                    "type": "volatility",
                    "kind": "潜在风险",
                    "message": "良率波动较大（标准差≥0.04，统计规则，不是已验证的机器学习预测）",
                    "std": round(std, 4),
                }
            )
    return {
        "anomalies": anomalies,
        "consecutive_drops": max_run,
        "message": "已完成统计趋势检查" if anomalies else "未发现达到阈值的统计趋势异常",
        "method": "statistical_rule",
    }


def previous_window(start_time: str | None, end_time: str | None) -> tuple[str | None, str | None]:
    start = parse_utc(start_time)
    end = parse_utc(end_time)
    if not start or not end or end <= start:
        return None, None
    delta = end - start
    return (start - delta).strftime("%Y-%m-%dT%H:%M:%SZ"), start.strftime("%Y-%m-%dT%H:%M:%SZ")


CPK_MIN_SAMPLES = 30
GROUP_MIN_SAMPLES = 5
NEAR_LIMIT_RATIO = 0.10


def _finite(values: list[Any]) -> list[float]:
    out: list[float] = []
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if np.isfinite(number):
            out.append(number)
    return out


def _force_points(rec: dict[str, Any]) -> list[float]:
    from app.core.providers.normalize import parse_force_values, to_float

    if rec.get("force_values"):
        values = [v for v in rec["force_values"] if v is not None]
        return [float(v) for v in values if np.isfinite(float(v))]
    raw = rec.get("force")
    if raw is None:
        raw = rec.get("measurement") or rec.get("value")
    parsed = parse_force_values(raw)
    if parsed:
        return parsed
    number = to_float(raw)
    return [number] if number is not None else []


def measurement_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """仅保留带实际测量值的记录，不编造缺失力值。一次检验若含多次测量则展开为多个点。"""
    rows = []
    for rec in records:
        values = _force_points(rec)
        if not values:
            continue
        ts = parse_utc(rec.get("inspect_time") or rec.get("check_time"))
        # 未知官方 testType 时按检验项目分组，避免把 WP/BS 等不同量程混在一起
        label = rec.get("check_item") or rec.get("test_type_label") or "未标注项目"
        if rec.get("test_type_label") and rec.get("test_type") is not None:
            label = f"{rec.get('test_type_label')}（{rec.get('check_item') or rec.get('test_type_label')}）"
            if rec.get("check_item"):
                label = str(rec.get("check_item"))
        lsl = rec.get("min_ok_value")
        if lsl is None:
            lsl = rec.get("pass_force")
        for value in values:
            rows.append(
                {
                    "value": float(value),
                    "time": ts,
                    "period": to_shanghai_iso(ts) if ts else None,
                    "test_type": rec.get("test_type"),
                    "test_type_label": label,
                    "machine_name": rec.get("machine_name") or "未标注",
                    "part_model": rec.get("part_model") or "未标注",
                    "batch_no": rec.get("batch_no") or rec.get("material_lot") or "未标注",
                    "min_ok_value": lsl,
                    "max_ok_value": rec.get("max_ok_value"),
                    "passed": rec.get("passed"),
                }
            )
    return rows


def _linear_slope(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    x = np.array(xs, dtype=float)
    y = np.array(ys, dtype=float)
    if np.allclose(x, x[0]):
        return None
    coef = np.polyfit(x, y, 1)
    return float(coef[0])


def _iqr_outliers(values: list[float]) -> list[float]:
    if len(values) < 5:
        return []
    arr = np.array(values, dtype=float)
    q1, q3 = np.percentile(arr, 25), np.percentile(arr, 75)
    iqr = q3 - q1
    if iqr <= 0:
        return []
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return [float(v) for v in arr if v < lo or v > hi]


def _capability(values: list[float], lsl: float | None, usl: float | None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "available": False,
        "reason": "暂无法判断",
        "cpk": None,
        "cpl": None,
        "cpu": None,
        "mean": None,
        "std": None,
        "n": len(values),
        "lsl": lsl,
        "usl": usl,
    }
    if len(values) < CPK_MIN_SAMPLES:
        result["reason"] = f"样本量 {len(values)} 未达到计算过程能力的最低要求（{CPK_MIN_SAMPLES}）"
        return result
    if lsl is None and usl is None:
        result["reason"] = "缺少已核实的规格上下限，不能计算过程能力，未编造规格"
        return result
    arr = np.array(values, dtype=float)
    std = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
    mean = float(np.mean(arr))
    result["mean"] = round(mean, 2)
    result["std"] = round(std, 2)
    if std <= 1e-9:
        result["reason"] = "测量值几乎没有波动，标准差过小，过程能力暂无法判断"
        return result
    cpl = ((mean - float(lsl)) / (3 * std)) if lsl is not None else None
    cpu = ((float(usl) - mean) / (3 * std)) if usl is not None else None
    cpk_candidates = [c for c in (cpl, cpu) if c is not None]
    cpk = min(cpk_candidates) if cpk_candidates else None
    result.update(
        {
            "available": cpk is not None,
            "reason": "已按单侧或双侧规格计算过程能力（统计估算，非正式工厂 Cpk 报告）" if cpk is not None else "暂无法判断",
            "cpl": None if cpl is None else round(cpl, 2),
            "cpu": None if cpu is None else round(cpu, 2),
            "cpk": None if cpk is None else round(cpk, 2),
        }
    )
    return result


def _dominant_limit(rows: list[dict[str, Any]], field: str) -> float | None:
    counts: dict[float, int] = defaultdict(int)
    for row in rows:
        value = row.get(field)
        try:
            if value is None:
                continue
            counts[float(value)] += 1
        except (TypeError, ValueError):
            continue
    if not counts:
        return None
    # 只在同一规格占多数时采用，避免把不同规格混成一条限
    value, n = max(counts.items(), key=lambda kv: kv[1])
    if n < max(5, int(0.6 * len(rows))):
        return None
    return value


def _row_spec_pair(row: dict[str, Any]) -> tuple[float | None, float | None]:
    def _f(v: Any) -> float | None:
        try:
            return None if v is None else float(v)
        except (TypeError, ValueError):
            return None

    return _f(row.get("min_ok_value")), _f(row.get("max_ok_value"))


def _distinct_specs(rows: list[dict[str, Any]]) -> dict[tuple[float | None, float | None], list[dict[str, Any]]]:
    buckets: dict[tuple[float | None, float | None], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        spec = _row_spec_pair(row)
        if spec != (None, None):
            buckets[spec].append(row)
    return buckets


def _series_analysis(label: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    rows = sorted(rows, key=lambda r: r["time"] or datetime.min.replace(tzinfo=timezone.utc))
    values = [r["value"] for r in rows]
    arr = np.array(values, dtype=float)
    mean = float(np.mean(arr))
    std = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
    spec_buckets = _distinct_specs(rows)
    mixed_specs = len(spec_buckets) > 1
    if mixed_specs:
        # 多规格混合时，不拼凑半边规格（例如只取到某型号上限却丢了下限）
        lsl, usl = None, None
    else:
        lsl = _dominant_limit(rows, "min_ok_value")
        usl = _dominant_limit(rows, "max_ok_value")
    findings: list[dict[str, Any]] = []
    timed = [r for r in rows if r.get("time") is not None]
    slope = None
    if len(timed) >= 4:
        t0 = timed[0]["time"].timestamp()
        xs = [(r["time"].timestamp() - t0) / 3600.0 for r in timed]
        slope = _linear_slope(xs, [r["value"] for r in timed])
        if slope is not None and slope < -1e-6 and abs(slope) >= max(0.02 * abs(mean) if mean else 0.01, 0.01):
            findings.append(
                {
                    "type": "measurement_drop",
                    "kind": "潜在风险",
                    "title": f"{label}测量值呈下降趋势",
                    "message": f"{label}测量值随时间下降，斜率约 {slope:.3f} / 小时（统计拟合，不是机器学习预测）",
                    "slope_per_hour": round(slope, 3),
                }
            )
    mid = max(1, len(values) // 2)
    early, late = values[:mid], values[mid:]
    if len(early) >= 5 and len(late) >= 5:
        early_mean, late_mean = float(np.mean(early)), float(np.mean(late))
        early_std, late_std = float(np.std(early, ddof=1)), float(np.std(late, ddof=1))
        if early_mean and (early_mean - late_mean) >= max(0.03 * abs(early_mean), 0.05 * (early_std or 1)):
            findings.append(
                {
                    "type": "distribution_shift",
                    "kind": "潜在风险",
                    "title": f"{label}近期分布相对前期下移",
                    "message": f"{label}后期均值 {late_mean:.2f}，前期均值 {early_mean:.2f}（样本对半对比，非正式变点检验）",
                    "early_mean": round(early_mean, 2),
                    "late_mean": round(late_mean, 2),
                }
            )
        if early_std > 1e-9 and late_std >= early_std * 1.5 and late_std - early_std >= 0.02 * abs(mean if mean else 1):
            findings.append(
                {
                    "type": "volatility_increase",
                    "kind": "潜在风险",
                    "title": f"{label}测量值波动增大",
                    "message": f"{label}后期标准差 {late_std:.2f}，前期 {early_std:.2f}",
                    "early_std": round(early_std, 2),
                    "late_std": round(late_std, 2),
                }
            )
    outliers = _iqr_outliers(values)
    if outliers:
        findings.append(
            {
                "type": "outlier",
                "kind": "潜在风险",
                "title": f"{label}存在离群测量值",
                "message": f"{label}按四分位距识别到 {len(outliers)} 个离群值，范围 {min(outliers):.2f} ~ {max(outliers):.2f}",
                "count": len(outliers),
                "min": round(min(outliers), 2),
                "max": round(max(outliers), 2),
            }
        )

    margin = None
    near_limit_share = None
    spec_note = ""
    if lsl is not None:
        margin = mean - float(lsl)
        threshold = float(lsl) * (1 + NEAR_LIMIT_RATIO) if float(lsl) > 0 else float(lsl) + NEAR_LIMIT_RATIO
        near = sum(1 for v in values if v <= threshold)
        near_limit_share = near / len(values)
        if margin <= max(0.15 * abs(float(lsl)) if lsl else 0, 3 * (std or 0)):
            findings.append(
                {
                    "type": "near_spec_limit",
                    "kind": "潜在风险",
                    "title": f"{label}均值接近规格下限",
                    "message": f"{label}均值 {mean:.2f}，规格下限 {lsl:.2f}，裕量 {margin:.2f}",
                    "mean": round(mean, 2),
                    "lsl": round(float(lsl), 2),
                    "margin": round(margin, 2),
                }
            )
        if near_limit_share >= 0.1:
            findings.append(
                {
                    "type": "near_spec_limit_share",
                    "kind": "潜在风险",
                    "title": f"{label}较多测量值靠近规格下限",
                    "message": f"{label}约 {round(near_limit_share * 100, 1)}% 的测量值进入规格下限上浮 10% 的靠近区",
                    "share": round(near_limit_share, 4),
                }
            )
    elif mixed_specs:
        # 多规格混合：按每条样本各自的规格下限逐条统计近限占比，绝不跨型号套用同一条下限
        with_lsl = [(r["value"], _row_spec_pair(r)[0]) for r in rows if _row_spec_pair(r)[0] is not None]
        if with_lsl:
            near = sum(
                1
                for v, rl in with_lsl
                if v <= (rl * (1 + NEAR_LIMIT_RATIO) if rl > 0 else rl + NEAR_LIMIT_RATIO)
            )
            near_limit_share = near / len(with_lsl)
            spec_note = f"含 {len(spec_buckets)} 组不同产品规格，已按各型号各自规格逐条校验"
            if near_limit_share >= 0.1:
                findings.append(
                    {
                        "type": "near_spec_limit_share",
                        "kind": "潜在风险",
                        "title": f"{label}较多测量值靠近各自规格下限",
                        "message": f"{label}（{spec_note}）约 {round(near_limit_share * 100, 1)}% 的样本落入对应规格下限上浮 10% 靠近区",
                        "share": round(near_limit_share, 4),
                    }
                )
    else:
        findings.append(
            {
                "type": "spec_unavailable",
                "kind": "暂无法判断",
                "title": f"{label}规格下限暂无法判断",
                "message": f"{label}记录未带来已核实的规格下限，不能判断是否逼近规格，未编造限值",
            }
        )

    if mixed_specs:
        # 仅在最大同规格子组上估算 Cpk，避免不同型号/规格混算
        dom_spec, dom_rows = max(spec_buckets.items(), key=lambda kv: len(kv[1]))
        dom_models = sorted({str(r.get("part_model") or "") for r in dom_rows if r.get("part_model") and r.get("part_model") != "未标注"})
        dom_tag = "、".join(dom_models[:2]) if dom_models else f"规格 {dom_spec[0]}~{dom_spec[1]}"
        capability = _capability([r["value"] for r in dom_rows], dom_spec[0], dom_spec[1])
        capability["subgroup"] = dom_tag
        if capability.get("available"):
            capability["reason"] = f"已按主力单一规格子组（{dom_tag}，n={len(dom_rows)}）估算过程能力，未混算不同规格型号"
        else:
            capability["reason"] = f"该检验项目包含 {len(spec_buckets)} 组不同规格型号，主力单一规格子组（{dom_tag}）样本量 {len(dom_rows)} 不足，不能混规格估算总 Cpk"
    else:
        capability = _capability(values, lsl, usl)

    if capability.get("available") and capability.get("cpk") is not None and capability["cpk"] < 1.0:
        sub_txt = f"（{capability['subgroup']}）" if capability.get("subgroup") else ""
        findings.append(
            {
                "type": "low_cpk",
                "kind": "潜在风险",
                "title": f"{label}{sub_txt}过程能力偏低",
                "message": f"{label}{sub_txt}估算 Cpk={capability['cpk']:.2f}（统计估算，非正式工厂报告）",
                "cpk": capability["cpk"],
            }
        )
    elif not capability.get("available"):
        findings.append(
            {
                "type": "cpk_unavailable",
                "kind": "暂无法判断",
                "title": f"{label}过程能力暂无法判断",
                "message": capability.get("reason") or "暂无法判断",
            }
        )

    def _group(field: str) -> list[dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            buckets[str(row.get(field) or "未标注")].append(row)
        groups = []
        for name, item_rows in buckets.items():
            vals = [r["value"] for r in item_rows]
            if name == "未标注" and len(vals) == len(rows):
                continue
            spec_set = {_row_spec_pair(r) for r in item_rows if _row_spec_pair(r) != (None, None)}
            groups.append(
                {
                    "name": name,
                    "n": len(vals),
                    "mean": round(float(np.mean(vals)), 2),
                    "std": round(float(np.std(vals, ddof=1)), 2) if len(vals) > 1 else 0.0,
                    "min": round(min(vals), 2),
                    "max": round(max(vals), 2),
                    "spec_key": sorted(spec_set)[0] if len(spec_set) == 1 else None,
                }
            )
        groups.sort(key=lambda g: g["mean"])
        usable = [g for g in groups if g["n"] >= GROUP_MIN_SAMPLES]
        if len(usable) >= 2:
            if field == "part_model" and mixed_specs:
                # 不同产品型号规格不同时，只在同规格型号之间比较均值，避免把 2835 与 5050 的规格差异误判为异常
                same_spec_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
                by_spec: dict[Any, list[dict[str, Any]]] = defaultdict(list)
                for g in usable:
                    if g.get("spec_key") is not None:
                        by_spec[g["spec_key"]].append(g)
                for spec_groups in by_spec.values():
                    if len(spec_groups) >= 2:
                        spec_groups.sort(key=lambda g: g["mean"])
                        same_spec_pairs.append((spec_groups[0], spec_groups[-1]))
                if same_spec_pairs:
                    low, high = max(same_spec_pairs, key=lambda pair: pair[1]["mean"] - pair[0]["mean"])
                    gap = high["mean"] - low["mean"]
                    if gap >= max(0.05 * abs(mean) if mean else 0.01, (std or 0) * 0.5):
                        findings.append(
                            {
                                "type": "part_model_difference",
                                "kind": "潜在风险",
                                "title": f"{label}同规格不同产品测量值存在差异",
                                "message": f"{label}同规格对比：{low['name']} 均值 {low['mean']:.2f}，{high['name']} 均值 {high['mean']:.2f}，相差 {gap:.2f}",
                                "low": low,
                                "high": high,
                            }
                        )
            else:
                low, high = usable[0], usable[-1]
                gap = high["mean"] - low["mean"]
                if gap >= max(0.05 * abs(mean) if mean else 0.01, (std or 0) * 0.5):
                    findings.append(
                        {
                            "type": f"{field}_difference",
                            "kind": "潜在风险",
                            "title": f"{label}不同{'设备' if field == 'machine_name' else '产品'}测量值存在差异",
                            "message": f"{label} {low['name']} 均值 {low['mean']:.2f}，{high['name']} 均值 {high['mean']:.2f}，相差 {gap:.2f}",
                            "low": low,
                            "high": high,
                        }
                    )
        # 去掉内部 spec_key
        return [{k: v for k, v in g.items() if k != "spec_key"} for g in groups]

    equipment_groups = _group("machine_name")
    product_groups = _group("part_model")
    if not any(g["name"] != "未标注" for g in equipment_groups):
        findings.append(
            {
                "type": "equipment_unavailable",
                "kind": "暂无法判断",
                "title": f"{label}设备差异暂无法判断",
                "message": f"{label}缺少可用的设备字段，不能开展设备对比",
            }
        )
    if not any(g["name"] != "未标注" for g in product_groups):
        findings.append(
            {
                "type": "product_unavailable",
                "kind": "暂无法判断",
                "title": f"{label}产品差异暂无法判断",
                "message": f"{label}缺少可用的产品型号字段，不能开展产品对比",
            }
        )

    for item in findings:
        item.setdefault("label", label)
        item.setdefault("object", label)
        item.setdefault("check_item", label)
        item.setdefault("source", "measurement_signal")

    hist_counts, hist_edges = np.histogram(arr, bins=min(12, max(5, int(np.sqrt(len(arr))))))
    histogram = [
        {"from": round(float(hist_edges[i]), 2), "to": round(float(hist_edges[i + 1]), 2), "qty": int(hist_counts[i])}
        for i in range(len(hist_counts))
    ]
    trend = []
    for row in (timed[-80:] if timed else rows[-80:]):
        trend.append(
            {
                "period": row.get("period"),
                "value": round(row["value"], 2),
                "lsl": lsl,
                "usl": usl,
            }
        )
    return {
        "label": label,
        "n": len(values),
        "mean": round(mean, 2),
        "std": round(std, 2),
        "min": round(float(np.min(arr)), 2),
        "max": round(float(np.max(arr)), 2),
        "p10": round(float(np.percentile(arr, 10)), 2),
        "p50": round(float(np.percentile(arr, 50)), 2),
        "p90": round(float(np.percentile(arr, 90)), 2),
        "lsl": None if lsl is None else round(float(lsl), 2),
        "usl": None if usl is None else round(float(usl), 2),
        "mixed_specs": mixed_specs,
        "spec_note": spec_note,
        "margin_to_lsl": None if margin is None else round(margin, 2),
        "near_limit_share": None if near_limit_share is None else round(near_limit_share, 4),
        "slope_per_hour": None if slope is None else round(slope, 3),
        "capability": capability,
        "findings": findings,
        "equipment": equipment_groups[:15],
        "products": product_groups[:15],
        "histogram": histogram,
        "trend": trend,
        "spc": {
            "cl": round(mean, 2),
            "lcl": round(mean - 3 * std, 2) if std else None,
            "ucl": round(mean + 3 * std, 2) if std else None,
            "method": "单值均值±3倍样本标准差（数据驱动对照，非正式工厂 SPC 控制限）",
            "points": trend,
        },
    }


def analyze_measurements(records: list[dict[str, Any]]) -> dict[str, Any]:
    """在合格率之外分析测量值过程波动、偏移与裕量。缺字段时明确暂无法判断。"""
    rows = measurement_records(records)
    if not rows:
        return {
            "available": False,
            "status": "暂无法判断",
            "message": "当前样本没有可用的连续测量值，不能开展过程波动、偏移或裕量分析，未编造数据。",
            "series": [],
            "findings": [
                {
                    "type": "measurement_unavailable",
                    "kind": "暂无法判断",
                    "title": "过程波动暂无法判断",
                    "message": "缺少实际测量值字段",
                }
            ],
            "charts": [],
        }
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row.get("test_type_label") or "未标注项目")].append(row)
    series = [_series_analysis(label, items) for label, items in groups.items() if len(items) >= 3]
    if not series:
        return {
            "available": False,
            "status": "暂无法判断",
            "message": f"虽有 {len(rows)} 条测量值，但各检验项目样本量不足，过程分析暂无法判断。",
            "series": [],
            "findings": [
                {
                    "type": "measurement_sparse",
                    "kind": "暂无法判断",
                    "title": "过程分析样本量不足",
                    "message": "各检验项目不足 3 条，不能判断趋势或波动",
                }
            ],
            "charts": [],
        }
    findings = [f for s in series for f in s["findings"]]
    charts = []
    for item in series:
        if item.get("trend"):
            charts.append({"type": "measurement_trend", "title": f"{item['label']}测量值趋势", "series_label": item["label"], "points": item["trend"], "lsl": item["lsl"], "usl": item["usl"]})
        if item.get("histogram"):
            charts.append({"type": "measurement_distribution", "title": f"{item['label']}测量值分布", "series_label": item["label"], "bins": item["histogram"], "lsl": item["lsl"], "usl": item["usl"]})
        if item.get("lsl") is not None or item.get("usl") is not None:
            charts.append(
                {
                    "type": "spec_comparison",
                    "title": f"{item['label']}与规格限对比",
                    "series_label": item["label"],
                    "mean": item["mean"],
                    "p10": item["p10"],
                    "p50": item["p50"],
                    "p90": item["p90"],
                    "lsl": item["lsl"],
                    "usl": item["usl"],
                }
            )
        if len(item.get("equipment") or []) >= 2:
            charts.append({"type": "equipment_measurement", "title": f"{item['label']}设备测量值对比", "series_label": item["label"], "groups": item["equipment"]})
        if len(item.get("products") or []) >= 2:
            charts.append({"type": "product_measurement", "title": f"{item['label']}产品测量值对比", "series_label": item["label"], "groups": item["products"]})
        if item.get("spc") and item["spc"].get("points"):
            charts.append({"type": "spc", "title": f"{item['label']}单值对照图", "series_label": item["label"], **item["spc"]})
    risk_findings = [f for f in findings if f.get("kind") != "暂无法判断"]
    status = "已完成测量值过程分析"
    if risk_findings:
        status = "已在合格样本中识别到过程波动、偏移或裕量方面的潜在风险"
    elif any(f.get("kind") == "暂无法判断" for f in findings):
        status = "已完成部分过程分析，部分指标因字段或样本量不足暂无法判断"
    return {
        "available": True,
        "status": status,
        "message": status,
        "measured_qty": len(rows),
        "series": series,
        "findings": findings,
        "charts": charts,
        "disclaimer": "以上为基于实际测量值的统计分析，不是已验证的机器学习预测，也不得当作完整生产良率结论。",
    }
