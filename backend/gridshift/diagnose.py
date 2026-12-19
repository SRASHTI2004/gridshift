"""Explain infeasibility using verified facts, and validate any proposed fix with a solver run."""
from __future__ import annotations

from .explain import fmt_min
from .grid import GridError, build_grid
from . import optimizer
from .validator import validate_schedule


def _feasible(problem, time_limit_s=4.0):
    try:
        g = build_grid(problem)
    except (GridError, ValueError) as exc:
        return False, f"ERROR: {exc}"
    r = optimizer.solve(g, time_limit_s=time_limit_s)
    ok = r["status"] in ("OPTIMAL", "FEASIBLE") and validate_schedule(
        problem, r["assignments"], claimed_cost_units=r["objective_units"]
    )["valid"]
    return ok, r["status"]


def _earliest_possible_end(problem, job):
    """Earliest finish of the job ignoring all other jobs, over eligible machines (direct scan, 1-min steps)."""
    best = None
    machines = {m.id: m for m in problem.machines}
    for mid in ([job.fixed_machine] if job.fixed_machine else job.eligible_machines):
        m = machines[mid]
        lo = max(job.earliest_start, m.available_from)
        hi = problem.horizon_min if m.available_until is None else min(m.available_until, problem.horizon_min)
        if job.fixed_start is not None:
            hi = min(hi, job.fixed_start + job.duration_min)
            lo = max(lo, job.fixed_start)
        s = lo
        while s + job.duration_min <= hi:
            if problem.restrict_night:
                clock = s % 1440
                if clock < 360:
                    s += 360 - clock
                    continue
                if clock + job.duration_min > 1320:
                    s += 1800 - clock
                    continue
            clash = [d for d in m.downtimes if s < d.end and d.start < s + job.duration_min]
            if not clash:
                end = s + job.duration_min
                if best is None or end < best:
                    best = end
                break
            s = max(s + 1, min(d.end for d in clash))
    return best


