"""把回归预测对照规格，得到预计规格内 / 接近边界 / 预计超限。"""

from __future__ import annotations

from typing import Any

from app.constants import STATUS_IN_SPEC, STATUS_NEAR_LIMIT, STATUS_OVER_LIMIT


def classify_force_status(
    predicted: float | None,
    min_ok: float | None,
    max_ok: float | None,
    safe_point: float | None = None,
    pass_force: float | None = None,
) -> dict[str, Any]:
    if predicted is None:
        return {"status": None, "side": None, "margin": None, "reason": "无预测值"}

    lower = min_ok
    upper = max_ok
    # passForce 通常是下限对照，不替代标准上下限，但在缺少 min 时作为下限
    if lower is None and pass_force is not None:
        lower = pass_force

    if lower is None and upper is None:
        return {"status": None, "side": None, "margin": None, "reason": "无规格上下限"}

    if lower is not None and predicted < lower:
        return {
            "status": STATUS_OVER_LIMIT,
            "side": "low",
            "margin": predicted - lower,
            "reason": f"预测 {predicted:.3f} 低于下限 {lower}",
        }
    if upper is not None and predicted > upper:
        return {
            "status": STATUS_OVER_LIMIT,
            "side": "high",
            "margin": upper - predicted,
            "reason": f"预测 {predicted:.3f} 高于上限 {upper}",
        }

    # 接近边界：进入安全点之外，或进入规格宽度的 10% 边缘
    width = None
    if lower is not None and upper is not None:
        width = max(upper - lower, 1e-6)
    near_low = False
    near_high = False
    if lower is not None:
        band = width * 0.10 if width is not None else abs(lower) * 0.08
        threshold = lower + band
        if safe_point is not None and lower < safe_point < (upper or safe_point + 1):
            threshold = max(threshold, safe_point)
        near_low = predicted <= threshold
    if upper is not None:
        band = width * 0.10 if width is not None else abs(upper) * 0.08
        near_high = predicted >= upper - band

    if near_low:
        return {
            "status": STATUS_NEAR_LIMIT,
            "side": "low",
            "margin": None if lower is None else predicted - lower,
            "reason": "预测位于规格下限附近",
        }
    if near_high:
        return {
            "status": STATUS_NEAR_LIMIT,
            "side": "high",
            "margin": None if upper is None else upper - predicted,
            "reason": "预测位于规格上限附近",
        }
    return {
        "status": STATUS_IN_SPEC,
        "side": "in",
        "margin": None,
        "reason": "预测位于规格范围内",
    }
