from fastapi.testclient import TestClient

from app.main import app


def test_health_and_scenarios(prepared_env):
    client = TestClient(app)
    h = client.get("/api/health")
    assert h.status_code == 200
    body = h.json()
    assert body["ok"] is True
    assert body["data_source"] == "mock"
    assert body["data_source_label"] == "模拟 MOM"
    assert body["data"]["models"]["pull_force"]["trained"] is True
    assert "smt" not in body["data"]["models"]
    sc = client.get("/api/scenarios").json()
    names = [s["name"] for s in sc["data"]["scenarios"]]
    ids = [s["id"] for s in sc["data"]["scenarios"]]
    assert any("拉力" in n for n in names)
    assert "smt" in ids and "led" in ids


def test_predict_shap_agent_evidence_pipeline(prepared_env):
    client = TestClient(app)
    samples = client.get("/api/samples", params={"scenario": "pull_force", "size": 3})
    assert samples.status_code == 200
    ids = [r["id"] for r in samples.json()["data"]["records"]]
    pred = client.post("/api/predict", json={"scenario": "pull_force", "ids": ids})
    assert pred.status_code == 200
    records = pred.json()["data"]["records"]
    assert records
    assert records[0]["source"] == "mock"
    pid = records[0]["prediction_id"]
    shap = client.get(f"/api/predictions/{pid}/shap")
    assert shap.status_code == 200
    assert shap.json()["data"]["shap"]["top"]
    detail = client.get(f"/api/predictions/{pid}")
    ev = detail.json()["data"]["evidence"]
    assert ev["tracking"]["steps"]
    assert "powder" in ev
    assert ev["spc"]["records"] is not None
    ev2 = client.get("/api/evidence", params={"record_id": records[0]["id"]})
    assert ev2.status_code == 200
    diag = client.post("/api/agent/diagnose", json={"prediction_id": pid})
    assert diag.status_code == 200
    agent = diag.json()["data"]
    assert agent["diagnosis"]
    assert agent["degraded"] is True
    assert "DEMO" in (agent["rules"]["disclaimer"] or "")
    assert "色温" in agent["diagnosis"] or "BIN" in agent["diagnosis"]
    assert agent.get("knowledge")
    assert all(k.get("chunk_id") and k.get("snippet") is not None for k in agent["knowledge"])


def test_unknown_color_temp_still_rejected(prepared_env):
    client = TestClient(app)
    r3 = client.post("/api/predict", json={"scenario": "color_temp"})
    assert r3.status_code == 400
    r1 = client.get("/api/samples", params={"scenario": "color_temp"})
    assert r1.status_code == 400
