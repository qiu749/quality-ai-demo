from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.envelope import fail, ok
from app.constants import COPILOT_DISCLAIMER
from app.db import copilot as store

router = APIRouter(tags=["risks"])


class RiskUpdate(BaseModel):
    status: str


@router.get("/risk-events/overview")
def risk_overview():
    return ok(store.risk_overview(), disclaimer=COPILOT_DISCLAIMER)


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
):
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
        data["overview"] = store.risk_overview()
        return ok(data, disclaimer=COPILOT_DISCLAIMER)
    return ok({"records": data, "overview": store.risk_overview()}, disclaimer=COPILOT_DISCLAIMER)


@router.get("/risk-events/{risk_id}")
def risk_detail(risk_id: str):
    item = store.get_risk_event(risk_id)
    if not item:
        return fail("风险事件不存在", status_code=404)
    return ok(item, disclaimer=COPILOT_DISCLAIMER)


@router.patch("/risk-events/{risk_id}")
def risk_patch(risk_id: str, req: RiskUpdate):
    if not store.get_risk_event(risk_id):
        return fail("风险事件不存在", status_code=404)
    item = store.update_risk_status(risk_id, req.status)
    return ok(item, message="已更新风险状态", disclaimer=COPILOT_DISCLAIMER)
