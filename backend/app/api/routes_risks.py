from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api.envelope import fail, ok
from app.constants import COPILOT_DISCLAIMER, SCENARIO_LED, SCENARIO_SMT, normalize_scenario
from app.core.auth import (
    PERM_RISK_READ,
    PERM_RISK_WRITE,
    AuthUser,
    ensure_scenario_access,
    record_audit,
    require_perm,
)
from app.db import copilot as store

router = APIRouter(tags=["risks"])
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DASHBOARD_MIN_DAY = date(1970, 1, 1)
_DASHBOARD_MAX_DAY = date(2100, 12, 31)
_DASHBOARD_SCENARIOS = frozenset({SCENARIO_LED, SCENARIO_SMT})


class RiskUpdate(BaseModel):
    status: str


@router.get("/risk-events/overview")
def risk_overview(_user: AuthUser = Depends(require_perm(PERM_RISK_READ))):
    return ok(store.risk_overview(), disclaimer=COPILOT_DISCLAIMER)


@router.get("/risk-events/dashboard")
def risk_dashboard(
    scenario: str = Query(default=SCENARIO_LED),
    day: str | None = Query(default=None),
    priority_limit: int = Query(default=8, ge=1, le=50),
    day_limit: int = Query(default=20, ge=1, le=100),
    user: AuthUser = Depends(require_perm(PERM_RISK_READ)),
):
    norm_scenario = normalize_scenario(scenario, default="")
    if norm_scenario not in _DASHBOARD_SCENARIOS:
        return fail("scenario 仅支持 led 或 smt", status_code=400)
    ensure_scenario_access(user, norm_scenario)

    clean_day: str | None = None
    if day is not None and day.strip():
        clean_day = day.strip()
        if not _DAY_RE.match(clean_day):
            return fail("day 参数格式须为 YYYY-MM-DD", status_code=400)
        try:
            parsed_day = date.fromisoformat(clean_day)
        except ValueError:
            return fail("day 参数不是有效日期", status_code=400)
        if parsed_day < _DASHBOARD_MIN_DAY or parsed_day > _DASHBOARD_MAX_DAY:
            return fail("day 参数超出支持范围（1970-01-01 至 2100-12-31）", status_code=400)

    data = store.risk_dashboard(
        norm_scenario,
        day=clean_day,
        priority_limit=priority_limit,
        day_limit=day_limit,
    )
    return ok(data, disclaimer=COPILOT_DISCLAIMER)


@router.get("/risk-events")
def risk_events(
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    scenario: str | None = Query(default=None),
    source: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = 100,
    page: int | None = Query(default=None),
    page_size: int = 20,
    user: AuthUser = Depends(require_perm(PERM_RISK_READ)),
):
    if scenario:
        ensure_scenario_access(user, scenario)
    data = store.list_risk_events(
        status=status,
        limit=limit,
        severity=severity,
        scenario=scenario,
        evidence_source=source,
        keyword=q,
        page=page,
        page_size=page_size,
    )
    if isinstance(data, dict):
        if user.auth_enabled and not user.is_admin:
            data["records"] = [r for r in data.get("records", []) if user.can_access_scenario(r.get("scenario"))]
        data["overview"] = store.risk_overview()
        return ok(data, disclaimer=COPILOT_DISCLAIMER)
    if user.auth_enabled and not user.is_admin:
        data = [r for r in data if user.can_access_scenario(r.get("scenario"))]
    return ok({"records": data, "overview": store.risk_overview()}, disclaimer=COPILOT_DISCLAIMER)


@router.get("/risk-events/{risk_id}")
def risk_detail(risk_id: str, user: AuthUser = Depends(require_perm(PERM_RISK_READ))):
    item = store.get_risk_event(risk_id)
    if not item:
        return fail("风险事件不存在", status_code=404)
    ensure_scenario_access(user, item.get("scenario"))
    return ok(item, disclaimer=COPILOT_DISCLAIMER)


@router.patch("/risk-events/{risk_id}")
def risk_patch(
    risk_id: str,
    req: RiskUpdate,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_RISK_WRITE)),
):
    existing = store.get_risk_event(risk_id)
    if not existing:
        return fail("风险事件不存在", status_code=404)
    ensure_scenario_access(user, existing.get("scenario"))
    item = store.update_risk_status(risk_id, req.status, updated_by=user.username if user.auth_enabled else None)
    if user.auth_enabled:
        record_audit(
            user,
            action="risk.update_status",
            resource_type="risk_event",
            resource_id=risk_id,
            detail={"from": existing.get("status"), "to": req.status},
            request=request,
        )
    return ok(item, message="已更新风险状态", disclaimer=COPILOT_DISCLAIMER)
