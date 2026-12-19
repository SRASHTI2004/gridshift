"""Cost-minimising scheduler.

Model (time-indexed, exact): binary x[j,m,s] = job j starts at slot s on machine m.
  * every job exactly once            (sum over m,s of x = 1)
  * machine non-overlap               (for each machine & slot, at most one running job)
  * facility power cap                (sum of running machine kW <= cap in every slot)
  * release / deadline / downtime / availability / fixed jobs are enforced by only
    creating variables for feasible (job, machine, start) triples.
Objective: integer cost units (kW*100 * rate*100 * minutes), divided by their gcd.

Backends: Google OR-Tools CP-SAT when installed (optional), otherwise HiGHS MILP
(via SciPy). Both solve the same model. Results are always re-verified by the
independent validator in service.py before being reported.
"""
from __future__ import annotations

import os
import time
from itertools import combinations
from math import gcd
from typing import Optional

from .grid import Grid

try:  # optional dependency
    from ortools.sat.python import cp_model  # type: ignore
    HAVE_ORTOOLS = True
except Exception:  # pragma: no cover - depends on environment
    cp_model = None
    HAVE_ORTOOLS = False

MAX_VARS = 200_000


def available_backends() -> list[str]:
    return (["cpsat"] if HAVE_ORTOOLS else []) + ["highs"]


def _variables(grid: Grid):
    vs = []
    for (j, m), opts in grid.options.items():
        for s in opts:
            vs.append((j, m, s))
    vs.sort()
    return vs


def solve(grid: Grid, time_limit_s: float = 20.0, backend: str = "auto",
          partial: bool = False, prior: list[dict] | None = None) -> dict:
    """Return dict(status, assignments, objective_units, bound_units, gap, runtime_s, backend, message, n_vars)."""
    t0 = time.perf_counter()
    nj = len(grid.problem.jobs)
    vs = _variables(grid)
    base = {"backend": None, "n_vars": len(vs), "assignments": [], "objective_units": None,
            "bound_units": None, "gap": None, "message": "", "partial": partial}
    if len(vs) > MAX_VARS:
        return {**base, "status": "ERROR", "runtime_s": 0.0,
                "message": f"Model too large ({len(vs)} variables > {MAX_VARS}). Coarsen the time grid."}
    has = [False] * nj
    for j, _, _ in vs:
        has[j] = True
    missing = [job.id for j, job in enumerate(grid.problem.jobs)
               if not has[j] and (not partial or job.fixed_machine is not None)]
    if missing:
        return {**base, "status": "INFEASIBLE", "backend": "presolve", "runtime_s": time.perf_counter() - t0,
                "message": "No feasible machine/start exists for: " + ", ".join(missing)}
    if not vs:
        return {**base, "status": "INFEASIBLE" if not partial else "OPTIMAL", "backend": "presolve",
                "runtime_s": time.perf_counter() - t0, "message": "No feasible placements."}

    choice = backend
    if choice == "auto":
        choice = os.environ.get("GRIDSHIFT_SOLVER", "highs")
    if choice == "cpsat" and not HAVE_ORTOOLS:
        choice = "highs"
    if choice == "cpsat":
        try:
            r = _solve_cpsat(grid, vs, time_limit_s, partial)
            r.update({"backend": "cpsat", "n_vars": len(vs), "partial": partial})
            r["runtime_s"] = time.perf_counter() - t0
            return r
        except Exception as exc:  # fall back, but say so
            r = _solve_highs(grid, vs, time_limit_s, partial, prior)
            r.update({"backend": "highs", "n_vars": len(vs), "partial": partial,
                      "message": f"CP-SAT failed ({exc}); used HiGHS fallback. " + r.get("message", "")})
            r["runtime_s"] = time.perf_counter() - t0
            return r
    r = _solve_highs(grid, vs, time_limit_s, partial, prior)
    r.update({"backend": "highs", "n_vars": len(vs), "partial": partial})
    r["runtime_s"] = time.perf_counter() - t0
    return r


def _costs(grid: Grid, vs):
    return [grid.cost(j, m, s) for j, m, s in vs]


def _assignments(grid: Grid, vs, chosen):
    return [{"job_id": grid.problem.jobs[j].id, "machine_id": grid.problem.machines[m].id,
             "start": s * grid.slot} for (j, m, s) in chosen]


