"""Orchestration: baseline + optimisation + independent validation + comparison."""
from __future__ import annotations

import time

from . import optimizer
from .baseline import build_baseline
from .diagnose import diagnose
from .explain import explain_job, inr, tariff_segments
from .grid import GridError, build_grid
from .models import COST_UNITS_PER_INR, Problem
from .validator import minute_rate_x100, validate_schedule


def _entries(problem: Problem, val: dict) -> list[dict]:
    jobs = {j.id: j for j in problem.jobs}
    machines = {m.id: m for m in problem.machines}
    out = []
    for pj in val["per_job"]:
        job = jobs[pj["job_id"]]
        energy = pj["energy_kwh"]
        cost = inr(pj["cost_units"])
        out.append({
            "job_id": job.id, "name": job.name, "machine_id": pj["machine_id"],
            "machine_name": machines[pj["machine_id"]].name,
            "start": pj["start"], "end": pj["end"], "duration_min": job.duration_min,
            "deadline": job.deadline, "slack_min": pj["slack_min"],
            "energy_kwh": round(energy, 3), "cost_inr": cost, "cost_units": pj["cost_units"],
            "avg_rate": round(cost / energy, 4) if energy else 0.0,
            "fixed": job.fixed_machine is not None, "urgent": job.urgent,
        })
    out.sort(key=lambda e: (e["machine_id"], e["start"]))
    return out


def _metrics(problem: Problem, val: dict, entries: list[dict]) -> dict:
    return {
        "total_cost_inr": val["cost_inr"], "cost_units": val["cost_units"],
        "energy_kwh": round(val["energy_kwh"], 3), "peak_kw": val["peak_kw"],
        "jobs_scheduled": val["scheduled_jobs"], "jobs_total": val["total_jobs"],
        "on_time": sum(1 for e in entries if e["slack_min"] >= 0),
        "makespan_end": max((e["end"] for e in entries), default=0),
        "zero_slack_orders": sum(e["slack_min"] == 0 for e in entries),
        "min_slack_min": min((e["slack_min"] for e in entries), default=None),
    }


def _public_val(val: dict) -> dict:
    return {"valid": val["valid"], "checks": val["checks"]}


