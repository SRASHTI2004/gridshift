# GridShift project details

| Field | Answer |
|---|---|
| Event | HACKDAY 2.0, Decodep Community |
| Problem ID | IND03 |
| Project | GridShift |
| Team | NeuralNova |
| Developer | Srashti Choudhary |
| GitHub repository URL | https://github.com/SRASHTI2004/gridshift |
| Deployed demo | Optional. No public deployment is available. |

**Problem** Energy-intensive orders may be scheduled into expensive electricity tariff windows. Production planners still have to meet deadlines and respect machine capacity, downtime and facility power limits.

**Solution** GridShift compares a practical earliest-feasible schedule with a tariff-aware HiGHS schedule. It checks both independently and visualizes job placement, tariff exposure and facility load. The disruption simulator replans around machine failures and separates already-spent energy from the new plan.

**Innovation** The operating policies constrain both sides of the cost comparison. Planners can quantify the price of delivery buffers and daytime-only operation. A bounded secondary objective can reduce needless movements after a proven energy-cost optimum.

**Stack** Python 3.12, FastAPI, Pydantic, SciPy/HiGHS, native JavaScript, HTML, CSS and SVG.

**Verified impact** In the simulated fourteen-order, four-machine benchmark, baseline cost was ₹17,963.40 and optimized cost was ₹12,148.80. The saving was ₹5,814.60 (32.37%), with 14/14 orders on time and zero independent validation violations. No measured plant savings or customer deployments are claimed.

**Commercial hypothesis** Offer a per-facility B2B SaaS subscription after a shadow-planning pilot. Validate real financial return using utility tariff records, planner effort and measured savings against deployment and integration costs.

**AI assistance** Kiro contributed the initial implementation. OpenAI Codex performed engineering review, verification, UI work and submission preparation. Confirm the organizer’s disclosure wording before upload.
