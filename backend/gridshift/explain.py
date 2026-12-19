"""Evidence-based, job-level explanations. Every number comes from the validator's
per-job recomputation or from direct arithmetic on the input data."""
from __future__ import annotations

from typing import Optional

from .grid import Grid
from .models import COST_UNITS_PER_INR, DAY_MIN, Problem


def fmt_min(m: int) -> str:
    d, r = divmod(int(m), DAY_MIN)
    return f"D{d + 1} {r // 60:02d}:{r % 60:02d}"


def inr(units: int) -> float:
    return round(units / COST_UNITS_PER_INR, 2)


def tiers_for(rates: list[int]) -> tuple[dict[int, str], int, int]:
    lo, hi = min(rates), max(rates)
    out = {}
    for r in set(rates):
        if hi == lo:
            out[r] = "flat"
        else:
            f = (r - lo) / (hi - lo)
            out[r] = "high" if f >= 0.67 else ("low" if f <= 0.33 else "mid")
    return out, lo, hi


def tariff_segments(problem: Problem, rates: list[int]) -> list[dict]:
    tiers, _, _ = tiers_for(rates)

    def label_at(minute):
        for ov in reversed(problem.tariff.overrides):
            if ov.start_min <= minute < ov.end_min:
                return ov.label or "Override"
        tod = minute % DAY_MIN
        for p in problem.tariff.periods:
            if p.start_min <= tod < p.end_min:
                return p.label
        return ""

    segs = []
    start = 0
    for t in range(1, len(rates) + 1):
        if t == len(rates) or rates[t] != rates[start] or label_at(t) != label_at(start):
            segs.append({"start": start, "end": t, "rate_inr_kwh": rates[start] / 100,
                         "tier": tiers[rates[start]], "label": label_at(start)})
            start = t
    return segs


def _breakdown(rates: list[int], start: int, end: int) -> dict[int, int]:
    out: dict[int, int] = {}
    for t in range(start, end):
        out[rates[t]] = out.get(rates[t], 0) + 1
    return out


def isolated_best(grid: Grid, j: int) -> Optional[dict]:
    best = None
    for mid in grid.problem.jobs[j].eligible_machines:
        m = grid.midx[mid]
        for s in grid.options[(j, m)]:
            c = grid.cost(j, m, s)
            if best is None or c < best[0]:
                best = (c, mid, s * grid.slot)
    if best is None:
        return None
    return {"cost_inr": inr(best[0]), "machine_id": best[1], "start": best[2]}


def explain_job(problem: Problem, grid: Grid, rates: list[int], old: Optional[dict], new: Optional[dict],
                context: str = "optimize") -> dict:
    """old/new are schedule entries (see service.entry). Either may be None."""
    jid = (new or old)["job_id"]
    job = next(j for j in problem.jobs if j.id == jid)
    j = grid.jidx[jid]
    mach = {m.id: m for m in problem.machines}
    iso = isolated_best(grid, j)
    res = {"job_id": jid, "name": job.name, "old": old, "new": new, "isolated_best": iso,
           "moved": False, "kind": "unscheduled", "delta_cost_inr": None, "facts": [], "summary": "",
           "tariff_breakdown": []}
    if old and new:
        moved_t = old["start"] != new["start"]
        moved_m = old["machine_id"] != new["machine_id"]
        res["moved"] = moved_t or moved_m
        res["kind"] = "both" if moved_t and moved_m else ("time" if moved_t else ("machine" if moved_m else "unchanged"))
        res["delta_cost_inr"] = round(new["cost_inr"] - old["cost_inr"], 2)
        bo = _breakdown(rates, old["start"], old["end"])
        bn = _breakdown(rates, new["start"], new["end"])
        for r in sorted(set(bo) | set(bn)):
            res["tariff_breakdown"].append({"rate_inr_kwh": r / 100, "minutes_old": bo.get(r, 0), "minutes_new": bn.get(r, 0)})
        facts = res["facts"]
        if res["moved"]:
            facts.append(f"Was {old['machine_id']} at {fmt_min(old['start'])}-{fmt_min(old['end'])}, avg ₹{old['avg_rate']:.2f}/kWh, cost ₹{old['cost_inr']:.2f}.")
            facts.append(f"Now {new['machine_id']} at {fmt_min(new['start'])}-{fmt_min(new['end'])}, avg ₹{new['avg_rate']:.2f}/kWh, cost ₹{new['cost_inr']:.2f}.")
            # why: constraints that invalidated the old slot
            m_old = mach[old["machine_id"]]
            blocked = [d for d in m_old.downtimes if old["start"] < d.end and d.start < old["end"]]
            if blocked:
                d = blocked[0]
                facts.append(f"Original slot overlaps downtime of {m_old.name} ({fmt_min(d.start)}-{fmt_min(d.end)}{', ' + d.reason if d.reason else ''}).")
            if old["start"] < job.earliest_start:
                facts.append(f"Original start is before the job's earliest start ({fmt_min(job.earliest_start)}).")
            if old["machine_id"] != new["machine_id"]:
                facts.append(f"Machine power {m_old.power_kw:g} kW → {mach[new['machine_id']].power_kw:g} kW.")
            facts.append(f"Deadline {fmt_min(job.deadline)}: slack {old['slack_min']} → {new['slack_min']} min (still met).")
            d = res["delta_cost_inr"]
            if d < 0:
                res["summary"] = (f"Moved to cheaper electricity: this order now costs ₹{-d:.2f} less "
                                  f"(avg ₹{old['avg_rate']:.2f} → ₹{new['avg_rate']:.2f}/kWh).")
            elif d > 0:
                res["summary"] = (f"Moved to make room for other orders: this order alone costs ₹{d:.2f} more, "
                                  "but the plan as a whole is cheaper or forced by a constraint.")
            else:
                res["summary"] = "Moved at equal cost for this order, to free capacity or satisfy a constraint."
            if blocked:
                res["summary"] = "Forced move: " + facts[2 if len(facts) > 2 else -1]
        else:
            res["summary"] = "Unchanged: same machine and start time."
            facts.append(f"Deadline slack {new['slack_min']} min.")
            if iso:
                facts.append(f"Cheapest placement for this order in isolation: ₹{iso['cost_inr']:.2f} on {iso['machine_id']} at {fmt_min(iso['start'])}; this plan pays ₹{new['cost_inr']:.2f}.")
    elif new and not old:
        res["kind"] = "new"
        res["summary"] = "Newly scheduled order."
        res["facts"].append(f"Placed on {new['machine_id']} at {fmt_min(new['start'])}, cost ₹{new['cost_inr']:.2f}, slack {new['slack_min']} min.")
    elif old and not new:
        res["kind"] = "unscheduled"
        res["summary"] = "Cannot be delivered under the current constraints."
    return res