def diagnose(problem, time_limit_s: float = 2.0) -> dict:
    findings = []
    fixes = {}  # job_id -> new deadline (verified necessary)
    cap_fix = None
    machines = {m.id: m for m in problem.machines}
    for job in problem.jobs:
        elig = [machines[m] for m in job.eligible_machines]
        effective_due = job.deadline - problem.deadline_buffer_min
        window = effective_due - job.earliest_start
        end = _earliest_possible_end(problem, job)
        cap_blocked = problem.power_cap_kw is not None and all(m.power_kw > problem.power_cap_kw for m in elig)
        if cap_blocked:
            need = min(m.power_kw for m in elig)
            findings.append({"job_id": job.id, "kind": "power_cap",
                             "message": f"{job.name}: every eligible machine draws more than the facility cap ({problem.power_cap_kw:g} kW); the smallest needs {need:g} kW.",
                             "verified": True})
            cap_fix = max(cap_fix or 0, need)
            continue
        if end is None:
            findings.append({"job_id": job.id, "kind": "no_capacity",
                             "message": f"{job.name}: no eligible machine has a {job.duration_min}-minute gap before the end of the horizon (downtime, availability or operating policy).",
                             "verified": True})
            continue
        if end > effective_due:
            blocked = []
            for m in elig:
                for d in m.downtimes:
                    if d.end > job.earliest_start and d.start < job.deadline:
                        blocked.append(f"{m.name} down {fmt_min(d.start)}-{fmt_min(d.end)}")
            why = (f"its window ({fmt_min(job.earliest_start)} to {fmt_min(job.deadline)}, {window} min) is "
                   + ("shorter than the processing time (%d min)" % job.duration_min if window < job.duration_min
                      else "limited by availability, downtime or operating policy"))
            findings.append({"job_id": job.id, "kind": "deadline",
                             "message": f"{job.name} cannot meet its deadline even on an empty factory: {why}"
                                        + (f" [{'; '.join(blocked)}]" if blocked else "")
                                        + f". Earliest possible finish is {fmt_min(end)}, latest finish with buffer is {fmt_min(effective_due)}.",
                             "verified": True, "earliest_possible_end": end})
            if end + problem.deadline_buffer_min <= problem.horizon_min:
                fixes[job.id] = end + problem.deadline_buffer_min

    result = {"findings": findings, "suggestions": []}
    if findings:
        if not fixes and not cap_fix:
            return result
        fixed = problem.model_copy(deep=True)
        for j in fixed.jobs:
            if j.id in fixes:
                j.deadline = min(fixes[j.id], fixed.horizon_min)
        if cap_fix:
            fixed.power_cap_kw = cap_fix
        ok, st = _feasible(fixed, time_limit_s)
        parts = [f"deadline of {jid} → {fmt_min(v)}" for jid, v in fixes.items()]
        if cap_fix:
            parts.append(f"power cap → {cap_fix:g} kW")
        result["suggestions"].append({
            "text": "Apply: " + "; ".join(parts),
            "validated": ok, "solver_status": st,
            "validation_note": ("Validated: a solver run on the modified inputs found a feasible schedule." if ok else
                                f"Unverified candidate. Follow-up solver status: {st}."),
            "changes": {"deadlines": {k: min(v, problem.horizon_min) for k, v in fixes.items()}, "power_cap_kw": cap_fix}})
        return result

    # every job fits individually: shared-capacity conflict. Search for validated relaxations.
    if problem.power_cap_kw is not None and not problem.power_cap_changes:
        relaxed = problem.model_copy(deep=True)
        relaxed.power_cap_kw = None
        ok, st = _feasible(relaxed, time_limit_s)
        if ok:
            total = round(sum(m.power_kw for m in problem.machines), 2)
            lo, found = problem.power_cap_kw, total
            for _ in range(4):
                cap_try = round((lo + found) / 2, 2)
                if cap_try <= lo or cap_try >= found:
                    break
                p2 = problem.model_copy(update={"power_cap_kw": cap_try})
                if _feasible(p2, time_limit_s)[0]:
                    found = cap_try
                else:
                    lo = cap_try
            findings.append({"kind": "power_cap_binding", "verified": True,
                             "message": f"The facility power cap of {problem.power_cap_kw:g} kW is what makes the plan infeasible: without it a feasible schedule exists."})
            if found:
                result["suggestions"].append({"text": f"Raise the power cap to {found:g} kW (validated candidate)",
                                              "validated": True, "solver_status": "FEASIBLE",
                                              "validation_note": "Validated by a solver run at that cap.",
                                              "changes": {"power_cap_kw": found}})
            result["findings"] = findings
            return result
    # uniform deadline extension, validated by bisection over solver runs
    slot = build_grid(problem).slot
    max_ext = problem.horizon_min - min(j.deadline for j in problem.jobs)

    def ext_problem(e):
        p2 = problem.model_copy(deep=True)
        for j in p2.jobs:
            if j.fixed_machine is None:
                j.deadline = min(j.deadline + e, p2.horizon_min)
        return p2

    ok, st = _feasible(ext_problem(max_ext), time_limit_s)
    if not ok:
        findings.append({"kind": "capacity", "verified": st == "INFEASIBLE",
                         "message": f"With movable deadlines extended to the horizon, the solver returned {st}."})
        result["findings"] = findings
        return result
    lo, hi = 0, max_ext
    for _ in range(4):
        if hi - lo <= slot:
            break
        mid = (lo + hi) // slot // 2 * slot
        if mid <= lo:
            break
        if _feasible(ext_problem(mid), time_limit_s)[0]:
            hi = mid
        else:
            lo = mid
    findings.append({"kind": "capacity", "verified": True,
                     "message": "A uniform deadline extension produced a feasible plan. The original windows and shared constraints could not be satisfied together."})
    result["suggestions"].append({"text": f"Extend every deadline by {hi} min", "validated": True,
                                  "solver_status": "FEASIBLE",
                                  "validation_note": "Validated by solver run (smallest uniform extension found on a coarse bisection).",
                                  "changes": {"uniform_deadline_extension_min": hi}})
    result["findings"] = findings
    return result
