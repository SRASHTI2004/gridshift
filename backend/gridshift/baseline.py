"""Deterministic earliest-feasible baseline (EDD list scheduling).

This is what a competent planner does without tariff information: take orders
in earliest-deadline-first order and place each on the eligible machine that
lets it finish soonest, honouring every hard constraint (release dates,
deadlines, availability, downtime, power cap, fixed jobs). It is NOT made
artificially expensive. Ties go to the lower-power machine, then machine order.
"""
from __future__ import annotations

from .grid import Grid


def build_baseline(grid: Grid) -> dict:
    n = grid.n
    nm = len(grid.problem.machines)
    busy = [bytearray(n) for _ in range(nm)]
    load = [0] * n
    out = []
    unscheduled = []

    def fits(m, j, s):
        d = grid.dur[j]
        if any(busy[m][s:s + d]):
            return False
        pw = grid.pw[m]
        for t in range(s, s + d):
            cap = grid.caps[t]
            if cap is not None and load[t] + pw > cap:
                return False
        return True

    def place(m, j, s):
        d = grid.dur[j]
        busy[m][s:s + d] = b"\x01" * d
        for t in range(s, s + d):
            load[t] += grid.pw[m]
        out.append({"job_id": grid.problem.jobs[j].id, "machine_id": grid.problem.machines[m].id,
                    "start": s * grid.slot})

    jobs = grid.problem.jobs
    order = sorted(range(len(jobs)), key=lambda j: (grid.due[j], grid.release[j], j))
    fixed = [j for j in order if jobs[j].fixed_machine is not None]
    free = [j for j in order if jobs[j].fixed_machine is None]

    for j in fixed:
        m = grid.midx[jobs[j].fixed_machine]
        opts = grid.options.get((j, m), [])
        if opts and fits(m, j, opts[0]):
            place(m, j, opts[0])
        else:
            unscheduled.append({"job_id": jobs[j].id, "reason": "fixed placement conflicts with constraints"})

    for j in free:
        best = None
        for mid in jobs[j].eligible_machines:
            m = grid.midx[mid]
            for s in grid.options[(j, m)]:
                if fits(m, j, s):
                    key = (s + grid.dur[j], grid.pw[m], m)
                    if best is None or key < best[0]:
                        best = (key, m, s)
                    break
        if best is None:
            unscheduled.append({"job_id": jobs[j].id,
                                "reason": "no eligible machine has a free slot that meets the deadline"})
        else:
            place(best[1], j, best[2])
    return {"assignments": out, "unscheduled": unscheduled, "complete": not unscheduled}
