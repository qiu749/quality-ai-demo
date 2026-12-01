from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.envelope import fail, ok
from app.config import get_settings
from app.core.evidence import collect_evidence
from app.core.providers.base import get_provider

router = APIRouter(tags=["evidence"])


@router.get("/evidence")
def evidence(
    barcode: str | None = None,
    wo_no: str | None = None,
    record_id: str | None = Query(None, description="拉力检测记录 id"),
):
    settings = get_settings()
    provider = get_provider(settings)
    record = None
    if record_id:
        record = provider.get_pull_force(record_id)
        if record is None and settings.is_real:
            page = provider.list_pull_force(current=1, size=100, barcode=barcode, wo_no=wo_no)
            if not page.connected:
                return fail(page.message, status_code=503, gaps=page.gaps)
            record = next((r for r in page.records if str(r.get("id")) == str(record_id)), None)
        if record is None:
            return fail("未找到对应检测记录", status_code=404)
    else:
        if not barcode and not wo_no:
            return fail("请提供 barcode、wo_no 或 record_id", status_code=400)
        record = {"barcode": barcode, "wo_no": wo_no}
        if barcode:
            page = provider.list_pull_force(barcode=barcode, current=1, size=1)
            if not page.connected:
                return fail(page.message, status_code=503, gaps=page.gaps)
            if page.records:
                record = page.records[0]
                if wo_no:
                    record["wo_no"] = record.get("wo_no") or wo_no
    data = collect_evidence(provider, record)
    if settings.is_real and data.get("tracking") and data["tracking"].get("connected") is False and data.get("spc") and data["spc"].get("connected") is False:
        # 全部失败时给出 503，但若仅部分失败仍 200 并列出缺口
        if not data["tracking"]["steps"] and not data["spc"]["records"] and not data["powder"].get("matched"):
            return fail(
                "真实证据接口未接入或当前不可达",
                status_code=503,
                gaps=data.get("gaps"),
                data=data,
            )
    return ok(data, message="对照证据（非独立预测，非色温模型）", gaps=data.get("gaps"))
