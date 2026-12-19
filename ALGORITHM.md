# Algorithm

## Inputs
- **Tariff**: a daily cycle of periods tiling 00:00–24:00, each with a rate in ₹/kWh, repeated every day of the horizon. Optional dated **overrides** (used by the price-spike scenario) take precedence.
- **Machines**: power in kW (constant draw while running), availability window, downtime windows.
- **Jobs**: duration, eligible machines, earliest start, hard deadline (job must *end* by it), optional fixed machine and start.
- **Facility power cap** (optional): the sum of running machines' kW must stay at or below it at every minute.

## Exact integer cost
Energy (kWh) = P (kW) × t (h). The cost of running on machine *m* from minute *s* to *e* is

  cost = Σ over minutes t in [s, e) of P_m × rate(t) / 60

Kilowatts and rates are restricted to 2 decimals, so cost is computed exactly in integer **cost units**:

  units = (P × 100) × (rate × 100) × minutes,  ₹ = units / 600,000

A job crossing a tariff boundary is charged minute by minute at each period's rate. No average rate is used. The validator does this sum literally over minutes. The optimiser uses a prefix sum over slots, and the slot size divides every boundary, so both give identical integers (tested in `test_grid_cost_matches_validator_everywhere`).

## Time grid
Slot length = GCD of the horizon, all tariff boundaries, downtimes, availabilities, durations, release dates, deadlines and fixed starts. Every event lands on a slot boundary, so the discrete model has no rounding error. For the demo the slot is 30 min.

## Baseline (deterministic, not artificially expensive)
This is the plan a competent planner would make without tariff information:
1. Place fixed or already-started jobs.
2. Take the remaining jobs in earliest-deadline-first order (ties broken by release date, then input order).
3. Put each job on the eligible machine where it **finishes earliest**, at the earliest slot respecting release, deadline, availability, downtime, machine occupancy and the power cap. Ties go to the lower-power machine.

If the greedy cannot place a job, the baseline is **invalid**, and no savings percentage is shown.

## Optimised model (time-indexed, exact)
Binary x[j,m,s] is created only for feasible triples (release ≤ s, s + d_j ≤ deadline, machine up for the whole interval, P_m ≤ cap, fixed jobs restricted to their slot).

```
minimise   Σ c[j,m,s] · x[j,m,s]                       (integer cost units ÷ their GCD)
subject to Σ_{m,s} x[j,m,s] = 1               ∀ j       (scheduled exactly once)
           Σ_{j,s: s ≤ t < s+d_j} x[j,m,s] ≤ 1  ∀ m,t     (no overlap; non-preemptive)
           Σ_{j,m,s: s ≤ t < s+d_j} P_m x[j,m,s] ≤ Cap  ∀ t (facility power cap)
```
- **HiGHS** (SciPy `milp`, `mip_rel_gap = 0`, time limit). Status mapping: 0 → OPTIMAL, time limit with incumbent → FEASIBLE, time limit without one → UNKNOWN, 2 → INFEASIBLE, anything else → ERROR.
- **CP-SAT** (same model with `AddExactlyOne`/`AddAtMostOne`, 4 workers, fixed seed). Available by explicit selection when OR-Tools is installed. Not exercised in this build environment.
- Before solving, a job with no feasible triple is reported as INFEASIBLE immediately, with its id.

## Honesty rules in `service.py`
- Savings are shown only if the baseline and the optimized schedule **both pass the independent validator**.
- If an incumbent is costlier than the baseline (possible only under a time limit), the baseline is recommended and savings are reported as **0**.
- FEASIBLE is always labelled "not proven optimal". OPTIMAL means HiGHS proved a zero gap.
- A solver output that fails validation becomes status ERROR and is not shown as a plan.

## Disruptions
At event time T, using the current plan:
- Jobs that ended by T are frozen (completed).
- Jobs running at T are frozen if their machine is healthy. On a **broken** machine they are interrupted, restart from scratch (non-preemptive), and the energy already used is reported as sunk cost.
- All other jobs get earliest start = max(original, T).
- The event is then applied: dated tariff overrides (spike), a downtime window (breakdown), a new urgent job eligible on all machines, a new cap, or a new deadline. The model is re-solved, and the old plan is re-costed and re-validated under the new conditions.
- In the UI, an infeasible event is **not committed**. The last feasible plan remains the working plan until a fix is applied.

## Infeasibility diagnosis (`diagnose.py`)
1. Per job, the earliest possible finish on an empty factory, found by direct scan over eligible machines, downtime and availability. If that finish is after the deadline, the job is reported with the blocking downtime windows. The same applies if every eligible machine exceeds the power cap.
2. Proposed fix: move such deadlines to their earliest possible finish (and/or raise the cap). The fix is **re-solved** and labelled "Validated by solver run" only if the solver finds a feasible schedule. Otherwise it is labelled "necessary but not sufficient".
3. If every job fits alone, the conflict is shared capacity. GridShift then tests removing the power cap and probes up to four cap candidates, or bisects a uniform deadline extension, with every candidate checked by a solver run.
4. A partial solve maximises the number of delivered orders (then minimises cost), so the manager sees exactly which orders can still ship.

## Assumptions and limits
- Constant power draw per machine while running, and zero idle draw. Demand charges (₹/kVA) are not modelled.
- Optional daytime-only operation means jobs must fit within 06:00–22:00 on one day. Machine-specific restrictions can be represented as availability or downtime.
- Setup times and sequence-dependent changeovers are not modelled.

## Policy, stability and elapsed time

The deadline buffer constrains all jobs to end by the original deadline minus the selected number of minutes. Slack is still reported relative to the original deadline. Both policies apply to fixed work, the fair baseline and independent validation. The slot GCD also includes the selected buffer, daily operating boundaries when enabled and the effective minute of every dated power cap.

For grid exactness, retain the ordering of job endpoints and time boundaries in a feasible schedule, including coincident endpoints where capacity requires it. This preserves resource feasibility. Each job's cost is linear inside the resulting region. The remaining constraints are differences of times with aligned bounds, so the region has slot-aligned vertices. An optimum can therefore be represented on the grid under constant power, piecewise-constant tariffs and non-preemption.

After HiGHS proves minimum energy cost, a second bounded search can minimize changed machine/start pairs under equality to that exact cost. The first plan is retained unless the second solution preserves integer cost and does at least as well on changed placements. Equivalent solutions can still tie on both objectives.

The solver search target can overrun during internal work. Search-call wall time, solve-stage time including model preparation, and total server time are measured separately. The total additionally includes validation, explanations, and when applicable diagnosis, partial scheduling or an internally generated starting plan.

A power-cap event constrains all machine load from its effective minute. A breakdown retains locked healthy work, restarts interrupted orders and carries previously spent energy cost separately from the scheduling objective.
