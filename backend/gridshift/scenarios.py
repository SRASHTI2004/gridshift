"""Operational disruption scenarios and rescheduling.

An event happens at time `at_min`. Work completed before it, and work already
running on machines that are still healthy, is frozen (modelled as fixed jobs).
A job running on a machine that breaks down is interrupted and must restart from
scratch (non-preemptive model); the energy already spent is reported as sunk cost.
"""
from __future__ import annotations

from typing import Optional
from decimal import Decimal
from time import perf_counter

from . import service
from .explain import explain_job, fmt_min, inr
from .grid import build_grid
from .models import DAY_MIN, Downtime, Job, Problem, PowerCapChange, TariffOverride, x100
from .validator import minute_rate_x100, validate_schedule

TYPES = ["normal", "price_spike", "breakdown", "urgent", "power_limit", "impossible"]


def catalog(problem: Problem) -> list[dict]:
    mids = [m.id for m in problem.machines]
    pick = mids[2] if len(mids) > 2 else mids[0]
    total_kw = sum(m.power_kw for m in problem.machines)
    j_imp = next((j for j in problem.jobs if j.fixed_machine is None and j.duration_min >= 120), problem.jobs[0])
    return [
        {"id": "normal", "title": "Normal operations", "icon": "ok",
         "description": "Plan the whole horizon with no disruption.", "params": []},
        {"id": "price_spike", "title": "Electricity price spike", "icon": "spike",
         "description": "The utility announces a temporary price multiplier. Work already started stays put.",
         "params": [{"key": "at_min", "label": "Announced at (min)", "type": "int", "default": max(600, problem.last_event_min)},
                    {"key": "start_min", "label": "Spike starts (min)", "type": "int", "default": max(720, problem.last_event_min)},
                    {"key": "end_min", "label": "Spike ends (min)", "type": "int", "default": 1080},
                    {"key": "multiplier", "label": "Price multiplier", "type": "float", "default": 2.5}]},
        {"id": "breakdown", "title": "Machine breakdown", "icon": "down",
         "description": "A machine fails. A running job on it restarts; completed and healthy-machine work is kept.",
         "params": [{"key": "machine_id", "label": "Machine", "type": "machine", "default": pick},
                    {"key": "at_min", "label": "Fails at (min)", "type": "int", "default": max(840, problem.last_event_min)},
                    {"key": "duration_min", "label": "Repair time (min)", "type": "int", "default": max(600, problem.last_event_min)}]},
        {"id": "urgent", "title": "Urgent production order", "icon": "urgent",
         "description": "A rush order is inserted. Existing orders are re-planned around it.",
         "params": [{"key": "at_min", "label": "Arrives at (min)", "type": "int", "default": max(720, problem.last_event_min)},
                    {"key": "duration_min", "label": "Processing (min)", "type": "int", "default": 120},
                    {"key": "deadline", "label": "Deadline (min)", "type": "int", "default": 1080},
                    {"key": "name", "label": "Order name", "type": "text", "default": "URGENT export batch"}]},
        {"id": "power_limit", "title": "Tight facility power limit", "icon": "cap",
         "description": "The sanctioned load is reduced. All machines must share the new ceiling every minute.",
         "params": [{"key": "power_cap_kw", "label": "New cap (kW)", "type": "float",
                     "default": float(max(5, round(min(total_kw * 0.6, problem.power_cap_kw or total_kw) / 5) * 5))},
                    {"key": "at_min", "label": "Effective from (min)", "type": "int", "default": problem.last_event_min}]},
        {"id": "impossible", "title": "Impossible delivery deadline", "icon": "impossible",
         "description": "A customer demands a date the factory physically cannot meet. See the verified explanation.",
         "params": [{"key": "job_id", "label": "Order", "type": "job", "default": j_imp.id},
                    {"key": "deadline", "label": "New deadline (min)", "type": "int",
                     "default": max(j_imp.earliest_start + j_imp.duration_min - 30, 30)},
                    {"key": "at_min", "label": "Applied at (min)", "type": "int", "default": problem.last_event_min}]},
    ]


