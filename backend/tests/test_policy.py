"""Regression coverage for the resilience policy and event accounting."""
from itertools import product

import pytest
from fastapi.testclient import TestClient

from gridshift.api import app
from gridshift.fixtures import get
from gridshift.grid import build_grid
from gridshift.models import Problem
from gridshift.optimizer import solve
from gridshift.scenarios import apply_event, run_scenario
from gridshift.service import run
from gridshift.validator import validate_schedule


def policy_case(buffer=30, restricted=True):
    return Problem(
        horizon_min=2040, restrict_night=restricted, deadline_buffer_min=buffer, power_cap_kw=10,
        machines=[{"id": mid, "name": mid, "power_kw": 10, "available_from": 1770} for mid in "AB"],
        jobs=[{"id": jid, "name": jid, "duration_min": 30, "eligible_machines": ["A", "B"],
               "earliest_start": 1770, "deadline": 1860} for jid in "XY"],
        tariff={"periods": [{"start_min": a, "end_min": b, "rate_inr_kwh": r}
                            for a, b, r in [(0, 360, 1), (360, 390, 3), (390, 1440, 2)]]},
    )


@pytest.mark.parametrize(("buffer", "restricted"), [(0, False), (30, True), (60, True), (120, False)])
def test_policy_matches_minute_exhaustive_search(buffer, restricted):
    p = policy_case(buffer, restricted)
    # Both jobs draw the entire cap, so a brute-force pair with overlap is impossible.
    # Enumerate continuous minute starts independently of build_grid and the validator.
    rates = [1] * 360 + [3] * 30 + [2] * 1050
    costs = []
    starts = range(1770, 1860 - buffer - 30 + 1)
    for a, b in product(starts, repeat=2):
        if abs(a - b) < 30 or (restricted and min(a, b) < 1800):
            continue
        costs.append(sum(rates[t % 1440] * 100_000 for start in (a, b) for t in range(start, start + 30)))
    result = run(p, with_diagnosis=False)
    if costs:
        assert result["optimized"]["metrics"]["cost_units"] == min(costs)
        assert result["optimized"]["validation"]["valid"] and result["baseline"]["valid"]
    else:
        assert result["optimized"]["solver"]["status"] == "INFEASIBLE"
        assert not result["baseline"]["valid"]
        assert result["comparison"]["savings_inr"] is None
        assert result["partial_plan"] is None


def test_independent_validator_checks_both_policy_constraints():
    p = policy_case(60, True)
    v = validate_schedule(p, [{"job_id": "X", "machine_id": "A", "start": 1780}], require_complete=False)
    failed = {c["id"] for c in v["checks"] if not c["passed"]}
    assert failed == {"night", "deadline_buffer"}


def test_power_limit_effective_time_preserves_prior_load():
    p = policy_case(0, False)
    p.power_cap_kw = None
    for j in p.jobs:
        j.deadline = 1890
    prior = [{"job_id": jid, "machine_id": mid, "start": 1770} for jid, mid in zip("XY", "AB")]
    result = run_scenario(p, "power_limit", {"at_min": 1800, "power_cap_kw": 10}, prior)
    assert result["optimized"]["validation"]["valid"]
    assert result["scenario"]["affected"] == []
    assert result["grid"]["power_cap_changes"] == [{"at_min": 1800, "power_cap_kw": 10.0}]
    changed = Problem.model_validate(result["problem"])
    assert validate_schedule(changed, prior)["valid"]
    crossing = [dict(a, start=1799) for a in prior]
    assert any(c["id"] == "power_cap" and not c["passed"] for c in validate_schedule(changed, crossing)["checks"])


def test_equal_cost_tie_break_uses_prior_without_spending_more():
    p = policy_case(0, False)
    p.tariff.periods[0].rate_inr_kwh = p.tariff.periods[1].rate_inr_kwh = p.tariff.periods[2].rate_inr_kwh = 0
    prior = [{"job_id": "X", "machine_id": "B", "start": 1830},
             {"job_id": "Y", "machine_id": "A", "start": 1770}]
    result = solve(build_grid(p), 5, backend="highs", prior=prior)
    assert result["status"] == "OPTIMAL"
    assert result["objective_units"] == 0
    assert result["assignments"] == prior
    assert result["stability"] == "minimum_moves"
    assert 0 <= result["search_runtime_s"] <= result["runtime_s"]


def test_overlapping_spike_prices_existing_override_and_is_prospective():
    p = get("demo")
    first, _ = apply_event(p, [], "price_spike", dict(at_min=600, start_min=720, end_min=900, multiplier=2))
    second, _ = apply_event(first, [], "price_spike", dict(at_min=660, start_min=780, end_min=840, multiplier=3))
    assert second.tariff.overrides[-1].rate_inr_kwh == first.tariff.overrides[-1].rate_inr_kwh * 3
    with pytest.raises(ValueError, match="announcement"):
        apply_event(p, [], "price_spike", dict(at_min=600, start_min=540, end_min=660, multiplier=2))


def test_resilience_api_labels_infeasible_and_costs_only_validated_rows():
    p = policy_case(0, True)
    client = TestClient(app)
    response = client.post("/api/resilience", json={"problem": p.model_dump()})
    assert response.status_code == 200
    rows = response.json()["rows"]
    assert len(rows) == 5
    ref = next(r for r in rows if r["reference"])
    assert ref["delta_cost_inr"] == 0 and ref["metrics"]["on_time"] == 2
    assert next(r for r in rows if r["buffer_min"] == 120)["metrics"] is None
    assert client.post("/api/solve", content=b"x" * (1_048_576 + 1)).status_code == 413


def test_resilience_reuses_verified_prior_if_search_has_no_incumbent(monkeypatch):
    p = policy_case(0, True)
    prior = [{"job_id": "X", "machine_id": "A", "start": 1800},
             {"job_id": "Y", "machine_id": "B", "start": 1830}]

    def simulate_timeout(*args, **kwargs):
        return {"comparison": {"recommended": None}, "optimized": {"solver": {"status": "UNKNOWN"}}}

    monkeypatch.setattr("gridshift.api.service.run", simulate_timeout)
    rows = TestClient(app).post("/api/resilience", json={"problem": p.model_dump(), "prior": prior}).json()["rows"]
    reference = next(row for row in rows if row["reference"])
    assert reference["status"] == "FEASIBLE" and reference["delta_cost_inr"] == 0
    assert next(row for row in rows if row["buffer_min"] == 30)["metrics"] is None