def _solve_highs(grid: Grid, vs, time_limit_s: float, partial: bool, prior: list[dict] | None) -> dict:
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp
    from scipy.sparse import coo_matrix

    nj, nm, n = len(grid.problem.jobs), len(grid.problem.machines), grid.n
    V = len(vs)
    cost = _costs(grid, vs)
    g = 0
    for c in cost:
        g = gcd(g, c)
    g = g or 1
    reduced = [c // g for c in cost]
    mx = [0] * nj
    for (j, _, _), c in zip(vs, reduced):
        mx[j] = max(mx[j], c)
    cost_bound = sum(mx)
    if max(cost_bound, (cost_bound + 1) * nj if partial else 0) > 2**52:
        raise ValueError("Scaled objective exceeds the safe integer range for HiGHS. Reduce input magnitudes or coarsen the time grid.")
    cs = np.array(reduced, dtype=float)
    obj = cs - (cost_bound + 1) if partial else cs

    # assignment rows
    ar = np.array([v[0] for v in vs])
    A_assign = coo_matrix((np.ones(V), (ar, np.arange(V))), shape=(nj, V)).tocsr()
    total_power = sum(grid.pw)
    cap_active = [cap is not None and cap < total_power for cap in grid.caps]
    rows, cols, cap_rows, cap_cols, cap_data = [], [], [], [], []
    for i, (j, m, s) in enumerate(vs):
        d = grid.dur[j]
        base_row = m * n
        pwv = grid.pw[m]
        for t in range(s, s + d):
            rows.append(base_row + t)
            cols.append(i)
            if cap_active[t]:
                cap_rows.append(t)
                cap_cols.append(i)
                cap_data.append(pwv)
    rows = np.array(rows)
    cols = np.array(cols)
    coverage = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(nm * n, V)).tocsr()
    required = [int(not partial or job.fixed_machine is not None) for job in grid.problem.jobs]
    constraints = [LinearConstraint(A_assign, required, 1)]
    multi = np.bincount(rows, minlength=nm * n) > 1
    if multi.any():
        constraints.append(LinearConstraint(coverage[multi], -np.inf, 1))
    if cap_data:
        A_c = coo_matrix((np.array(cap_data, dtype=float), (np.array(cap_rows), np.array(cap_cols))), shape=(n, V)).tocsr()
        constraints.append(LinearConstraint(A_c, -np.inf, [cap if active else np.inf for cap, active in zip(grid.caps, cap_active)]))
        # A minimal set of machines whose combined draw exceeds the cap cannot all run together.
        # These redundant, unit-coefficient rows tighten the relaxation for small factory demos.
        if nm <= 6 and len(rows) <= 150_000:
            caps = sorted({cap for cap, active in zip(grid.caps, cap_active) if active})
            for cap in caps:
                slots = np.flatnonzero(np.array([limit == cap for limit in grid.caps]))
                for size in range(2, nm + 1):
                    for machines in combinations(range(nm), size):
                        powers = [grid.pw[m] for m in machines]
                        total = sum(powers)
                        if not total - min(powers) <= cap < total:
                            continue
                        cover = coverage[machines[0] * n + slots]
                        for machine in machines[1:]:
                            cover = cover + coverage[machine * n + slots]
                        nontrivial = cover.getnnz(axis=1) >= size
                        if nontrivial.any():
                            constraints.append(LinearConstraint(cover[nontrivial], -np.inf, size - 1))

    binaries = np.ones(V)
    bounds = Bounds(0, 1)

    def search(objective, rows, allowance):
        return milp(c=objective, constraints=rows, integrality=binaries, bounds=bounds,
                    options={"time_limit": allowance, "mip_rel_gap": 0.0, "disp": False})

    started = time.perf_counter()
    res = search(obj, constraints, float(time_limit_s))
    primary_runtime = time.perf_counter() - started
    selected = np.flatnonzero(res.x > 0.5) if res.x is not None else []
    stability = None
    remaining = min(3.0, time_limit_s - primary_runtime)
    if prior and not partial and res.status == 0 and len(selected) and remaining > 0.1:
        placements = {a["job_id"]: (a["machine_id"], a["start"]) for a in prior}
        moved = np.array([
            float(grid.problem.jobs[j].id in placements and
                  placements[grid.problem.jobs[j].id] != (grid.problem.machines[m].id, slot * grid.slot))
            for j, m, slot in vs
        ])
        if moved[selected].sum():
            exact_cost = sum(cost[i] for i in selected)
            cost_row = LinearConstraint(coo_matrix(cs.reshape(1, V)).tocsr(), exact_cost // g, exact_cost // g)
            stable = search(moved, [*constraints, cost_row], remaining)
            stability = "unresolved"
            if stable.x is not None and stable.status in (0, 1):
                candidate = np.flatnonzero(stable.x > 0.5)
                if sum(cost[i] for i in candidate) == exact_cost and moved[candidate].sum() <= moved[selected].sum():
                    selected = candidate
                    stability = "minimum_moves" if stable.status == 0 else "best_found"
        else:
            stability = "minimum_moves"
    out = {"assignments": [], "objective_units": None, "bound_units": None, "gap": None, "message": res.message,
           "search_runtime_s": time.perf_counter() - started, "stability": stability}
    if res.status == 0 and res.x is not None:
        status = "OPTIMAL"
    elif res.status == 1 and res.x is not None:
        status = "FEASIBLE"
    elif res.status == 1:
        status = "UNKNOWN"
    elif res.status == 2:
        status = "INFEASIBLE"
    else:
        status = "ERROR"
    out["status"] = status
    if res.x is not None and status in ("OPTIMAL", "FEASIBLE"):
        chosen = [vs[i] for i in selected]
        out["assignments"] = _assignments(grid, vs, chosen)
        out["objective_units"] = sum(cost[i] for i in selected)
        if not partial:
            bound = getattr(res, "mip_dual_bound", None)
            if bound is not None and np.isfinite(bound):
                out["bound_units"] = int(np.floor(bound + 1e-6)) * g
            gap = getattr(res, "mip_gap", None)
            out["gap"] = float(gap) if gap is not None and np.isfinite(gap) else None
            if status == "OPTIMAL":
                out["gap"] = 0.0
                out["bound_units"] = out["objective_units"]
    return out


def _solve_cpsat(grid: Grid, vs, time_limit_s: float, partial: bool) -> dict:  # pragma: no cover
    model = cp_model.CpModel()
    n = grid.n
    nj = len(grid.problem.jobs)
    x = [model.NewBoolVar(f"x{i}") for i in range(len(vs))]
    by_job = [[] for _ in range(nj)]
    cover = {}
    capcover = [[] for _ in range(n)]
    cost = _costs(grid, vs)
    for i, (j, m, s) in enumerate(vs):
        by_job[j].append(x[i])
        for t in range(s, s + grid.dur[j]):
            cover.setdefault((m, t), []).append(x[i])
            capcover[t].append((grid.pw[m], x[i]))
    for j in range(nj):
        if partial and grid.problem.jobs[j].fixed_machine is None:
            model.AddAtMostOne(by_job[j])
        else:
            model.AddExactlyOne(by_job[j])
    for lits in cover.values():
        if len(lits) > 1:
            model.AddAtMostOne(lits)
    for t, cap in enumerate(grid.caps):
        if cap is not None and cap < sum(p for p, _ in capcover[t]):
            model.Add(sum(p * v for p, v in capcover[t]) <= cap)
    if partial:
        mx = [0] * nj
        for (j, _, _), c in zip(vs, cost):
            mx[j] = max(mx[j], c)
        big = sum(mx) + 1
        model.Minimize(sum(c * v for c, v in zip(cost, x)) - big * sum(x))
    else:
        model.Minimize(sum(c * v for c, v in zip(cost, x)))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_s)
    solver.parameters.num_workers = 4
    solver.parameters.random_seed = 1
    started = time.perf_counter()
    st = solver.Solve(model)
    out = {"assignments": [], "objective_units": None, "bound_units": None, "gap": None, "message": solver.StatusName(st),
           "search_runtime_s": time.perf_counter() - started}
    if st == cp_model.OPTIMAL:
        out["status"] = "OPTIMAL"
    elif st == cp_model.FEASIBLE:
        out["status"] = "FEASIBLE"
    elif st == cp_model.INFEASIBLE:
        out["status"] = "INFEASIBLE"
    elif st == cp_model.UNKNOWN:
        out["status"] = "UNKNOWN"
    else:
        out["status"] = "ERROR"
    if out["status"] in ("OPTIMAL", "FEASIBLE"):
        chosen = [vs[i] for i in range(len(vs)) if solver.Value(x[i])]
        out["assignments"] = _assignments(grid, vs, chosen)
        out["objective_units"] = sum(cost[i] for i in range(len(vs)) if solver.Value(x[i]))
        if not partial:
            out["bound_units"] = int(solver.BestObjectiveBound()) if out["status"] == "FEASIBLE" else out["objective_units"]
            out["gap"] = 0.0 if out["status"] == "OPTIMAL" else None
    return out
