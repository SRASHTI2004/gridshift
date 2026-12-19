import itertools
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError

from gridshift import csvio, fixtures, optimizer, scenarios, service
from gridshift.baseline import build_baseline
from gridshift.diagnose import diagnose
from gridshift.grid import GridError, build_grid
from gridshift.models import Problem
from gridshift.validator import validate_schedule


def mk(machines, jobs, periods=None, horizon=480, cap=None, overrides=None):
    periods = periods or [{"start_min": 0, "end_min": 1440, "rate_inr_kwh": 10.0}]
    return Problem(horizon_min=horizon, machines=machines, jobs=jobs,
                   tariff={"periods": periods, "overrides": overrides or []}, power_cap_kw=cap)


def M(i, kw, **k):
    return {"id": i, "name": i, "power_kw": kw, **k}


def J(i, d, el, e=0, dl=480, **k):
    return {"id": i, "name": i, "duration_min": d, "eligible_machines": el, "earliest_start": e, "deadline": dl, **k}


# ---------------- energy & tariff
def test_energy_kwh_is_power_times_hours():
    p = mk([M("A", 30)], [J("x", 90, ["A"])])
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 0}])
    assert v["energy_kwh"] == pytest.approx(45.0)          # 30 kW * 1.5 h
    assert v["cost_inr"] == pytest.approx(450.0)           # at 10 INR/kWh


def test_job_spanning_tariff_boundary_is_split_correctly():
    p = mk([M("A", 10)], [J("x", 180, ["A"], dl=480)],
           periods=[{"start_min": 0, "end_min": 120, "rate_inr_kwh": 8.0}, {"start_min": 120, "end_min": 1440, "rate_inr_kwh": 4.0}])
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 60}])
    # 1h at 8 + 2h at 4, 10 kW => 80 + 80
    assert v["cost_inr"] == pytest.approx(160.0)
    g = build_grid(p)
    assert g.cost(0, 0, 60 // g.slot) == 16_000 * 60 * 1 * 0 + round(160 * 600000)  # grid agrees in cost units


def test_grid_cost_matches_validator_everywhere():
    p = fixtures.demo_factory()
    g = build_grid(p)
    for j, job in enumerate(p.jobs):
        for mid in job.eligible_machines[:1]:
            m = g.midx[mid]
            for s in g.options[(j, m)][::7]:
                v = validate_schedule(p, [{"job_id": job.id, "machine_id": mid, "start": s * g.slot}], require_complete=False)
                assert v["cost_units"] == g.cost(j, m, s)


def test_overrides_apply_and_second_day_repeats_cycle():
    p = mk([M("A", 10)], [J("x", 60, ["A"], e=1440 + 600, dl=1440 + 700)], horizon=2880,
           periods=[{"start_min": 0, "end_min": 720, "rate_inr_kwh": 5.0}, {"start_min": 720, "end_min": 1440, "rate_inr_kwh": 9.0}],
           overrides=[{"start_min": 1440 + 600, "end_min": 1440 + 660, "rate_inr_kwh": 20.0}])
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 1440 + 600}])
    assert v["cost_inr"] == pytest.approx(200.0)


# ---------------- input validation
def test_rate_with_three_decimals_rejected():
    with pytest.raises(ValidationError):
        mk([M("A", 10)], [J("x", 60, ["A"])], periods=[{"start_min": 0, "end_min": 1440, "rate_inr_kwh": 7.123}])


def test_tariff_gap_rejected():
    with pytest.raises(ValidationError):
        mk([M("A", 10)], [J("x", 60, ["A"])], periods=[{"start_min": 0, "end_min": 600, "rate_inr_kwh": 7.0}])


@pytest.mark.parametrize("bad", [
    dict(duration_min=0), dict(duration_min=-5), dict(eligible_machines=["ZZ"]), dict(deadline=9999), dict(eligible_machines=[]),
])
def test_invalid_jobs_rejected(bad):
    base = J("x", 60, ["A"])
    base.update(bad)
    with pytest.raises(ValidationError):
        mk([M("A", 10)], [base])


def test_duplicate_ids_and_bad_fixed_rejected():
    with pytest.raises(ValidationError):
        mk([M("A", 10)], [J("x", 60, ["A"]), J("x", 60, ["A"])])
    with pytest.raises(ValidationError):
        mk([M("A", 10)], [J("x", 60, ["A"], fixed_machine="A")])


