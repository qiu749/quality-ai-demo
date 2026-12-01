#!/usr/bin/env python3
"""Verify overview and two Agent paths. No secrets, barcodes, or raw JWT."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8000/api"
OUT = Path(__file__).resolve().parents[1] / "docs" / "workbench-live-verify.json"


def req(method: str, path: str, body=None, timeout=180):
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(
            urllib.request.Request(BASE + path, data=data, method=method, headers=headers),
            timeout=timeout,
        ) as resp:
            raw = resp.read()
            elapsed = time.perf_counter() - started
            return resp.status, json.loads(raw.decode("utf-8")), elapsed, None
    except urllib.error.HTTPError as exc:
        elapsed = time.perf_counter() - started
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {"ok": False, "message": f"HTTP {exc.code}"}
        return exc.code, payload, elapsed, exc.__class__.__name__
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - started
        return 0, {"ok": False, "message": exc.__class__.__name__}, elapsed, exc.__class__.__name__


def slim_analysis(data: dict) -> dict:
    report = data.get("report") or {}
    conclusion = report.get("conclusion") or {}
    coverage = report.get("coverage") or data.get("coverage") or {}
    metrics = report.get("metrics") or {}
    risks = report.get("risks") or data.get("risks") or []
    return {
        "analysis_id": data.get("analysis_id"),
        "status_ok": True,
        "task": data.get("task"),
        "tool_names": data.get("tool_names"),
        "steps": data.get("steps"),
        "source": data.get("source") or data.get("scene_data_source"),
        "source_label": data.get("source_label") or data.get("scene_data_source_label"),
        "coverage_class": coverage.get("class"),
        "coverage_label": coverage.get("label"),
        "coverage_summary": coverage.get("summary"),
        "sample_qty": metrics.get("inspected_qty"),
        "pass_rate": metrics.get("inspection_pass_rate"),
        "pass_rate_label": metrics.get("inspection_pass_rate_label"),
        "risk_kinds": [r.get("kind") for r in risks],
        "risk_titles": [r.get("title") for r in risks][:8],
        "has_measurement_tool": "analyze_measurement_process" in (data.get("tool_names") or []),
        "top_issue": conclusion.get("top_issue"),
        "limitations": conclusion.get("limitations"),
        "chart_types": [c.get("type") for c in (report.get("charts") or [])],
        "cancelled": data.get("cancelled"),
        "says_no_risk": ("无风险" in json.dumps(conclusion, ensure_ascii=False) and "不能" not in json.dumps(conclusion, ensure_ascii=False)),
        "model_note": data.get("model_note"),
    }


def wait_job(job_id: str, timeout=180):
    deadline = time.time() + timeout
    last = None
    elapsed_sum = 0.0
    while time.time() < deadline:
        code, body, elapsed, err = req("GET", f"/agent/jobs/{job_id}", timeout=30)
        elapsed_sum += elapsed
        last = (code, body, elapsed_sum, err)
        status = ((body or {}).get("data") or {}).get("status")
        if status in {"completed", "failed", "cancelled"}:
            return last
        time.sleep(0.8)
    return last


def main():
    report = {"ok": True, "checks": {}}

    code, body, elapsed, err = req("GET", "/health", timeout=20)
    provider = (body.get("data") or {}).get("provider") or {}
    report["checks"]["health"] = {
        "http": code,
        "elapsed_sec": round(elapsed, 3),
        "ok": body.get("ok"),
        "data_source": body.get("data_source"),
        "data_source_label": body.get("data_source_label"),
        "connected": provider.get("connected"),
        "message": provider.get("message") or body.get("message"),
        "error": err,
    }

    t0 = time.perf_counter()
    code, body, elapsed, err = req("GET", "/quality/overview?scenario=led&sample=overview", timeout=120)
    data = body.get("data") or {}
    report["checks"]["overview_led_first"] = {
        "http": code,
        "elapsed_sec": round(elapsed, 3),
        "ok": body.get("ok"),
        "source": data.get("scene_data_source"),
        "source_label": data.get("scene_data_source_label"),
        "qty": (data.get("summary") or {}).get("data", {}).get("qty"),
        "pass_qty": (data.get("summary") or {}).get("data", {}).get("pass_qty"),
        "fail_qty": (data.get("summary") or {}).get("data", {}).get("fail_qty"),
        "yield_rate": (data.get("summary") or {}).get("data", {}).get("yield_rate"),
        "coverage": data.get("coverage"),
        "truncated": data.get("truncated"),
        "sampled": data.get("sampled"),
        "reported_total": data.get("reported_total"),
        "included_time_min_shanghai": data.get("included_time_min_shanghai"),
        "included_time_max_shanghai": data.get("included_time_max_shanghai"),
        "measurement_status": (data.get("measurements") or {}).get("status"),
        "measurement_available": (data.get("measurements") or {}).get("available"),
        "measurement_series": [s.get("label") for s in ((data.get("measurements") or {}).get("series") or [])],
        "cached": body.get("cached"),
        "error": err,
        "wall_sec": round(time.perf_counter() - t0, 3),
    }
    start_time = data.get("start_time")
    end_time = data.get("end_time")

    t1 = time.perf_counter()
    code2, body2, elapsed2, err2 = req(
        "GET",
        f"/quality/overview?scenario=led&sample=overview&start_time={start_time or ''}&end_time={end_time or ''}",
        timeout=30,
    )
    report["checks"]["overview_led_cached"] = {
        "http": code2,
        "elapsed_sec": round(elapsed2, 3),
        "cached": body2.get("cached"),
        "qty": ((body2.get("data") or {}).get("summary") or {}).get("data", {}).get("qty"),
        "error": err2,
        "wall_sec": round(time.perf_counter() - t1, 3),
    }

    code, body, elapsed, err = req("GET", "/quality/overview?scenario=smt&sample=overview", timeout=30)
    data_s = body.get("data") or {}
    report["checks"]["overview_smt"] = {
        "http": code,
        "elapsed_sec": round(elapsed, 3),
        "source": data_s.get("scene_data_source"),
        "source_label": data_s.get("scene_data_source_label"),
        "coverage": data_s.get("coverage"),
        "qty": (data_s.get("summary") or {}).get("data", {}).get("qty"),
        "error": err,
    }

    def run_task(task: str) -> dict:
        t = time.perf_counter()
        code, body, elapsed, err = req(
            "POST",
            "/agent/analyze",
            {
                "scenario": "led",
                "task": task,
                "start_time": start_time,
                "end_time": end_time,
                "async_mode": True,
            },
            timeout=30,
        )
        job = body.get("data") or {}
        job_id = job.get("job_id")
        if not job_id:
            return {"ok": False, "start_http": code, "error": err or body.get("message"), "elapsed_sec": round(elapsed, 3)}
        wcode, wbody, wsec, werr = wait_job(job_id, timeout=180)
        result = ((wbody or {}).get("data") or {}).get("result") or {}
        return {
            "start_http": code,
            "job_id": job_id,
            "job_status": ((wbody or {}).get("data") or {}).get("status"),
            "poll_error": werr,
            "elapsed_sec": round(time.perf_counter() - t, 3),
            "analysis": slim_analysis(result) if result else {"missing_result": True, "message": (wbody or {}).get("message")},
        }

    a = run_task("识别潜在质量风险")
    b = run_task("对比不同设备质量表现")
    report["checks"]["agent_risk"] = a
    report["checks"]["agent_equipment"] = b
    names_a = ((a.get("analysis") or {}).get("tool_names") or [])
    names_b = ((b.get("analysis") or {}).get("tool_names") or [])
    report["checks"]["path_fork"] = {
        "different_sequences": names_a != names_b,
        "risk_tools": names_a,
        "equipment_tools": names_b,
    }

    # cancel/retry interface exists
    code, body, elapsed, err = req("POST", "/agent/analyze", {"scenario": "smt", "task": "分析近期生产质量", "async_mode": True}, timeout=20)
    job_id = (body.get("data") or {}).get("job_id")
    cancel = req("POST", f"/agent/jobs/{job_id}/cancel", {}, timeout=20) if job_id else (0, {"ok": False}, 0, "no-job")
    retry = req("POST", f"/agent/jobs/{job_id}/retry", {}, timeout=20) if job_id else (0, {"ok": False}, 0, "no-job")
    report["checks"]["cancel_retry"] = {
        "start_http": code,
        "job_id": bool(job_id),
        "cancel_http": cancel[0],
        "cancel_status": ((cancel[1] or {}).get("data") or {}).get("status"),
        "retry_http": retry[0],
        "retry_new_job": ((retry[1] or {}).get("data") or {}).get("job_id") != job_id if job_id else False,
        "error": err,
    }

    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
