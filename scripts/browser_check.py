"""Real-browser verification using Microsoft Edge (headless) over the Chrome DevTools Protocol.

Usage: python scripts/browser_check.py [base_url]
Captures genuine screenshots into ./screenshots and prints a JSON report (console errors,
horizontal overflow, interaction results). Requires Edge and the `websockets` package.
"""
import asyncio
import json
import subprocess
import sys
import time
import tempfile
import socket
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "screenshots" / "codex"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8050"
with socket.socket() as debug_socket:
    debug_socket.bind(("127.0.0.1", 0))
    PORT = debug_socket.getsockname()[1]


class CDP:
    def __init__(self, ws):
        self.ws, self.i, self.pending, self.events, self.sid = ws, 0, {}, [], None

    async def pump(self):
        async for raw in self.ws:
            m = json.loads(raw)
            if "id" in m and m["id"] in self.pending:
                self.pending.pop(m["id"]).set_result(m)
            else:
                self.events.append(m)

    async def send(self, method, **params):
        self.i += 1
        fut = asyncio.get_event_loop().create_future()
        self.pending[self.i] = fut
        msg = {"id": self.i, "method": method, "params": params}
        if self.sid and not method.startswith("Target."):
            msg["sessionId"] = self.sid
        await self.ws.send(json.dumps(msg))
        r = await asyncio.wait_for(fut, 60)
        if "error" in r:
            raise RuntimeError(r["error"])
        return r.get("result", {})

    async def js(self, expr):
        r = await self.send("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"]["exception"].get("description", str(r["exceptionDetails"])))
        return r["result"].get("value")

    async def wait(self, cond, timeout=90):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if await self.js(cond):
                return True
            await asyncio.sleep(0.4)
        return False

    async def shot(self, name):
        SHOTS.mkdir(exist_ok=True)
        r = await self.send("Page.captureScreenshot", format="png", captureBeyondViewport=False)
        import base64
        (SHOTS / name).write_bytes(base64.b64decode(r["data"]))


DONE = "!!window.__S && !!window.__S.result && !window.__S.busy"

OVERFLOW = """(() => { const d = document.documentElement; return {scrollW: d.scrollWidth, clientW: d.clientWidth,
 overflowX: d.scrollWidth > d.clientWidth + 1, offenders: [...document.querySelectorAll('body *')].filter(e => { const r = e.getBoundingClientRect(); return r.right > d.clientWidth + 1 && !e.closest('.chart-wrap') && !e.closest('.tbl-wrap') && !e.closest('svg') && r.width > 0 && getComputedStyle(e).position !== 'fixed' && !e.closest('.menu-pop') && !e.closest('dialog'); }).slice(0, 5).map(e => e.tagName + '.' + e.className) }; })()"""


