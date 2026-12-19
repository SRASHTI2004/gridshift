"""Synthetic, clearly-simulated fixture datasets. Nothing here is real customer or utility data."""
from __future__ import annotations

import random

from .models import Problem

SIM_NOTE = "SIMULATED DATA: fictional facility and illustrative tariff, not a real utility schedule."


def _tariff_indian_tou():
    # Illustrative time-of-use shape (night rebate, morning and evening peaks). INR/kWh, simulated.
    return {"periods": [
        {"start_min": 0, "end_min": 360, "rate_inr_kwh": 4.80, "label": "Off-peak night"},
        {"start_min": 360, "end_min": 540, "rate_inr_kwh": 7.20, "label": "Normal"},
        {"start_min": 540, "end_min": 720, "rate_inr_kwh": 9.60, "label": "Morning peak"},
        {"start_min": 720, "end_min": 1080, "rate_inr_kwh": 7.20, "label": "Normal"},
        {"start_min": 1080, "end_min": 1320, "rate_inr_kwh": 11.40, "label": "Evening peak"},
        {"start_min": 1320, "end_min": 1440, "rate_inr_kwh": 4.80, "label": "Off-peak night"},
    ]}


def demo_factory() -> Problem:
    machines = [
        {"id": "M1", "name": "Induction Furnace F1", "power_kw": 90},
        {"id": "M2", "name": "Hydraulic Press P1", "power_kw": 55,
         "downtimes": [{"start": 780, "end": 900, "reason": "Planned lubrication / die change"}]},
        {"id": "M3", "name": "CNC Line A", "power_kw": 38},
        {"id": "M4", "name": "CNC Line B", "power_kw": 38},
    ]
    J = lambda i, n, d, el, e, dl: {"id": i, "name": n, "duration_min": d, "eligible_machines": el,
                                    "earliest_start": e, "deadline": dl}
    jobs = [
        J("J01", "Gear housing castings (melt)", 240, ["M1"], 360, 2040),
        J("J02", "Pump body castings (melt)", 180, ["M1"], 360, 1740),
        J("J03", "Flange forgings (heat)", 210, ["M1"], 480, 2280),
        J("J04", "Bearing cap pressing", 120, ["M2"], 360, 1500),
        J("J05", "Bracket stamping", 90, ["M2"], 360, 1320),
        J("J06", "Hub pressing", 150, ["M2"], 600, 2100),
        J("J07", "Shaft machining", 180, ["M3", "M4"], 360, 1380),
        J("J08", "Valve body machining", 240, ["M3", "M4"], 360, 1620),
        J("J09", "Cover plate milling", 120, ["M3", "M4"], 420, 1800),
        J("J10", "Rotor machining", 210, ["M3", "M4"], 480, 2160),
        J("J11", "Spindle turning", 150, ["M3", "M4"], 360, 2400),
        J("J12", "Housing boring", 180, ["M4"], 540, 1980),
        J("J13", "Pinion hobbing", 150, ["M3", "M4"], 360, 1500),
        J("J14", "Clutch plate finishing", 120, ["M2", "M3", "M4"], 480, 2400),
    ]
    return Problem(
        name="Malwa Precision Castings (simulated)",
        description=SIM_NOTE + " Two-day plan for a fictional foundry and machining shop.",
        horizon_min=2880, machines=machines, jobs=jobs, tariff=_tariff_indian_tou(), power_cap_kw=170)


def hand_example() -> Problem:
    """Small enough to verify on paper. See ALGORITHM.md."""
    return Problem(
        name="Hand-verifiable example (simulated)",
        description=SIM_NOTE + " One 10 kW machine, rate 8.00 before noon and 4.00 after. "
                    "Optimal: both jobs after noon = 10 kW x 5 h x 4.00 = 200.00 INR. EDD baseline from 00:00 = 400.00 INR.",
        horizon_min=1440,
        machines=[{"id": "M1", "name": "Machine 1 (10 kW)", "power_kw": 10}],
        jobs=[{"id": "A", "name": "Job A (2 h)", "duration_min": 120, "eligible_machines": ["M1"], "earliest_start": 0, "deadline": 1440},
              {"id": "B", "name": "Job B (3 h)", "duration_min": 180, "eligible_machines": ["M1"], "earliest_start": 0, "deadline": 1440}],
        tariff={"periods": [{"start_min": 0, "end_min": 720, "rate_inr_kwh": 8.0, "label": "High"},
                            {"start_min": 720, "end_min": 1440, "rate_inr_kwh": 4.0, "label": "Low"}]})