def _spike_overrides(problem: Problem, a: int, b: int, mult: float):
    rates = minute_rate_x100(problem)
    out = []
    for t in range(a, b):
        rate = float(round(Decimal(rates[t]) * Decimal(str(mult)) / 100, 2))
        if out and out[-1]["rate_inr_kwh"] == rate:
            out[-1]["end_min"] = t + 1
        else:
            out.append({"start_min": t, "end_min": t + 1, "rate_inr_kwh": rate, "label": f"Spike x{mult:g}"})
    return out


def _entry_map(entries):
    return {e["job_id"]: e for e in entries}


def _clean_prior(problem: Problem, prior: list[dict]) -> dict:
    """Accept only well-formed prior entries for known jobs/machines; recompute end from duration."""
    jobs = {j.id: j for j in problem.jobs}
    mids = {m.id for m in problem.machines}
    out = {}
    for e in prior or []:
        try:
            jid, mid, s = str(e["job_id"]), str(e["machine_id"]), int(e["start"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("prior schedule entries need job_id, machine_id and integer start")
        if jid not in jobs or mid not in mids or not 0 <= s < problem.horizon_min or jid in out:
            raise ValueError("Prior schedule has an unknown, duplicate or out-of-range placement")
        else:
            out[jid] = {"job_id": jid, "machine_id": mid, "start": s, "end": s + jobs[jid].duration_min}
    return out


def apply_event(problem: Problem, prior: list[dict], kind: str, params: dict) -> tuple[Problem, dict]:
    p = problem.model_copy(deep=True)
    cat = {c["id"]: c for c in catalog(problem)}[kind]
    use = {pp["key"]: pp["default"] for pp in cat["params"]}
    use.update({k: v for k, v in (params or {}).items() if v is not None and k in use})
    for field in cat["params"]:
        key = field["key"]
        if field["type"] == "int" and type(use[key]) is not int:
            raise ValueError(f"{field['label']} must be an integer number of minutes")
    at = int(use.get("at_min", 0)) if kind != "normal" else 0
    if not 0 <= at < p.horizon_min:
        raise ValueError("Event time must be inside the planning horizon")
    if kind != "normal" and at < p.last_event_min:
        raise ValueError("Event precedes the last committed event. Reset or choose a later event time.")
    broken = use.get("machine_id") if kind == "breakdown" else None
    info = {"type": kind, "title": cat["title"], "params": use, "at_min": at, "frozen": [], "interrupted": [],
            "sunk_cost_inr": 0.0, "description": cat["description"], "event_text": ""}
    rates = minute_rate_x100(problem)
    pe = _clean_prior(problem, prior)
    sunk_units = 0
    # ---- freeze work that cannot move
    if kind != "normal" and at > 0:
        for j in p.jobs:
            e = pe.get(j.id)
            if e is None:
                if j.fixed_machine is None:
                    j.earliest_start = max(j.earliest_start, at)
                continue
            if e["end"] <= at:
                j.fixed_machine, j.fixed_start, j.fixed_reason = e["machine_id"], e["start"], "Completed before the event"
                info["frozen"].append({"job_id": j.id, "state": "completed"})
            elif e["start"] < at:
                if broken and e["machine_id"] == broken:
                    pw = next(m.power_kw for m in p.machines if m.id == broken)
                    units = sum(x100(pw, "p") * rates[t] for t in range(e["start"], at))
                    info["interrupted"].append({"job_id": j.id, "ran_min": at - e["start"], "sunk_cost_inr": inr(units),
                                                "sunk_energy_kwh": round(pw * (at - e["start"]) / 60, 3)})
                    sunk_units += units
                    j.fixed_machine, j.fixed_start, j.fixed_reason = None, None, ""
                    j.earliest_start = max(j.earliest_start, at)
                else:
                    j.fixed_machine, j.fixed_start, j.fixed_reason = e["machine_id"], e["start"], "Already running"
                    info["frozen"].append({"job_id": j.id, "state": "running"})
            elif j.fixed_machine is None:
                j.earliest_start = max(j.earliest_start, at)
    info["sunk_cost_units"] = sunk_units
    info["sunk_cost_inr"] = inr(sunk_units)
    # ---- apply the event
    if kind == "price_spike":
        a, b, m = int(use["start_min"]), int(use["end_min"]), float(use["multiplier"])
        if not (at <= a < b <= p.horizon_min and 0 < m <= 1000):
            raise ValueError("Spike must start at or after announcement, end within the horizon and use a multiplier in (0, 1000]")
        for o in _spike_overrides(p, a, b, m):
            p.tariff.overrides.append(TariffOverride(**o))
        info["event_text"] = f"Tariff x{m:g} from {fmt_min(a)} to {fmt_min(b)}, announced at {fmt_min(at)}."
    elif kind == "breakdown":
        mach = next((m for m in p.machines if m.id == broken), None)
        if mach is None:
            raise ValueError(f"Unknown machine {broken}")
        dur = int(use["duration_min"])
        end = min(at + dur, p.horizon_min)
        mach.downtimes.append(Downtime(start=at, end=end, reason="Breakdown"))
        info["event_text"] = f"{mach.name} fails at {fmt_min(at)} and is unavailable until {fmt_min(end)}."
    elif kind == "urgent":
        n = 1
        ids = {j.id for j in p.jobs}
        while f"URG{n}" in ids:
            n += 1
        dl = int(use["deadline"])
        job = Job(id=f"URG{n}", name=str(use["name"])[:120], duration_min=int(use["duration_min"]),
                  eligible_machines=[m.id for m in p.machines], earliest_start=at, deadline=min(dl, p.horizon_min), urgent=True)
        p.jobs.append(job)
        info["event_text"] = f"Urgent order {job.id} ({job.duration_min} min) arrives at {fmt_min(at)}, due {fmt_min(job.deadline)}."
        info["new_job_id"] = job.id
    elif kind == "power_limit":
        cap = float(use["power_cap_kw"])
        x100(cap, "cap")
        info["event_text"] = f"Facility power limit {cap:g} kW (was {p.power_cap_kw:g} kW)" if p.power_cap_kw else f"Facility power limit {cap:g} kW (was unlimited)"
        if at == 0:
            p.power_cap_kw = cap
        p.power_cap_changes = [c for c in p.power_cap_changes if c.at_min < at]
        if at > 0:
            p.power_cap_changes.append(PowerCapChange(at_min=at, power_cap_kw=cap))
        info["event_text"] += f", effective {fmt_min(at)}."
    elif kind == "impossible":
        job = next((j for j in p.jobs if j.id == use["job_id"]), None)
        if job is None:
            raise ValueError(f"Unknown job {use['job_id']}")
        if job.fixed_machine is not None:
            raise ValueError(f"{job.id} is already completed or running and cannot be re-dated")
        old = job.deadline
        job.deadline = int(use["deadline"])
        info["event_text"] = f"Customer demands {job.id} by {fmt_min(job.deadline)} (was {fmt_min(old)})."
    else:
        info["event_text"] = "No disruption."
    if kind != "normal":
        p.last_event_min = at
        p.sunk_cost_units += sunk_units
    info["cumulative_restart_loss_inr"] = inr(p.sunk_cost_units)
    p = Problem.model_validate(p.model_dump())  # re-validate
    return p, info


def run_scenario(problem: Problem, kind: str, params: Optional[dict] = None, prior: Optional[list[dict]] = None,
                 time_limit_s: float = 15.0, backend: str = "auto") -> dict:
    if kind not in TYPES:
        raise ValueError(f"Unknown scenario {kind}")
    started = perf_counter()
    prior_run = None
    if prior is None and kind != "normal":
        prior_run = service.run(problem, time_limit_s=time_limit_s, backend=backend, with_diagnosis=False)
        prior = prior_run["recommended_schedule"]
    prior = list(_clean_prior(problem, prior or []).values())
    if prior and not validate_schedule(problem, prior)["valid"]:
        raise ValueError("The prior schedule is incomplete or violates the current inputs. Optimize again first.")
    if kind != "normal" and not prior:
        raise ValueError("A validated complete starting schedule is required for a disruption.")
    p2, info = apply_event(problem, prior, kind, params or {})
    res = service.run(p2, time_limit_s=time_limit_s, backend=backend, prior=prior)
    grid = build_grid(p2)
    rates = minute_rate_x100(p2)

    # prior plan re-costed under the new conditions ("stale plan")
    stale_assign = [{"job_id": e["job_id"], "machine_id": e["machine_id"], "start": e["start"]}
                    for e in prior if e["job_id"] in {j.id for j in p2.jobs}]
    sv = validate_schedule(p2, stale_assign, require_complete=False)
    stale_entries = service._entries(p2, sv)
    stale = {"valid": sv["valid"] and len(stale_assign) == len(p2.jobs) - (1 if info.get("new_job_id") else 0),
             "checks": service._public_val(sv)["checks"], "cost_inr": sv["cost_inr"], "metrics": service._metrics(p2, sv, stale_entries),
             "violations": [v for c in sv["checks"] if not c["passed"] for v in c["violations"]][:6]}

    new_map = _entry_map(res["recommended_schedule"] or (res["partial_plan"] or {}).get("schedule", []))
    old_map = _entry_map(stale_entries)
    changes = []
    for j in p2.jobs:
        ch = explain_job(p2, grid, rates, old_map.get(j.id), new_map.get(j.id))
        ch["event_reason"] = _event_reason(info, p2, ch)
        changes.append(ch)
    affected = [c["job_id"] for c in changes if c["moved"] or c["kind"] in ("new", "unscheduled")]
    undeliverable = []
    if res["optimized"]["solver"]["status"] == "INFEASIBLE" and res["partial_plan"]:
        undeliverable = res["partial_plan"]["undeliverable"]
    info["affected"] = affected
    recommended = res["comparison"]["recommended"]
    info["plan_plus_restart_loss_inr"] = (
        inr(res[recommended]["metrics"]["cost_units"] + p2.sunk_cost_units) if recommended else None
    )
    info["stability"] = res["optimized"]["solver"]["stability"]
    res["total_runtime_s"] = round(perf_counter() - started, 3)
    info["undeliverable"] = undeliverable
    info["prior_cost_inr"] = (prior_run["comparison"]["optimized_cost_inr"] if prior_run else None)
    res.update({"scenario": info, "scenario_changes": changes, "stale_plan": stale, "problem": p2.model_dump()})
    return res


def _event_reason(info: dict, p2: Problem, ch: dict) -> str:
    kind = info["type"]
    if ch["kind"] == "new":
        return "New urgent order inserted by the event."
    if ch["kind"] == "unscheduled":
        return "Unscheduled in the displayed plan under the event constraints."
    if not ch["moved"]:
        return "Unaffected by the event."
    old = ch["old"]
    if kind == "breakdown":
        if (old["machine_id"] == info["params"]["machine_id"] and
                old["start"] < info["at_min"] + int(info["params"]["duration_min"]) and old["end"] > info["at_min"]):
            return f"Machine {old['machine_id']} is down; its original slot is no longer available."
        return "Re-planned around the capacity lost on the failed machine."
    if kind == "price_spike":
        return "Re-sequenced under the new tariff. Compare this order's rate exposure and slack below."
    if kind == "urgent":
        return "Shifted to make room for the urgent order."
    if kind == "power_limit":
        return "Shifted so combined machine load stays under the new power limit."
    if kind == "impossible":
        return "Re-planned around the changed deadline."
    return "Re-optimised."