async def run_viewport(name, w, h, mobile, guide_only=False):
    report = {"viewport": f"{w}x{h}", "checks": {}}
    ver = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version"))
    async with websockets.connect(ver["webSocketDebuggerUrl"], max_size=50_000_000, proxy=None, ping_interval=None) as ws:
        c = CDP(ws)
        pump = asyncio.create_task(c.pump())
        tid = (await c.send("Target.createTarget", url="about:blank", newWindow=False))["targetId"]
        await asyncio.sleep(3)
        c.sid = (await c.send("Target.attachToTarget", targetId=tid, flatten=True))["sessionId"]
        for d in ("Page", "Runtime", "Log"):
            await c.send(f"{d}.enable")
        await c.send("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=mobile)
        await c.send("Page.navigate", url=BASE)
        await asyncio.sleep(1)
        if guide_only:
            report["checks"]["loaded_and_solved"] = await c.wait(DONE)
            await c.js("document.getElementById('btnGuide').click()")
            for step in range(1, 6):
                completed = await c.wait(DONE + f" && window.__S.guide?.step === {step} && "
                                         + "!window.__S.guide.text.startsWith('Working')", 120)
                report["checks"][f"guide_{step}"] = (await c.js("window.__S.guide?.text")) if completed else False
                if not completed or step == 5:
                    break
                await c.js("document.getElementById('guideNext').click()")
            if report["checks"].get("guide_5"):
                await c.shot(f"{name}_09_guide_complete.png")
            report["console_errors"] = [e["method"] for e in c.events if e.get("method") == "Runtime.exceptionThrown"]
            pump.cancel()
            return report
        ok = await c.wait(DONE)
        report["checks"]["loaded_and_solved"] = ok
        await asyncio.sleep(0.8)
        await c.shot(f"{name}_01_main.png")
        report["checks"]["overflow"] = await c.js(OVERFLOW)
        report["checks"]["kpi"] = await c.js("[...document.querySelectorAll('.kpi')].map(k => k.innerText.replace(/\\n/g,' | '))")
        report["checks"]["title"] = await c.js("document.getElementById('qTitle').textContent")
        # select a bar via real click
        report["checks"]["bars"] = await c.js("document.querySelectorAll('.bar').length")
        await c.js("document.querySelector('.bar.moved').dispatchEvent(new MouseEvent('click', {bubbles:true}))")
        await asyncio.sleep(0.3)
        report["checks"]["inspector"] = await c.js("document.getElementById('sideBody').innerText.slice(0, 160)")
        await c.js("document.getElementById('timeline').scrollIntoView()")
        await c.shot(f"{name}_02_inspector.png")
        # changes + validation tabs
        await c.js("document.querySelector('#sideTabs [data-tab=valid]').click()")
        report["checks"]["validation_checks"] = await c.js("document.querySelectorAll('#sideBody .chk li.pass').length")
        await c.js("document.querySelector('#sideTabs [data-tab=changes]').click()")
        # scenario: breakdown
        await c.js("document.querySelector('[data-scen=breakdown]').click()")
        await c.js("document.getElementById('btnRun').click()")
        await asyncio.sleep(0.5)
        report["checks"]["breakdown_ok"] = await c.wait(DONE + " && !!window.__S.result.scenario", 90)
        await asyncio.sleep(0.6)
        report["checks"]["breakdown_banner"] = await c.js("document.getElementById('banner').innerText.slice(0, 300)")
        await c.js("document.getElementById('banner').scrollIntoView({block:'center'})")
        await c.shot(f"{name}_03_breakdown.png")
        # impossible
        await c.js("document.querySelector('[data-scen=impossible]').click()")
        await c.js("document.getElementById('btnRun').click()")
        await asyncio.sleep(0.5)
        report["checks"]["impossible_ok"] = await c.wait(DONE + " && window.__S.result.optimized.solver.status === 'INFEASIBLE'", 120)
        await asyncio.sleep(0.6)
        report["checks"]["impossible_banner"] = await c.js("document.getElementById('banner').innerText.slice(0, 500)")
        await c.shot(f"{name}_04_impossible.png")
        report["checks"]["overflow_after"] = await c.js(OVERFLOW)
        # editing + dirty state
        await c.js("document.querySelector('#lowTabs [data-tab=tariff]').click()")
        await c.js("document.getElementById('lowBody').scrollIntoView({block:'center'})")
        await c.shot(f"{name}_05_tariff.png")
        # guided demo
        await c.js("document.getElementById('btnGuide').click()")
        report["checks"]["guide_step1"] = await c.wait("!!window.__S.guide && window.__S.guide.step === 1 && !window.__S.busy && !!window.__S.result && !window.__S.guide.text.startsWith('Working')", 90)
        report["checks"]["guide_text1"] = await c.js("document.getElementById('guideText').innerText")
        await c.shot(f"{name}_06_guide.png")
        await c.js("document.getElementById('btnReset').click()")
        report["checks"]["reset"] = await c.wait(DONE + " && !window.__S.result.scenario")
        if not mobile:
            for scenario in ("price_spike", "urgent", "power_limit"):
                await c.js(f"document.querySelector('[data-scen={scenario}]').click(); document.getElementById('btnRun').click()")
                report["checks"][scenario] = await c.wait(DONE + f" && window.__S.result.scenario?.type === '{scenario}'", 120)
                if not report["checks"][scenario]:
                    break
                report["checks"][scenario + "_status"] = await c.js("window.__S.result.optimized.solver.status")
                await c.js("document.getElementById('btnReset').click()")
                await c.wait(DONE + " && !window.__S.result.scenario")
            if await c.js(DONE):
                await check_csv(c, report)
            if report["checks"].get("csv_import"):
                await c.js("document.getElementById('btnResilience').click(); document.getElementById('btnFlex').click()")
                report["checks"]["resilience"] = await c.wait(DONE + " && window.__S.flex?.rows?.length === 5", 120)
                await c.shot(f"{name}_07_resilience.png")
                await c.js("window.print = () => {}; document.getElementById('exReport').click()")
                report["checks"]["report"] = await c.js("document.getElementById('report').textContent.includes('Deadline buffer')")
                if report["checks"]["report"]:
                    await c.send("Emulation.setEmulatedMedia", media="print")
                    await c.js("window.scrollTo(0,0)")
                    await c.shot(f"{name}_08_print.png")
                    await c.send("Emulation.setEmulatedMedia", media="")
        errs = [e for e in c.events if e.get("method") == "Runtime.exceptionThrown" or
                (e.get("method") == "Log.entryAdded" and e["params"]["entry"]["level"] == "error") or
                (e.get("method") == "Runtime.consoleAPICalled" and e["params"]["type"] == "error")]
        report["console_errors"] = [json.dumps(e["params"])[:300] for e in errs]
        pump.cancel()
    return report


async def check_csv(c, report):
    with urllib.request.urlopen(BASE + "/api/fixtures/hand", timeout=10) as response:
        problem = json.load(response)
    request = urllib.request.Request(BASE + "/api/csv/export", data=json.dumps({"problem": problem}).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        tables = json.load(response)
    with tempfile.TemporaryDirectory(prefix="csv-", dir=ROOT / ".browser-profile") as csv_dir:
        await c.js("document.querySelector('#lowTabs [data-tab=orders]').click(); "
                   "document.getElementById('btnImport').click(); document.getElementById('fHorizon').value = '1440';")
        root = (await c.send("DOM.getDocument"))["root"]["nodeId"]
        for key, field in [("machines", "fMachines"), ("jobs", "fJobs"), ("tariff", "fTariff")]:
            file = Path(csv_dir) / (key + ".csv")
            file.write_text(tables[key + "_csv"], encoding="utf-8")
            node = (await c.send("DOM.querySelector", nodeId=root, selector="#" + field))["nodeId"]
            await c.send("DOM.setFileInputFiles", nodeId=node, files=[str(file)])
        await c.js("document.getElementById('csvGo').click()")
        report["checks"]["csv_import"] = await c.wait(
            DONE + " && window.__S.fixtureId === '__csv' && window.__S.result.simulated === false")
        report["checks"]["csv_cost_inr"] = await c.js("window.__S.result.comparison.optimized_cost_inr")


async def main():
    profile_root = ROOT / ".browser-profile"
    profile_root.mkdir(exist_ok=True)
    prof = tempfile.mkdtemp(prefix="gridshift-", dir=profile_root)
    proc = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={prof}",
                             "--no-first-run", "--disable-gpu", "--hide-scrollbars", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=1)
                break
            except Exception:
                time.sleep(0.3)
        out = []
        guide_only = "--guide-only" in sys.argv
        desktop = ("desktop1366", 1366, 768, False)
        viewports = (desktop,) if guide_only else (("mobile390", 390, 844, True), desktop)
        for name, w, h, mob in viewports:
            report = await run_viewport(name, w, h, mob, guide_only)
            out.append(report)
            print(json.dumps(report), flush=True)
        (SHOTS / ("guided_verification.json" if guide_only else "verification.json")).write_text(json.dumps(out, indent=2), encoding="utf-8")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(main())

