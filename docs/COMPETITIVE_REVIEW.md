# Skeptical-judge review

## Strengths a judge can verify
- Savings are computed, not asserted. The baseline is a sensible EDD plan, both plans are independently validated, and the hand example and zero-savings example come out exactly as expected.
- Proven optimality on the demo (HiGHS gap 0), and the optimum matches brute-force enumeration in tests.
- Infeasibility is handled honestly: it names the specific blocking constraint, shows the best partial plan, and offers only fixes confirmed by a solver run.
- Disruptions preserve completed and running work and report sunk energy for interrupted jobs.

## The three most consequential weaknesses (and what was done)
1. **No real-browser verification or screenshots.** The OS sandbox blocked Edge's renderer.
   *Mitigation done:* the frontend logic and SVG rendering are tested against real API output, and `app.js` is tested end to end on a DOM shim. `scripts/browser_check.py` is ready to run.
   *Owner action:* run it on a normal desktop, then review the screenshots at 1366×768 and 390 px.
2. **The stack deviates from the brief: no OR-Tools CP-SAT, no React/TypeScript/Vite/Recharts.** There was no network access to install packages.
   *Mitigation done:* an equivalent exact MILP runs on HiGHS (bundled with SciPy). The CP-SAT formulation is implemented and auto-selected if `ortools` is installed. The UI is dependency-free and needs no build.
   *Owner action:* `pip install -r requirements-optional.txt` on a connected machine, run `pytest` (the skipped CP-SAT test will then run), and disclose the stack honestly to judges.
3. **Plans run right up to deadlines and use night hours.** In the demo the minimum slack becomes 0 min. Real managers may want buffer time or no night shift.
   *Mitigation done:* this is documented. Night closures can already be modelled as machine downtime or availability, and deadlines are hard and validated. The flexibility chart shows the cost of tighter or looser deadlines.
   *Not done:* a configurable minimum-slack or shift-calendar preference. This is the top recommendation.

## Other limitations
- No demand (kVA) charges, setup times or labour constraints.
- State is not persisted server-side. Scenarios can be exported as JSON or CSV.
- The power-cap fix search uses 5 kW steps, and the uniform-deadline bisection works at slot granularity.
- The time grid requires that the GCD of all times gives at most 1,200 slots. Inputs with odd minute values produce a clear error instead of being solved slowly.