def no_savings() -> Problem:
    """Flat tariff and identical machines: every feasible schedule costs the same."""
    machines = [{"id": "A1", "name": "Assembly Cell 1", "power_kw": 40}, {"id": "A2", "name": "Assembly Cell 2", "power_kw": 40}]
    jobs = [{"id": f"N{i}", "name": f"Assembly batch {i}", "duration_min": d, "eligible_machines": ["A1", "A2"],
             "earliest_start": 480, "deadline": 1200} for i, d in enumerate([120, 90, 150, 60, 120, 90], 1)]
    return Problem(
        name="Flat tariff: no savings possible (simulated)",
        description=SIM_NOTE + " Single flat rate and identical machines, so rescheduling cannot lower cost. The app must report INR 0.",
        horizon_min=1440, machines=machines, jobs=jobs,
        tariff={"periods": [{"start_min": 0, "end_min": 1440, "rate_inr_kwh": 7.0, "label": "Flat"}]})


def infeasible() -> Problem:
    """Genuinely infeasible: the only furnace is in maintenance inside the job's window."""
    machines = [{"id": "F1", "name": "Heat-treatment Furnace", "power_kw": 60,
                 "downtimes": [{"start": 420, "end": 540, "reason": "Emergency burner repair"}]},
                {"id": "L1", "name": "Lathe", "power_kw": 20}]
    jobs = [{"id": "X1", "name": "Case-hardening batch", "duration_min": 240, "eligible_machines": ["F1"], "earliest_start": 360, "deadline": 600},
            {"id": "X2", "name": "Shaft turning", "duration_min": 120, "eligible_machines": ["L1"], "earliest_start": 360, "deadline": 900},
            {"id": "X3", "name": "Bush turning", "duration_min": 90, "eligible_machines": ["L1"], "earliest_start": 360, "deadline": 960}]
    return Problem(
        name="Infeasible deadline (simulated)",
        description=SIM_NOTE + " The furnace job needs 240 min inside 06:00-10:00 but the furnace is down 07:00-09:00.",
        horizon_min=1440, machines=machines, jobs=jobs, tariff=_tariff_indian_tou())


def large_synthetic(seed: int = 7, n_jobs: int = 30, n_machines: int = 5) -> Problem:
    rnd = random.Random(seed)
    powers = [90, 55, 38, 38, 22.5, 70, 30, 45]
    machines = [{"id": f"M{i + 1}", "name": f"Machine {i + 1}", "power_kw": powers[i % len(powers)]} for i in range(n_machines)]
    jobs = []
    for k in range(n_jobs):
        dur = rnd.choice([60, 90, 120, 150, 180, 240])
        elig = sorted(rnd.sample(range(n_machines), k=min(n_machines, rnd.choice([2, 2, 3]))))
        e = rnd.choice(range(0, 721, 30))
        dl = min(2880, e + dur + rnd.choice(range(600, 1801, 30)))
        jobs.append({"id": f"L{k + 1:02d}", "name": f"Synthetic order {k + 1}", "duration_min": dur,
                     "eligible_machines": [f"M{i + 1}" for i in elig], "earliest_start": e, "deadline": dl})
    return Problem(name=f"Larger synthetic workload ({n_jobs} jobs, simulated)", description=SIM_NOTE + f" Random seed {seed}.",
                   horizon_min=2880, machines=machines, jobs=jobs, tariff=_tariff_indian_tou())


FIXTURES = {
    "demo": ("Malwa Precision Castings: 14 orders, 4 machines", demo_factory),
    "hand": ("Hand-verifiable example: 2 jobs, 1 machine", hand_example),
    "no_savings": ("Flat tariff: zero savings expected", no_savings),
    "infeasible": ("Infeasible: furnace down inside deadline", infeasible),
    "large": ("Larger synthetic workload: 30 orders, 5 machines", large_synthetic),
}


def get(fid: str) -> Problem:
    return FIXTURES[fid][1]()
