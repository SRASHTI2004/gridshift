# Judge quickstart (3 minutes)

1. Double-click `start.cmd`, or run `.\start.cmd` in PowerShell from the project folder. It needs Python 3.12. If the packages are not already present, it installs the pinned `requirements.txt`.
2. Open **http://127.0.0.1:8050**.
3. The demo plan optimizes on load. Read the headline: baseline ₹, optimized ₹, verified savings, orders on time, solver status.
4. Click **▶ Guided demo**, then **Next** four times. The steps are: optimize → machine breakdown → verify → impossible deadline → done.
5. Check the maths yourself: choose the dataset **Hand-verifiable example** (₹400 → ₹200; the working is in `README.md`) and **Flat tariff: zero savings expected** (must show ₹0.00).
6. Open the **Validation** tab on the right. It lists independent constraint checks for each schedule.
7. Select **Compare cost and resilience**, then **Run policy comparison** for validated policy alternatives.
8. Optional: `.\.venv-local\Scripts\python.exe -m pytest -q`.

All data is simulated. Nothing calls external services.
