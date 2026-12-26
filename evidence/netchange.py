"""Do requests to the app's own backend fail while a network adapter comes or goes?"""

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

subprocess.Popen([str(Path(sys.argv[1]) / "meowcal-sub-2-shell.exe")])
LOOP = """() => { window.bad = []; window.good = 0; window.on = true; (async () => {
  const head = {'X-Meowcal-Token': window.__MEOWCAL__?.token || ''};
  while (window.on) { const at = Date.now();
    try { await fetch('/api/state', {headers: head}).then(r => r.text()); window.good++; }
    catch (e) { window.bad.push([at, String(e)]); }
    await new Promise(r => setTimeout(r, 5)); } })(); }"""


def shell(command):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True)
    return (out.stdout + out.stderr).strip()[-300:]


with sync_playwright() as pw:
    page = browser = None
    failures = []
    while page is None:
        try:
            urls = [t["url"] for t in json.load(urllib.request.urlopen("http://127.0.0.1:9333/json/list", timeout=5))]
            if any("desktopLaunch" in u for u in urls):
                browser = browser or pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
                for p in [p for c in browser.contexts for p in c.pages]:
                    p.wait_for_timeout(50)
                    if "desktopLaunch" in p.url and p.locator('input[data-palette="true"]').count():
                        page = p
        except OSError:
            pass
        time.sleep(0.5)
    page.on("requestfailed", lambda r: failures.append((r.url.split("?")[0][-30:], r.failure)))
    for name, command in [
        ("nothing", "Start-Sleep 5"),
        ("adapters", "Get-NetAdapter | Format-Table Name, Status -AutoSize | Out-String"),
        ("closing wsl", "taskkill /f /im wsl.exe; Start-Sleep 5"),
        ("adding an address", "netsh interface ipv4 add address 'Loopback Pseudo-Interface 1' 10.99.0.1 255.255.255.0; Start-Sleep 5"),
        ("taking it away", "netsh interface ipv4 delete address 'Loopback Pseudo-Interface 1' 10.99.0.1; Start-Sleep 5"),
        ("a switch", "$a = Get-NetAdapter | Where-Object Name -like 'vEthernet*' | Select-Object -First 1; $a.Name; Disable-NetAdapter $a.Name -Confirm:$false; Start-Sleep 3; Enable-NetAdapter $a.Name -Confirm:$false; Start-Sleep 4"),
    ]:
        failures.clear()
        page.evaluate(LOOP)
        said = shell(command)
        page.wait_for_timeout(1500)
        good, bad = page.evaluate("() => { window.on = false; return [window.good, window.bad]; }")
        print("RESULT", name, "| good", good, "| failed", len(bad), bad[:2], failures[:3], "|", said.replace("\n", " / ")[:300], flush=True)
        page.wait_for_timeout(300)
