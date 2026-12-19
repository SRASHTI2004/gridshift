# Screenshot plan

Genuine desktop and mobile captures are available locally under screenshots/codex/. See the final handover for the verification report.

To reproduce, start GridShift in one terminal and run the browser check in another. The script uses Edge and the Python websockets package.
```powershell
.\start.cmd
.\.venv-local\Scripts\python.exe scripts\browser_check.py
```
This writes `screenshots/codex/desktop1366_*.png` and `screenshots/codex/mobile390_*.png`, and prints a JSON report with console errors and horizontal-overflow checks.

| # | File | Shows | Used in |
|---|---|---|---|
| 1 | `*_01_main.png` | Savings, baseline versus optimized cost, and schedule heading | Slide 2, README |
| 2 | `*_02_inspector.png` | Order panel for a moved order | Slide 2 / 4 |
| 3 | `*_03_breakdown.png` | Breakdown banner and re-planned timeline | Slide 2 |
| 4 | `*_04_impossible.png` | Infeasible explanation with validated fix | Slide 2 |
| 5 | `*_05_tariff.png` | Editable tariff table | Q&A |
| 6 | `*_06_guide.png` | Guided demo bar | Video intro |

The desktop full check also captures the policy comparison and print layout after importing the hand example. The guide-only check walks through the complete guided demo.

Optional manual extras the print preview of the executive report (Export ▸ Executive report), and the CSV import dialog showing a line-numbered error. You can trigger that error by uploading `jobs.csv` with a non-numeric duration.
