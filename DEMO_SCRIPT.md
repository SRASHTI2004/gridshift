# Demo script (about 100 seconds)

Setup: run `.\start.cmd`, open http://127.0.0.1:8050, and wait until the headline shows a ₹ figure (about 3 s). All numbers below are from the simulated demo dataset. Re-read them on screen, since they are recomputed live.

| Time | Action | Say |
|---|---|---|
| 0:00 | Point at the headline | "This is IND03. A foundry and machine shop has 14 orders this week. Electricity costs ₹4.80 at night and ₹11.40 in the evening peak. The question: can we make the same orders for less, without missing a single deadline?" |
| 0:12 | Point at the top timeline | "Here is the ordinary plan: each order starts as early as possible on the best machine. It costs ₹17,963. Hatched amber is the expensive tariff." |
| 0:22 | Click **Guided demo** (step 1) or **Optimize schedule** | "GridShift solves an exact optimisation model. Same orders, same machines, 14 of 14 on time, ₹12,149: ₹5,815 saved, 32%. The status says Optimal, which means proven, and the solve took under 2 seconds." |
| 0:38 | Click a blue bar (for example J02) | "Why did this order move? The melt moved from the morning peak to night power: average ₹9.20 down to ₹4.80 per kWh, ₹1,188 cheaper, and its deadline is still met." |
| 0:50 | **Next**, step 2: breakdown | "At 14:00, CNC Line A fails for 10 hours. Completed work stays as is. The job that was running restarts, and we show the ₹410 already spent. Everything else is re-planned." |
| 1:02 | **Next**, step 3: validation tab | "Can we still deliver? 14 of 14 on time. Every constraint is re-checked minute by minute by a validator that doesn't trust the solver." |
| 1:12 | **Next**, step 4: impossible | "Now a customer wants the gear-housing melt by 17:30 today. It is 14:00 and the melt takes 4 hours. GridShift doesn't fake it: it says 'infeasible', explains that 210 minutes are left for a 240-minute job, shows 13 of 14 orders can still ship, and offers an 18:00 deadline that a solver run has confirmed works." |
| 1:30 | Click **Apply this fix**, then **Export ▸ Executive report** | "One click applies the verified fix, and the manager can print the report for the shift lead. Every number on it came from the backend, not from a slide." |
| 1:40 | End | "GridShift: shift the load, not the deadlines." |

Backup if something fails: switch the dataset to *Hand-verifiable example*. It shows ₹400 → ₹200, which can be checked on a whiteboard.

## Optional resilience decision

Open **Cost & resilience** and use the actual live results. The measured demo run found no premium for a 60-minute buffer and INR 75.60 extra for 120 minutes. Explain what the chosen buffer protects and show infeasible or best-found outcomes when present.
