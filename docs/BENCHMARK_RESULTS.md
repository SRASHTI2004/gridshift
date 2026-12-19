# GridShift benchmark results

Measured with the existing Python 3.12.2 Windows environment and HiGHS via SciPy. Reproduce with the project benchmark script. All inputs are simulated. Each disruption starts from the same normal-plan assignment list from this run.

- The normal demo saved INR 5,814.60 (32.37%) with 14/14 on time and zero independent violations.
- A 120-minute buffer cost INR 75.60 extra. The 30- and 60-minute policy variants preserved the optimum cost in this dataset. Daytime-only operation at zero buffer cost INR 3,514.80 extra.
- The breakdown returned a verified incumbent. Its cost in the table excludes INR 410.40 already spent on the interrupted order. The schedule plus restart loss was INR 13,788.30.
- Search call time is measured around solver calls. Targets are not hard timeouts, as the large case demonstrates. Solve stage also includes model construction. Wall time includes independent validation and any diagnosis or partial solve.
- Affected includes moved, added and unscheduled jobs. Equal-cost solutions and time-limited searches can produce different affected counts. Do not use the historical 8 or 10 as an expected assertion.

Environment: Python 3.12.2, Windows 11, solver backend HiGHS via SciPy (search target 15 s)

| Case | Jobs | Machines | Slot (min) | Binary vars | Status | Search call s | Solve stage s | Wall s | Baseline INR | Optimized INR | Savings INR | Savings % | On time | Violations | Baseline valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hand | 2 | 1 | 60 | 45 | OPTIMAL | 0.03 | 1.58 | 1.59 | 400.00 | 200.00 | 200.00 | 50.0% | 2/2 | 0 | yes |
| no_savings | 6 | 2 | 30 | 258 | OPTIMAL | 0.05 | 0.06 | 0.06 | 2,940.00 | 2,940.00 | 0.00 | 0.0% | 6/6 | 0 | yes |
| demo | 14 | 4 | 30 | 963 | OPTIMAL | 1.00 | 1.01 | 1.03 | 17,963.40 | 12,148.80 | 5,814.60 | 32.37% | 14/14 | 0 | yes |
| infeasible | 3 | 2 | 30 | 33 | INFEASIBLE | n/a | 0.00 | 0.03 | n/a | n/a | n/a | n/a | 2/3 (partial) | n/a | no |
| large | 30 | 5 | 30 | 3026 | OPTIMAL | 74.17 | 74.25 | 74.55 | 22,917.60 | 11,866.80 | 11,050.80 | 48.22% | 30/30 | 0 | yes |
| large40 (seed 11) | 40 | 6 | 30 | 3631 | OPTIMAL | 14.88 | 15.10 | 15.31 | 32,780.40 | 17,614.20 | 15,166.20 | 46.27% | 40/40 | 0 | yes |
| demo + price_spike | 14 | 4 | 30 | 810 | OPTIMAL | 1.32 | 1.33 | 1.79 | 28,669.50 | 12,666.00 | 16,003.50 | 55.82% | 14/14 | 0 | yes |
| demo + breakdown | 14 | 4 | 30 | 527 | FEASIBLE | 17.79 | 18.31 | 19.86 | 14,799.60 | 13,377.90 | 1,421.70 | 9.61% | 14/14 | 0 | yes |
| demo + urgent | 15 | 4 | 30 | 759 | OPTIMAL | 5.48 | 5.68 | 6.07 | 17,153.10 | 12,696.00 | 4,457.10 | 25.98% | 15/15 | 0 | yes |
| demo + power_limit | 14 | 4 | 30 | 963 | OPTIMAL | 8.36 | 8.43 | 8.75 | 17,697.90 | 12,846.00 | 4,851.90 | 27.42% | 14/14 | 0 | yes |
| demo + impossible | 14 | 4 | 30 | 914 | INFEASIBLE | n/a | 0.00 | 38.33 | n/a | n/a | n/a | n/a | 13/14 (partial) | n/a | no |

- price_spike: 8 affected; restart loss INR 0.00; move tie-break minimum_moves.
- breakdown: 11 affected; restart loss INR 410.40; move tie-break unresolved or not run.
- urgent: 1 affected; restart loss INR 0.00; move tie-break minimum_moves.
- power_limit: 9 affected; restart loss INR 0.00; move tie-break minimum_moves.
- impossible: 12 affected; restart loss INR 0.00; move tie-break unresolved or not run.

| Buffer (min) | Night blocked | Status | Cost INR | Difference INR | On time | Min slack (min) | Zero slack |
|---|---|---|---|---|---|---|---|
| 0 | False | OPTIMAL | 12148.8 | 0.0 | 14/14 | 0 | 1 |
| 30 | False | OPTIMAL | 12148.8 | 0.0 | 14/14 | 60 | 0 |
| 60 | False | OPTIMAL | 12148.8 | 0.0 | 14/14 | 60 | 0 |
| 120 | False | OPTIMAL | 12224.4 | 75.6 | 14/14 | 240 | 0 |
| 0 | True | OPTIMAL | 15663.6 | 3514.8 | 14/14 | 0 | 3 |