# ---------------- baseline
def test_baseline_is_earliest_feasible_and_valid():
    p = fixtures.hand_example()
    g = build_grid(p)
    bl = build_baseline(g)
    assert bl["complete"]
    starts = {a["job_id"]: a["start"] for a in bl["assignments"]}
    assert starts == {"A": 0, "B": 120}
    assert validate_schedule(p, bl["assignments"])["valid"]


def test_baseline_respects_downtime_cap_and_release():
    p = mk([M("A", 10, downtimes=[{"start": 0, "end": 120}]), M("B", 10)],
           [J("x", 60, ["A"], e=0, dl=480), J("y", 60, ["A", "B"], e=30, dl=480)], cap=10)
    g = build_grid(p)
    bl = build_baseline(g)
    v = validate_schedule(p, bl["assignments"])
    assert v["valid"], v["checks"]
    assert v["peak_kw"] <= 10


# ---------------- validator catches every violation type
def _chk(v, cid):
    return next(c for c in v["checks"] if c["id"] == cid)["passed"]


def test_validator_detects_violations():
    p = mk([M("A", 10, downtimes=[{"start": 240, "end": 300}]), M("B", 20)],
           [J("x", 60, ["A"], e=60, dl=200), J("y", 60, ["A", "B"], dl=480)], cap=25)
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 30}, {"job_id": "y", "machine_id": "A", "start": 50}])
    assert not _chk(v, "release") and not _chk(v, "overlap")
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 160}, {"job_id": "y", "machine_id": "A", "start": 250}])
    assert not _chk(v, "deadline") and not _chk(v, "downtime")
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "B", "start": 60}, {"job_id": "y", "machine_id": "A", "start": 400}])
    assert not _chk(v, "eligibility")
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 60}, {"job_id": "y", "machine_id": "B", "start": 60}])
    assert not _chk(v, "power_cap")
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 60}])
    assert not _chk(v, "complete")
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 60}, {"job_id": "x", "machine_id": "A", "start": 100},
                              {"job_id": "y", "machine_id": "B", "start": 0}])
    assert not _chk(v, "complete")
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 60}, {"job_id": "y", "machine_id": "B", "start": 0}], claimed_cost_units=1)
    assert not _chk(v, "cost")


def test_validator_flags_moved_fixed_job():
    p = mk([M("A", 10)], [J("x", 60, ["A"], fixed_machine="A", fixed_start=60)])
    v = validate_schedule(p, [{"job_id": "x", "machine_id": "A", "start": 120}])
    assert not _chk(v, "fixed")


# ---------------- optimiser vs exhaustive enumeration
def brute_force(p: Problem, step: int):
    options = []
    for job in p.jobs:
        opts = [(m, s) for m in job.eligible_machines for s in range(job.earliest_start, job.deadline - job.duration_min + 1, step)]
        options.append(opts)
    best = None
    for combo in itertools.product(*options):
        asg = [{"job_id": j.id, "machine_id": m, "start": s} for j, (m, s) in zip(p.jobs, combo)]
        v = validate_schedule(p, asg)
        if v["valid"] and (best is None or v["cost_units"] < best):
            best = v["cost_units"]
    return best


@pytest.mark.parametrize("seed", range(14))
def test_optimizer_matches_exhaustive_enumeration(seed):
    rnd = random.Random(seed)
    machines = [M("A", rnd.choice([10, 20, 35])), M("B", rnd.choice([15, 25, 40]))]
    if seed % 3 == 0:
        machines[0]["downtimes"] = [{"start": 120, "end": 180}]
    jobs = []
    for k in range(3):
        d = rnd.choice([60, 120])
        e = rnd.choice([0, 60])
        jobs.append(J(f"j{k}", d, rnd.sample(["A", "B"], k=rnd.choice([1, 2])), e=e, dl=min(480, e + d + rnd.choice([120, 180, 240]))))
    periods = [{"start_min": 0, "end_min": 180, "rate_inr_kwh": rnd.choice([4.0, 9.5])},
               {"start_min": 180, "end_min": 360, "rate_inr_kwh": rnd.choice([6.0, 12.0])},
               {"start_min": 360, "end_min": 1440, "rate_inr_kwh": rnd.choice([3.5, 8.0])}]
    cap = rnd.choice([None, 45, 30]) if seed % 2 else None
    p = mk(machines, jobs, periods, cap=cap)
    g = build_grid(p)
    assert g.slot == 60
    r = optimizer.solve(g, 20, backend="highs")
    bf = brute_force(p, g.slot)
    if bf is None:
        assert r["status"] == "INFEASIBLE"
    else:
        assert r["status"] == "OPTIMAL"
        assert r["objective_units"] == bf
        assert validate_schedule(p, r["assignments"])["cost_units"] == bf


