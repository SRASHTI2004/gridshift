# Demo walkthrough (feature tour)

Use this for Q&A after the 90-second script in `DEMO_SCRIPT.md`.

1. **Decision header**: the one-sentence answer, plus eight tiles: baseline cost, optimized cost, verified savings, on-time orders, peak kW (vs cap), schedule validity (baseline / optimized), solver status, and runtime with backend and grid size.
2. **Timelines**: tariff strip (amber with hatching = high price; ₹ labels printed), the baseline Gantt, and the optimized Gantt. Moved orders are blue with "→". Selecting an order draws a dashed ghost at its original slot. Downtime is striped, fixed or started work is dotted, and urgent orders have a thick outline. Each plan has a load-profile row with the cap line. Use **Time range** to zoom to Day 1 or Day 2.
3. **Order panel**: before and after machine, start, end, average ₹/kWh, kWh, ₹ and slack; minutes at each tariff rate; a mini tariff chart with old and new positions; evidence bullets; the cheapest isolated placement, for context.
4. **Changes panel**: moved orders ranked by ₹ impact; tick the box to include unchanged ones.
5. **Validation panel**: 11 checks per schedule, with violation text when a check fails.
6. **Disruption simulator**: choose a tab, edit the parameters (times as `D1 14:30`), then **Apply event & re-optimize**. The banner shows the event, frozen and interrupted work, how many orders moved, and whether the old plan is still valid.
7. **Impossible deadline**: red banner with verified findings, the partial plan (delivered and undeliverable orders), and fixes labelled *Validated by solver run* or *Suggestion only*, each with an **Apply** button.
8. **Inputs**: edit order durations, eligible machines, release dates and deadlines; machine kW and downtime windows; the facility cap; tariff periods and rates. The app warns when results are stale.
9. **Cost vs flexibility**: seven solver runs, shifting every free order's deadline by −120 to +480 min.
10. **Export**: optimized schedule CSV, full results JSON, input CSVs (re-importable), and a print-ready executive report.
11. **Reset to demo data** reloads the current built-in dataset and re-optimizes.