def run(problem: Problem, time_limit_s: float = 15.0, backend: str = "auto", with_diagnosis: bool = True,
        prior: list[dict] | None = None) -> dict:
    t_all = time.perf_counter()
    grid = build_grid(problem)  # GridError propagates to the API as 422
    rates = minute_rate_x100(problem)

    # ---- baseline
    bl = build_baseline(grid)
    bl_val = validate_schedule(problem, bl["assignments"], require_complete=True)
    bl_entries = _entries(problem, bl_val)
    baseline_valid = bl["complete"] and bl_val["valid"]
    baseline = {
        "name": "Baseline: earliest-feasible (EDD)",
        "valid": baseline_valid, "complete": bl["complete"],
        "unscheduled": bl["unscheduled"], "schedule": bl_entries,
        "metrics": _metrics(problem, bl_val, bl_entries), "validation": _public_val(bl_val),
    }

    # ---- optimised
    sol = optimizer.solve(grid, time_limit_s=time_limit_s, backend=backend, prior=prior)
    status = sol["status"]
    message = sol.get("message", "")
    op_entries, op_val = [], None
    if status in ("OPTIMAL", "FEASIBLE"):
        op_val = validate_schedule(problem, sol["assignments"], require_complete=True,
                                   claimed_cost_units=sol["objective_units"])
        if not op_val["valid"]:
            status = "ERROR"
            message = "Solver output failed independent validation: " + "; ".join(
                v for c in op_val["checks"] for v in c["violations"][:1])
        if op_val["valid"]:
            op_entries = _entries(problem, op_val)
    optimized = {
        "name": "Optimized: cost-minimising CP/MILP schedule",
        "schedule": op_entries,
        "solver": {"status": status, "backend": sol.get("backend"), "runtime_s": round(sol["runtime_s"], 3),
                   "search_runtime_s": round(sol["search_runtime_s"], 3) if "search_runtime_s" in sol else None,
                   "stability": sol.get("stability"), "gap": sol.get("gap"), "message": str(message).strip(), "variables": sol["n_vars"],
                   "time_limit_s": time_limit_s, "slot_min": grid.slot,
                   "bound_inr": inr(sol["bound_units"]) if sol.get("bound_units") is not None else None,
                   "proven_optimal": status == "OPTIMAL"},
        "metrics": _metrics(problem, op_val, op_entries) if op_val and op_val["valid"] else None,
        "validation": _public_val(op_val) if op_val else None,
    }

    # ---- comparison
    notes = []
    comp = {"baseline_valid": baseline_valid, "optimized_valid": bool(op_val and op_val["valid"]),
            "savings_inr": None, "savings_pct": None, "recommended": None, "notes": notes,
            "baseline_cost_inr": baseline["metrics"]["total_cost_inr"] if baseline_valid else None,
            "optimized_cost_inr": optimized["metrics"]["total_cost_inr"] if op_val and op_val["valid"] else None,
            "energy_delta_kwh": None}
    rec_entries = op_entries
    if comp["optimized_valid"]:
        comp["recommended"] = "optimized"
    if baseline_valid and comp["optimized_valid"]:
        b, o = baseline["metrics"]["cost_units"], optimized["metrics"]["cost_units"]
        if o <= b:
            sv = b - o
        else:
            sv = 0
            comp["recommended"] = "baseline"
            rec_entries = bl_entries
            notes.append("The solver's incumbent was costlier than the baseline within the time limit; the baseline is recommended and savings are reported as zero.")
        comp["savings_inr"] = inr(sv)
        comp["savings_units"] = sv
        comp["savings_pct"] = round(100 * sv / b, 2) if b > 0 else None
        comp["energy_delta_kwh"] = round(optimized["metrics"]["energy_kwh"] - baseline["metrics"]["energy_kwh"], 3)
        if sv == 0 and comp["recommended"] == "optimized":
            notes.append("No cheaper feasible schedule exists" if status == "OPTIMAL" else
                         "No cheaper schedule was found within the time limit (not proven optimal)")
        if status == "FEASIBLE":
            notes.append("Solver status FEASIBLE: this is the best schedule found within the time limit and is NOT proven optimal.")
    elif not baseline_valid:
        notes.append("No valid baseline could be built (" + (
            "; ".join(u["job_id"] + ": " + u["reason"] for u in bl["unscheduled"][:3]) or "baseline failed validation") +
            "), so no savings percentage is shown.")

    # ---- per-job explanations (baseline -> recommended)
    changes = []
    if comp["optimized_valid"]:
        old_map = {e["job_id"]: e for e in bl_entries}
        new_map = {e["job_id"]: e for e in rec_entries}
        for job in problem.jobs:
            changes.append(explain_job(problem, grid, rates, old_map.get(job.id), new_map.get(job.id)))

    # ---- infeasible handling
    diagnosis = None
    partial = None
    if status == "INFEASIBLE" and with_diagnosis:
        diagnosis = diagnose(problem)
        ps = optimizer.solve(grid, time_limit_s=min(time_limit_s, 10), backend=backend, partial=True)
        if ps["status"] in ("OPTIMAL", "FEASIBLE"):
            pv = validate_schedule(problem, ps["assignments"], require_complete=False, claimed_cost_units=ps["objective_units"])
            pe = _entries(problem, pv)
            done = {e["job_id"] for e in pe}
            partial = {"status": ps["status"], "schedule": pe, "valid": pv["valid"],
                       "delivered": sorted(done), "undeliverable": [j.id for j in problem.jobs if j.id not in done],
                       "metrics": _metrics(problem, pv, pe), "validation": _public_val(pv)}

    return {
        "problem_name": problem.name, "simulated": problem.simulated, "input": problem.model_dump(),
        "grid": {"slot_min": grid.slot, "slots": grid.n, "horizon_min": problem.horizon_min,
                 "tariff_segments": tariff_segments(problem, rates), "power_cap_kw": problem.power_cap_kw,
                 "power_cap_changes": [c.model_dump() for c in problem.power_cap_changes],
                 "deadline_buffer_min": problem.deadline_buffer_min, "restrict_night": problem.restrict_night,
                 "currency": "INR", "cost_units_per_inr": COST_UNITS_PER_INR},
        "machines": [m.model_dump() for m in problem.machines],
        "jobs": [j.model_dump() for j in problem.jobs],
        "baseline": baseline, "optimized": optimized, "comparison": comp,
        "recommended_schedule": rec_entries, "changes": changes,
        "diagnosis": diagnosis, "partial_plan": partial,
        "total_runtime_s": round(time.perf_counter() - t_all, 3),
    }