# ---------------- end-to-end savings semantics
def test_hand_example_exact_numbers():
    r = service.run(fixtures.hand_example())
    c = r["comparison"]
    assert (c["baseline_cost_inr"], c["optimized_cost_inr"], c["savings_inr"], c["savings_pct"]) == (400.0, 200.0, 200.0, 50.0)
    assert r["optimized"]["solver"]["status"] == "OPTIMAL"
    assert r["optimized"]["solver"]["proven_optimal"]
    assert r["optimized"]["validation"]["valid"] and r["baseline"]["validation"]["valid"]


def test_no_savings_reports_zero_honestly():
    r = service.run(fixtures.no_savings())
    c = r["comparison"]
    assert c["savings_inr"] == 0 and c["savings_pct"] == 0
    assert any("No cheaper" in n for n in c["notes"])


def test_demo_saves_money_and_keeps_all_deadlines():
    r = service.run(fixtures.demo_factory())
    c = r["comparison"]
    assert r["optimized"]["solver"]["status"] == "OPTIMAL"
    assert c["savings_inr"] > 0
    assert c["optimized_cost_inr"] == pytest.approx(c["baseline_cost_inr"] - c["savings_inr"], abs=0.01)
    assert r["optimized"]["metrics"]["on_time"] == len(r["jobs"])
    assert r["optimized"]["metrics"]["energy_kwh"] == pytest.approx(r["baseline"]["metrics"]["energy_kwh"])


def test_infeasible_has_no_savings_and_validated_suggestion():
    r = service.run(fixtures.infeasible())
    assert r["optimized"]["solver"]["status"] == "INFEASIBLE"
    assert r["comparison"]["savings_pct"] is None and r["comparison"]["baseline_valid"] is False
    assert r["partial_plan"]["undeliverable"] == ["X1"]
    sug = r["diagnosis"]["suggestions"][0]
    assert sug["validated"] and sug["solver_status"] in ("OPTIMAL", "FEASIBLE")


def test_deadline_enforced_never_violated_in_optimum():
    r = service.run(fixtures.demo_factory())
    for e in r["optimized"]["schedule"]:
        assert e["slack_min"] >= 0


def test_power_cap_is_enforced():
    p = fixtures.demo_factory()
    p.power_cap_kw = 100
    r = service.run(p)
    if r["optimized"]["solver"]["status"] == "OPTIMAL":
        assert r["optimized"]["metrics"]["peak_kw"] <= 100


def test_grid_too_fine_rejected():
    p = mk([M("A", 10)], [J("x", 1, ["A"], dl=3)], horizon=14 * 1440)
    with pytest.raises(GridError):
        build_grid(p)


def test_machine_eligibility_respected_in_optimum():
    r = service.run(fixtures.demo_factory())
    elig = {j["id"]: j["eligible_machines"] for j in r["jobs"]}
    for e in r["optimized"]["schedule"]:
        assert e["machine_id"] in elig[e["job_id"]]


def test_downtime_respected_in_optimum():
    p = fixtures.demo_factory()
    r = service.run(p)
    for e in r["optimized"]["schedule"]:
        m = next(m for m in p.machines if m.id == e["machine_id"])
        for d in m.downtimes:
            assert e["end"] <= d.start or e["start"] >= d.end


# ---------------- diagnosis
def test_diagnose_power_cap_binding():
    p = mk([M("A", 30), M("B", 30)], [J("x", 120, ["A"], dl=120), J("y", 120, ["B"], dl=120)], cap=40, horizon=480)
    d = diagnose(p)
    assert any(f["kind"] == "power_cap_binding" for f in d["findings"])
    assert d["suggestions"][0]["validated"] and d["suggestions"][0]["changes"]["power_cap_kw"] >= 60


