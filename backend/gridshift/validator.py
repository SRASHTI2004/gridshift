"""Independent schedule validator.

Deliberately shares no code with the grid/solver/baseline modules. It works at
1-minute resolution directly from the raw Problem so that a bug in slot
discretisation or in the optimiser's cost tables cannot hide itself.
"""
from __future__ import annotations

from fractions import Fraction
from typing import Iterable, Optional

from .models import COST_UNITS_PER_INR, DAY_MIN, Problem, x100


def minute_rate_x100(problem: Problem) -> list[int]:
    """Tariff rate (INR/kWh x100) for every minute of the horizon."""
    rates = []
    periods = problem.tariff.periods
    overrides = problem.tariff.overrides
    for minute in range(problem.horizon_min):
        r = None
        for ov in reversed(overrides):
            if ov.start_min <= minute < ov.end_min:
                r = x100(ov.rate_inr_kwh, "rate")
                break
        if r is None:
            tod = minute % DAY_MIN
            for p in periods:
                if p.start_min <= tod < p.end_min:
                    r = x100(p.rate_inr_kwh, "rate")
                    break
        rates.append(r)
    return rates


def validate_schedule(
    problem: Problem,
    assignments: Iterable[dict],
    require_complete: bool = True,
    claimed_cost_units: Optional[int] = None,
) -> dict:
    asg = [dict(a) for a in assignments]
    jobs = {j.id: j for j in problem.jobs}
    machines = {m.id: m for m in problem.machines}
    rates = minute_rate_x100(problem)
    checks: dict[str, list[str]] = {k: [] for k in (
        "complete", "eligibility", "release", "deadline", "horizon", "availability",
        "downtime", "deadline_buffer", "night", "overlap", "power_cap", "fixed", "cost")}

    seen: dict[str, int] = {}
    for a in asg:
        seen[a["job_id"]] = seen.get(a["job_id"], 0) + 1
    for jid, n in seen.items():
        if jid not in jobs:
            checks["complete"].append(f"unknown job {jid}")
        elif n > 1:
            checks["complete"].append(f"job {jid} scheduled {n} times")
    if require_complete:
        for jid in jobs:
            if jid not in seen:
                checks["complete"].append(f"job {jid} is not scheduled")

    for job in jobs.values():
        if job.fixed_machine is not None and job.id not in seen:
            checks["fixed"].append(f"fixed job {job.id} is missing")

    per_machine: dict[str, list[tuple[int, int, str]]] = {}
    load = [0] * problem.horizon_min  # kW x100
    total_units = 0
    energy_x100_min = 0  # kW x100 * minutes
    per_job = []
    for a in asg:
        job = jobs.get(a["job_id"])
        mach = machines.get(a["machine_id"])
        if job is None:
            continue
        if mach is None:
            checks["eligibility"].append(f"job {job.id}: unknown machine {a['machine_id']}")
            continue
        s = int(a["start"])
        e = s + job.duration_min
        if mach.id not in job.eligible_machines:
            checks["eligibility"].append(f"job {job.id} is not eligible for machine {mach.id}")
        if s < job.earliest_start:
            checks["release"].append(f"job {job.id} starts at {s} before earliest start {job.earliest_start}")
        if e > job.deadline:
            checks["deadline"].append(f"job {job.id} ends at {e}, {e - job.deadline} min after deadline {job.deadline}")
        if s < 0 or e > problem.horizon_min:
            checks["horizon"].append(f"job {job.id} [{s},{e}) lies outside horizon 0..{problem.horizon_min}")
            continue
        if problem.deadline_buffer_min and job.deadline - e < problem.deadline_buffer_min:
            checks["deadline_buffer"].append(f"job {job.id} has {job.deadline - e} min slack; {problem.deadline_buffer_min} min required")
        if problem.restrict_night:
            day = s // DAY_MIN
            if s < day * DAY_MIN + 360 or e > day * DAY_MIN + 1320:
                checks["night"].append(f"job {job.id} [{s},{e}) runs outside 06:00-22:00")
        if s < mach.available_from or (mach.available_until is not None and e > mach.available_until):
            checks["availability"].append(f"job {job.id} [{s},{e}) outside availability of {mach.id}")
        for d in mach.downtimes:
            if s < d.end and d.start < e:
                checks["downtime"].append(f"job {job.id} [{s},{e}) overlaps downtime [{d.start},{d.end}) of {mach.id}")
        per_machine.setdefault(mach.id, []).append((s, e, job.id))
        pw = x100(mach.power_kw, "power")
        units = 0
        for t in range(s, e):
            units += pw * rates[t]
            load[t] += pw
        total_units += units
        energy_x100_min += pw * job.duration_min
        if job.fixed_machine is not None and (mach.id != job.fixed_machine or s != job.fixed_start):
            checks["fixed"].append(f"fixed job {job.id} moved from {job.fixed_machine}@{job.fixed_start} to {mach.id}@{s}")
        per_job.append({"job_id": job.id, "machine_id": mach.id, "start": s, "end": e,
                        "cost_units": units, "energy_kwh": float(Fraction(pw * job.duration_min, 100 * 60)),
                        "slack_min": job.deadline - e})

    for mid, ivs in per_machine.items():
        ivs.sort()
        for (s1, e1, j1), (s2, e2, j2) in zip(ivs, ivs[1:]):
            if s2 < e1:
                checks["overlap"].append(f"machine {mid}: jobs {j1} and {j2} overlap ([{s1},{e1}) vs [{s2},{e2}))")

    peak_x100 = max(load) if load else 0
    cap = problem.power_cap_kw
    changes = {c.at_min: c.power_cap_kw for c in problem.power_cap_changes}
    cap_scaled = x100(cap, "cap") if cap is not None else None
    over = 0
    for t, v in enumerate(load):
        if t in changes:
            cap_scaled = x100(changes[t], "cap")
        if cap_scaled is not None and v > cap_scaled:
            if not over:
                checks["power_cap"].append(f"minute {t}: load {v / 100:g} kW exceeds cap {cap_scaled / 100:g} kW")
            over += 1
    if over > 1:
        checks["power_cap"].append(f"{over} minutes above cap in total")

    if claimed_cost_units is not None and claimed_cost_units != total_units:
        checks["cost"].append(f"claimed cost units {claimed_cost_units} != recomputed {total_units}")

    labels = {
        "complete": "Every job scheduled exactly once",
        "eligibility": "Jobs run on eligible machines only",
        "release": "No job starts before its earliest start",
        "deadline": "All hard deadlines met",
        "horizon": "Everything inside the planning horizon",
        "availability": "Machines used only while available",
        "downtime": "No job overlaps machine downtime",
        "deadline_buffer": "Required deadline buffer preserved",
        "night": "Night-operation policy respected",
        "overlap": "No two jobs overlap on a machine",
        "power_cap": "Facility power cap respected every minute",
        "fixed": "Fixed / already-started jobs unchanged",
        "cost": "Cost recomputed independently, minute by minute",
    }
    out_checks = [{"id": k, "label": labels[k], "passed": not v, "violations": v[:8]} for k, v in checks.items()]
    return {
        "valid": all(c["passed"] for c in out_checks),
        "checks": out_checks,
        "cost_units": total_units,
        "cost_inr": float(Fraction(total_units, COST_UNITS_PER_INR)),
        "energy_kwh": float(Fraction(energy_x100_min, 6000)),
        "peak_kw": peak_x100 / 100,
        "per_job": per_job,
        "scheduled_jobs": len(per_job),
        "total_jobs": len(jobs),
    }
