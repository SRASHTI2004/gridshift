"""Discretise a Problem onto a slot grid used by the baseline and optimiser."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from math import gcd
from typing import Optional

from .models import DAY_MIN, Problem, x100

MAX_SLOTS = 1200
MAX_OPTIONS = 200_000
MAX_COVERAGE = int(os.environ.get("GRIDSHIFT_MAX_COVERAGE", "1000000"))


class GridError(ValueError):
    pass


def auto_slot_minutes(problem: Problem) -> int:
    g = problem.horizon_min
    vals = [problem.horizon_min]
    for p in problem.tariff.periods:
        vals += [p.start_min, p.end_min]
    for o in problem.tariff.overrides:
        vals += [o.start_min, o.end_min]
    for m in problem.machines:
        vals.append(m.available_from)
        if m.available_until is not None:
            vals.append(m.available_until)
        for d in m.downtimes:
            vals += [d.start, d.end]
    for j in problem.jobs:
        vals += [j.duration_min, j.earliest_start, j.deadline]
        if j.fixed_start is not None:
            vals.append(j.fixed_start)
    vals.extend(c.at_min for c in problem.power_cap_changes)
    vals.append(problem.deadline_buffer_min)
    if problem.restrict_night:
        vals.extend([360, 1320])
    for v in vals:
        g = gcd(g, int(v))
    return max(g, 1)


@dataclass
class Grid:
    problem: Problem
    slot: int
    n: int
    rate: list[int]           # INR/kWh x100 per slot
    prefix: list[int]         # prefix sums of rate
    midx: dict[str, int]
    jidx: dict[str, int]
    pw: list[int]             # kW x100 per machine
    dur: list[int]            # slots per job
    release: list[int]        # earliest start slot
    due: list[int]            # deadline slot (exclusive end bound)
    down_prefix: list[list[int]]   # per machine prefix sum of unavailable slots
    caps: list[Optional[int]] = field(default_factory=list)
    options: dict = field(default_factory=dict)  # (j,m) -> list of start slots

    def cost(self, j: int, m: int, s: int) -> int:
        return self.pw[m] * self.slot * (self.prefix[s + self.dur[j]] - self.prefix[s])

    def machine_up(self, m: int, s: int, d: int) -> bool:
        p = self.down_prefix[m]
        return p[s + d] - p[s] == 0

    def start_options(self, j: int, m: int) -> list[int]:
        return self.options[(j, m)]


def build_grid(problem: Problem) -> Grid:
    slot = auto_slot_minutes(problem)
    n = problem.horizon_min // slot
    if n > MAX_SLOTS:
        raise GridError(
            f"Time grid too fine: {n} slots of {slot} min (max {MAX_SLOTS}). "
            "Use times that are multiples of a coarser unit (e.g. 15 or 30 minutes).")
    # per-slot rate (tariff boundaries are slot aligned by construction)
    rate = []
    for k in range(n):
        minute = k * slot
        r = None
        for ov in reversed(problem.tariff.overrides):
            if ov.start_min <= minute < ov.end_min:
                r = x100(ov.rate_inr_kwh, "rate")
                break
        if r is None:
            tod = minute % DAY_MIN
            for p in problem.tariff.periods:
                if p.start_min <= tod < p.end_min:
                    r = x100(p.rate_inr_kwh, "rate")
                    break
        rate.append(r)
    prefix = [0]
    for r in rate:
        prefix.append(prefix[-1] + r)
    midx = {m.id: i for i, m in enumerate(problem.machines)}
    jidx = {j.id: i for i, j in enumerate(problem.jobs)}
    pw = [x100(m.power_kw, "power") for m in problem.machines]
    dur = [j.duration_min // slot for j in problem.jobs]
    release = [j.earliest_start // slot for j in problem.jobs]
    due = [(j.deadline - problem.deadline_buffer_min) // slot for j in problem.jobs]
    down_prefix = []
    for m in problem.machines:
        bad = [0] * n
        a0 = m.available_from // slot
        a1 = n if m.available_until is None else m.available_until // slot
        for t in range(n):
            clock = (t * slot) % DAY_MIN
            if t < a0 or t >= a1 or (problem.restrict_night and not 360 <= clock < 1320):
                bad[t] = 1
        for d in m.downtimes:
            for t in range(max(0, d.start // slot), min(n, d.end // slot)):
                bad[t] = 1
        p = [0]
        for b in bad:
            p.append(p[-1] + b)
        down_prefix.append(p)
    cap = x100(problem.power_cap_kw, "cap") if problem.power_cap_kw is not None else None
    caps = [cap] * n
    for change in problem.power_cap_changes:
        k = change.at_min // slot
        caps[k:] = [x100(change.power_cap_kw, "cap")] * (n - k)
    g = Grid(problem, slot, n, rate, prefix, midx, jidx, pw, dur, release, due, down_prefix, caps)
    option_count = coverage = 0
    for j, job in enumerate(problem.jobs):
        for mid in job.eligible_machines:
            m = midx[mid]
            if job.fixed_machine is not None:
                cand = [job.fixed_start // slot] if mid == job.fixed_machine else []
            else:
                cand = range(release[j], due[j] - dur[j] + 1)
            blocked = [0]
            for cap in caps:
                blocked.append(blocked[-1] + (cap is not None and pw[m] > cap))
            opts = []
            for s in cand:
                if s < 0 or s + dur[j] > n:
                    continue
                if s < release[j] or s + dur[j] > due[j]:
                    continue
                if not g.machine_up(m, s, dur[j]):
                    continue
                if blocked[s + dur[j]] != blocked[s]:
                    continue
                option_count += 1
                coverage += dur[j]
                if option_count > MAX_OPTIONS or coverage > MAX_COVERAGE:
                    raise GridError("Model exceeds the placement or sparse-matrix budget. Shorten the horizon, coarsen times or reduce orders.")
                opts.append(s)
            g.options[(j, m)] = opts
    return g
