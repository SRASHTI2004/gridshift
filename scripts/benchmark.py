"""Reproducible benchmark. Usage: python scripts/benchmark.py  (prints a Markdown table)."""
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from gridshift import fixtures, scenarios, service  # noqa: E402


def row(name, r, wall):
    c, o = r["comparison"], r["optimized"]
    s, m = o["solver"], o["metrics"]
    bl = r["baseline"]
    viol = "n/a"
    if o["validation"]:
        viol = sum(len(x["violations"]) for x in o["validation"]["checks"])
    done = f"{m['on_time']}/{m['jobs_total']}" if m else f"0/{len(r['jobs'])}"
    if r.get("partial_plan"):
        done = f"{len(r['partial_plan']['delivered'])}/{len(r['jobs'])} (partial)"
    f = lambda v: "n/a" if v is None else f"{v:,.2f}"
    return (f"| {name} | {len(r['jobs'])} | {len(r['machines'])} | {s['slot_min']} | {s['variables']} | {s['status']} | "
            f"{f(s['search_runtime_s'])} | {s['runtime_s']:.2f} | {wall:.2f} | {f(c['baseline_cost_inr'])} | {f(c['optimized_cost_inr'])} | "
            f"{f(c['savings_inr'])} | {'n/a' if c['savings_pct'] is None else str(c['savings_pct']) + '%'} | {done} | "
            f"{viol} | {'yes' if bl['valid'] else 'no'} |")


def main():
    print(f"Environment: Python {platform.python_version()}, {platform.system()} {platform.release()}, "
          f"solver backend HiGHS via SciPy (search target 15 s)\n")
    print("| Case | Jobs | Machines | Slot (min) | Binary vars | Status | Search call s | Solve stage s | Wall s | Baseline INR | Optimized INR | Savings INR | Savings % | On time | Violations | Baseline valid |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    demo_plan = None
    for fid in ["hand", "no_savings", "demo", "infeasible", "large"]:
        t = time.perf_counter()
        r = service.run(fixtures.get(fid))
        print(row(fid, r, time.perf_counter() - t), flush=True)
        if fid == "demo":
            demo_plan = r["recommended_schedule"]
    t = time.perf_counter()
    r = service.run(fixtures.large_synthetic(seed=11, n_jobs=40, n_machines=6))
    print(row("large40 (seed 11)", r, time.perf_counter() - t), flush=True)
    event_info = []
    for k in ["price_spike", "breakdown", "urgent", "power_limit", "impossible"]:
        t = time.perf_counter()
        r = scenarios.run_scenario(fixtures.demo_factory(), k, prior=demo_plan)
        print(row(f"demo + {k}", r, time.perf_counter() - t), flush=True)
        ev = r["scenario"]
        event_info.append(
            f"- {k}: {len(ev['affected'])} affected; restart loss INR {ev['sunk_cost_inr']:.2f}; "
            f"move tie-break {ev['stability'] or 'unresolved or not run'}."
        )
    print("\n" + "\n".join(event_info))
    from gridshift.api import ResilienceIn, resilience
    print("\n| Buffer (min) | Night blocked | Status | Cost INR | Difference INR | On time | Min slack (min) | Zero slack |")
    print("|---|---|---|---|---|---|---|---|")
    for point in resilience(ResilienceIn(problem=fixtures.demo_factory()))["rows"]:
        m = point["metrics"] or {}
        cost = m.get("total_cost_inr")
        delta = point["delta_cost_inr"]
        on_time = f"{m['on_time']}/{m['jobs_total']}" if m else "n/a"
        print(f"| {point['buffer_min']} | {point['restrict_night']} | {point['status']} | "
              f"{cost if cost is not None else 'n/a'} | {delta if delta is not None else 'n/a'} | "
              f"{on_time} | {m.get('min_slack_min', 'n/a')} | {m.get('zero_slack_orders', 'n/a')} |", flush=True)


if __name__ == "__main__":
    main()
