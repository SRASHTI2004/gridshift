import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from gridshift.api import app

c = TestClient(app)


def test_health():
    j = c.get("/api/health").json()
    assert j["status"] == "ok" and "highs" in j["solvers"]


def test_fixture_list_and_fetch():
    ids = [f["id"] for f in c.get("/api/fixtures").json()]
    assert {"demo", "hand", "no_savings", "infeasible", "large"} <= set(ids)
    assert c.get("/api/fixtures/nope").status_code == 404
    assert c.get("/api/fixtures/hand").json()["simulated"] is True


def test_solve_contract():
    p = c.get("/api/fixtures/hand").json()
    r = c.post("/api/solve", json={"problem": p, "time_limit_s": 5})
    assert r.status_code == 200
    j = r.json()
    for k in ("grid", "baseline", "optimized", "comparison", "recommended_schedule", "changes", "machines", "jobs"):
        assert k in j
    assert j["optimized"]["solver"]["status"] == "OPTIMAL"
    assert j["comparison"]["savings_inr"] == 200.0
    assert {"job_id", "machine_id", "start", "end", "cost_inr", "slack_min"} <= set(j["recommended_schedule"][0])


def test_solve_rejects_invalid_problem():
    p = c.get("/api/fixtures/hand").json()
    p["jobs"][0]["duration_min"] = -1
    assert c.post("/api/solve", json={"problem": p}).status_code == 422


def test_validate_endpoint_detects_overlap():
    p = c.get("/api/fixtures/hand").json()
    r = c.post("/api/validate", json={"problem": p, "assignments": [
        {"job_id": "A", "machine_id": "M1", "start": 0}, {"job_id": "B", "machine_id": "M1", "start": 60}]}).json()
    assert r["valid"] is False
    assert next(x for x in r["checks"] if x["id"] == "overlap")["passed"] is False


def test_scenario_catalog_and_run():
    p = c.get("/api/fixtures/demo").json()
    cat = c.post("/api/scenarios/catalog", json={"problem": p}).json()
    assert [x["id"] for x in cat] == ["normal", "price_spike", "breakdown", "urgent", "power_limit", "impossible"]
    r = c.post("/api/scenario", json={"problem": p, "type": "breakdown", "time_limit_s": 8})
    assert r.status_code == 200
    result = r.json()
    assert result["scenario"]["type"] == "breakdown" and result["optimized"]["validation"]["valid"]
    assert result["scenario"]["sunk_cost_inr"] == pytest.approx(
        sum(item["sunk_cost_inr"] for item in result["scenario"]["interrupted"])
    )
    assert c.post("/api/scenario", json={"problem": p, "type": "meteor"}).status_code == 422


def test_flexibility_curve_is_monotone_where_feasible():
    p = c.get("/api/fixtures/hand").json()
    j = c.post("/api/flexibility", json={"problem": p, "extensions_min": [0, -1380, -1300]}).json()
    pts = {x["extension_min"]: x for x in j["points"]}
    assert pts[0]["status"] == "OPTIMAL" and pts[0]["cost_inr"] == 200.0


def test_csv_endpoints():
    p = c.get("/api/fixtures/hand").json()
    ex = c.post("/api/csv/export", json={"problem": p}).json()
    ok = c.post("/api/csv/import", json={**ex, "horizon_min": 1440})
    assert ok.status_code == 200 and len(ok.json()["jobs"]) == 2
    bad = c.post("/api/csv/import", json={**ex, "jobs_csv": "oops", "horizon_min": 1440})
    assert bad.status_code == 422 and bad.json()["errors"]
    s = c.post("/api/csv/schedule", json={"entries": [{"job_id": "A", "name": "A", "machine_id": "M1", "start": 0, "end": 60,
                                                       "energy_kwh": 1, "cost_inr": 2, "avg_rate": 2, "deadline": 100, "slack_min": 40}]})
    assert s.json()["csv"].startswith("job_id,name")