# ---------------- scenarios
def test_breakdown_freezes_completed_and_restarts_interrupted():
    p = mk([M("A", 10)], [J("done", 60, ["A"], dl=120), J("restart", 60, ["A"], dl=360)])
    prior = [{"job_id": "done", "machine_id": "A", "start": 0},
             {"job_id": "restart", "machine_id": "A", "start": 60}]
    r = scenarios.run_scenario(p, "breakdown", {"machine_id": "A", "at_min": 90, "duration_min": 60},
                               prior=prior, time_limit_s=5)
    s = r["scenario"]
    assert any(x["state"] == "completed" for x in s["frozen"])
    assert s["interrupted"] and s["sunk_cost_inr"] > 0
    fixed = {j["id"]: j for j in r["problem"]["jobs"] if j["fixed_machine"]}
    sched = {e["job_id"]: e for e in r["optimized"]["schedule"]}
    for jid, j in fixed.items():
        assert sched[jid]["start"] == j["fixed_start"] and sched[jid]["machine_id"] == j["fixed_machine"]
    assert r["optimized"]["validation"]["valid"]
    down = next(m for m in r["problem"]["machines"] if m["id"] == s["params"]["machine_id"])["downtimes"][-1]
    for e in r["optimized"]["schedule"]:
        if e["machine_id"] == s["params"]["machine_id"]:
            assert e["end"] <= down["start"] or e["start"] >= down["end"]


def test_price_spike_adds_overrides_and_urgent_adds_job():
    p = fixtures.demo_factory()
    r = scenarios.run_scenario(p, "price_spike", time_limit_s=10)
    assert r["problem"]["tariff"]["overrides"]
    r = scenarios.run_scenario(p, "urgent", time_limit_s=10)
    assert any(j["id"] == "URG1" for j in r["problem"]["jobs"])
    assert any(e["job_id"] == "URG1" for e in r["optimized"]["schedule"])


def test_impossible_scenario_is_infeasible_with_explanation():
    r = scenarios.run_scenario(fixtures.demo_factory(), "impossible", time_limit_s=8)
    assert r["optimized"]["solver"]["status"] == "INFEASIBLE"
    assert r["diagnosis"]["findings"]
    assert r["comparison"]["savings_pct"] is None


def test_unknown_scenario_rejected():
    with pytest.raises(ValueError):
        scenarios.run_scenario(fixtures.hand_example(), "meteor")


# ---------------- CSV
def test_csv_roundtrip():
    p = fixtures.demo_factory()
    ex = csvio.export_problem(p)
    q = csvio.import_problem(ex["machines_csv"], ex["jobs_csv"], ex["tariff_csv"], ex["downtimes_csv"], p.horizon_min, p.power_cap_kw)
    assert [j.model_dump() for j in q.jobs] == [j.model_dump() for j in p.jobs]
    assert q.machines[1].downtimes[0].start == 780


def test_csv_errors_are_reported_with_lines():
    ex = csvio.export_problem(fixtures.hand_example())
    bad_jobs = ex["jobs_csv"] + "C,Bad,abc,M1,0,100,,\nD,Bad2,60,NOPE,0,100,,\n"
    with pytest.raises(csvio.CsvError) as e:
        csvio.import_problem(ex["machines_csv"], bad_jobs, ex["tariff_csv"], "", 1440)
    assert any("line 4" in m and "duration_min" in m for m in e.value.errors)
    with pytest.raises(csvio.CsvError) as e:
        csvio.import_problem(ex["machines_csv"], "id,name\nA,b\n", ex["tariff_csv"], "", 1440)
    assert "missing column" in e.value.errors[0]
    with pytest.raises(csvio.CsvError):
        csvio.import_problem("", ex["jobs_csv"], ex["tariff_csv"], "", 1440)
    bad_unknown = ex["jobs_csv"].replace("M1", "ZZ")
    with pytest.raises(csvio.CsvError):
        csvio.import_problem(ex["machines_csv"], bad_unknown, ex["tariff_csv"], "", 1440)


def test_csv_rejects_oversize():
    with pytest.raises(csvio.CsvError):
        csvio.import_problem("id,name,power_kw\n" + "M,m,1\n" * 10, "x" * 2_000_000, "start_min,end_min,rate_inr_kwh\n0,1440,5\n")


@pytest.mark.skipif(not optimizer.HAVE_ORTOOLS, reason="ortools not installed in this environment")
def test_cpsat_matches_highs():  # pragma: no cover
    g = build_grid(fixtures.hand_example())
    assert optimizer.solve(g, 10, "cpsat")["objective_units"] == optimizer.solve(g, 10, "highs")["objective_units"]
