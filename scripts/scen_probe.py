import sys, time
sys.path.insert(0, "backend")
from gridshift import fixtures, scenarios

k = sys.argv[1]
t = time.time()
r = scenarios.run_scenario(fixtures.get("demo"), k, time_limit_s=10)
s, c, o = r["scenario"], r["comparison"], r["optimized"]["solver"]
print(k, o["status"], o["runtime_s"], "base", c["baseline_cost_inr"], "opt", c["optimized_cost_inr"],
      "sav", c["savings_inr"], "stale_valid", r["stale_plan"]["valid"], "affected", len(s["affected"]),
      "frozen", len(s["frozen"]), s["interrupted"], s["undeliverable"], "wall", round(time.time() - t, 1), flush=True)
print("   ", s["event_text"], c["notes"], flush=True)
