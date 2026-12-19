# GridShift

**Tariff-aware production scheduling for small and medium factories.**
HACKDAY 2.0 by DECODEP · Domain: Industry 4.0 & Manufacturing · **Problem IND03**: Dynamically Scheduled Production Based on Peak-Load Grid Pricing.
Team NeuralNova · Owner: Srashti Choudhary

> Can a factory complete the same production orders at a lower electricity cost without missing deadlines?

GridShift answers that question with numbers you can check. It builds an ordinary earliest-feasible plan, searches for the cheapest plan that keeps every hard constraint, re-checks both with an independent validator, and shows the verified difference in ₹.

All built-in factory, order and tariff data is **simulated** and labelled as such in the app.

## HACKDAY 2.0 judge review

GridShift addresses IND03. Start the app on Windows with Python 3.12 by running start.cmd. It creates .venv-local on first launch. Open http://127.0.0.1:8050 or set PORT to a free local port before starting. No API keys or service accounts are required.

1. Use the simulated Malwa Precision Castings dataset. Compare the costs, then select a moved order in Production timeline.
2. Run the default Machine breakdown event and inspect Validation.
3. Reset to the demo and open Compare cost and resilience to inspect policy trade-offs.

The independently reproduced simulated run reduced cost from INR 17,963.40 to INR 12,148.80 (32.37% savings). All 14 orders arrived on time with zero validation violations. Live search time and equally optimal placements may vary.

The project uses static browser modules and one FastAPI server. It has no JavaScript bundling step. See [architecture](ARCHITECTURE.md) and [benchmark reproduction](docs/BENCHMARK_RESULTS.md). Competition attachments are packaged separately from source and local environments.

## Competition evidence

[Seven-slide PowerPoint](submission/GridShift_NeuralNova_IND03.pptx) · [Submission form answers](submission/PROJECT_DETAILS.md) · [Application screenshots](submission/screenshots/)

![GridShift simulated factory showing verified savings and the baseline versus optimized comparison](submission/screenshots/01_planning.png)

The [schedule and order inspector](submission/screenshots/03_interactive_schedule.png), [resilience comparison](submission/screenshots/05_cost_resilience.png), [breakdown recovery](submission/screenshots/06_breakdown.png), [validation checks](submission/screenshots/07_independent_validation.png), and [mobile workspace](submission/screenshots/08_mobile.png) were captured from the running application.

## Run it on Windows (Python 3.12)

```powershell
.\start.cmd
```
Then open **http://127.0.0.1:8050**. Set `PORT` to use another port (`$env:PORT=8080; .\start.cmd`).

`start.cmd` creates `.venv-local` if needed, installs the pinned `requirements.txt` only if a package is missing, and serves the API and UI from a single FastAPI process. There is no Node build step: the UI is dependency-free ES modules.

Manual alternative:
```powershell
py -3.12 -m venv .venv-local
.\.venv-local\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-local\Scripts\python.exe -m uvicorn gridshift.api:app --app-dir backend --host 127.0.0.1 --port 8050
```

## What you can do in the app

| Feature | Where |
|---|---|
| Optimize the plan, see baseline vs optimized cost, verified savings, on-time orders, peak kW, validity, solver status and runtime | Top section, **Optimize schedule** |
| Baseline and optimized Gantt timelines aligned to a time-of-use tariff heat strip (high-price periods hatched, so colour is not required) | Centre |
| Click any order: old/new machine and start, avg ₹/kWh, energy, cost, deadline slack, tariff-minute breakdown, mini chart of where it moved, evidence list | Right panel, **Order** |
| Every moved order ranked by ₹ impact | Right panel, **Changes** |
| Independent constraint checks for both schedules | Right panel, **Validation** |
| Disruption simulator: normal, price spike, machine breakdown, urgent order, tight power limit, impossible deadline. All parameters editable | **Disruption simulator** |
| Infeasible cases: verified explanation, best partial plan, fixes validated by a solver run, one-click apply | Banner |
| Edit orders, machines, downtime, power cap and tariff | Lower panel |
| Configure a 0, 30, 60 or 120 minute deadline buffer and optional 06:00–22:00 operating hours | **Operating policy** |
| Compare validated cost, on-time orders, minimum slack and zero-slack counts across five policies | **Cost & resilience** |
| CSV import with line-level errors; CSV/JSON export; print-ready executive report | **Export** menu, **Import CSV** |
| One-click 5-step guided demo; reset to demo data | Header |

## Verify it yourself

```powershell
.\.venv-local\Scripts\python.exe -m pytest -q
cd frontend; npm run check; npm test; cd ..      # syntax check + 12 frontend tests
.\.venv-local\Scripts\python.exe scripts\benchmark.py
```

The hand-verifiable dataset (`Hand-verifiable example` in the dataset menu) works out on paper: a 10 kW machine, ₹8.00/kWh before noon and ₹4.00 after, jobs of 2 h and 3 h. The baseline starts at 00:00 and costs 10 × 5 × 8 = ₹400. The optimum runs after noon for 10 × 5 × 4 = ₹200. The app reports exactly ₹200.00 saved (50.0%).

## Solver note (honest disclosure)

The inherited project notes list Google OR-Tools CP-SAT as a brief requirement. Confirm the official event rules before submitting. The build machine had **no internet access**, so `ortools` could not be installed. GridShift implements the same exact time-indexed model for two backends:
- **HiGHS MILP** via SciPy (installed). This backend is used and verified: it matches exhaustive enumeration in 14 randomized tests and four minute-level policy cases.
- **CP-SAT** (`optimizer._solve_cpsat`). It can be requested explicitly when `ortools` is importable (`pip install -r requirements-optional.txt`). **Not executed or tested in this environment.**

Likewise, the frontend is plain ES modules plus custom SVG, not React/Vite/Recharts, because npm packages could not be downloaded. See `docs/COMPETITIVE_REVIEW.md`.

## Documents

[ARCHITECTURE](ARCHITECTURE.md) · [ALGORITHM](ALGORITHM.md) · [TEST_REPORT](TEST_REPORT.md) · [DEMO_SCRIPT](DEMO_SCRIPT.md) · [PPT_CONTENT](PPT_CONTENT.md) · [SUBMISSION_CHECKLIST](SUBMISSION_CHECKLIST.md) · [HANDOVER](HANDOVER.md) · [docs/](docs/)

## License and data

Original code and branding by team NeuralNova. Runtime dependencies are FastAPI (MIT), Uvicorn (BSD), Pydantic (MIT), NumPy and SciPy (BSD), and HiGHS (MIT, bundled in SciPy). Optional OR-Tools is Apache-2.0. All datasets are synthetic.

## Operating assumptions

Both plans follow the same policy. The deadline buffer uses each original delivery deadline. The night rule allows jobs only from 06:00 to 22:00 each day in local factory time. On-demand comparisons can report infeasible or best-found outcomes. Scenario costs show interrupted energy separately.

Input CSV contains daily tariff, job, machine and downtime tables. Export full results as JSON to preserve the solved policy, dated overrides and other scenario state. The browser working plan is in memory.

See [final handover](docs/FINAL_HANDOVER.md) for current evidence and submission actions.
