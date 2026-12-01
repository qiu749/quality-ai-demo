from fastapi import APIRouter
from pydantic import BaseModel

from app.api.envelope import fail, ok
from app.core.agent.graph import run_agent
from app.core.evidence import collect_evidence
from app.core.providers.base import get_provider
from app.core.knowledge.search import search_knowledge
from app.core.rules.engine import match_rules
from app.db.predictions import get_prediction

router = APIRouter(tags=["agent"])


class DiagnoseRequest(BaseModel):
    prediction_id: int


@router.post("/agent/diagnose")
def diagnose(req: DiagnoseRequest):
    row = get_prediction(req.prediction_id, include_shap=True)
    if not row:
        return fail("预测不存在", status_code=404)
    provider = get_provider()
    source_record = provider.get_pull_force(row.get("id") or row.get("source_record_id") or "") or row
    evidence = collect_evidence(provider, source_record)
    result = run_agent(row["scenario"], row, evidence=evidence)
    return ok(result, message="诊断完成" if not result.get("degraded") else result.get("degrade_reason") or "已降级")


@router.get("/rules")
def rules(scenario: str = "pull_force"):
    matched = match_rules(scenario, {})
    return ok({"disclaimer": matched["disclaimer"], "rule_count": matched["rule_count"], "hits": []})
