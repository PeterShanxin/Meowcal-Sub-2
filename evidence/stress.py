"""Does the backend stay up from the engine download to preparing a session? Many first runs in a row."""

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

app = Path(sys.argv[1]) / "meowcal-sub-2-shell.exe"
work = Path(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)
until = time.time() + 60 * float(sys.argv[3])
COVERS = ["taskkill", "/f", "/im", "StartMenuExperienceHost.exe", "/im", "wsl.exe", "/im", "WindowsTerminal.exe", "/im", "OpenConsole.exe"]
CALL = "([p, m, b]) => fetch(p, {method: m, headers: {'Content-Type': 'application/json', 'X-Meowcal-Token': window.__MEOWCAL__?.token || ''}, body: b && JSON.stringify(b)}).then(r => r.json())"


def backend():
    try:
        urllib.request.urlopen("http://127.0.0.1:8765/", timeout=3).close()
        return True
    except urllib.error.HTTPError:
        return True
    except OSError as error:
        return str(error)


runs = bad = 0
with sync_playwright() as pw:
    while time.time() < until:
        runs += 1
        for base in ("LOCALAPPDATA", "APPDATA"):
            for folder in Path(os.environ[base]).iterdir():
                if "meowcal" in folder.name.lower():
                    shutil.rmtree(folder, ignore_errors=True)
        subprocess.Popen([str(app)])
        page = browser = None
        deadline = time.time() + 90
        while time.time() < deadline and page is None:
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
        if page is None:
            print("run", runs, "the studio did not open", backend(), flush=True)
            bad += 1
        else:
            log = [("open", backend())]
            page.get_by_role("button", name="Open settings", exact=True).click()
            dialog = page.get_by_role("dialog", name="Settings", exact=True)
            dialog.get_by_role("button", name="Translation", exact=True).click()
            dialog.get_by_role("button", name="Download engine", exact=True).click(timeout=20000)
            try:
                dialog.get_by_text("Local translation is installed", exact=False).wait_for(timeout=180000)
            except Exception:
                log.append(("no engine", dialog.get_by_role("status").all_inner_texts()))
            log.append(("installed", backend()))
            page.keyboard.press("Escape")
            time.sleep(1)
            try:
                page.evaluate(CALL, ["/api/config", "PUT", {"overlay": {"showInScreenCapture": True}}])
            except Exception as error:
                log.append(("config", str(error)[:120]))
            player = subprocess.Popen([sys.executable, str(Path(__file__).with_name("player.py")), str(work)])
            time.sleep(2)
            log.append(("player", backend()))
            subprocess.run(COVERS, capture_output=True)
            log.append(("covers", backend()))
            page.get_by_role("button", name="Translate on-screen subtitles").click()
            try:
                page.get_by_role("button", name="Start OCR and sync").wait_for(timeout=20000)
                log.append(("prepared", backend()))
            except Exception:
                log.append(("NOT PREPARED", backend()))
            ok = all(v is True for _, v in log)
            bad += not ok
            print("run", runs, "ok" if ok else f"BAD {log}", flush=True)
            (work / "quit").touch()
            player.wait(timeout=10)
            (work / "quit").unlink()
            if not ok:
                events = Path(os.environ["APPDATA"]) / "meowcal-sub-2" / "logs" / "meowcal-sub-2.events.jsonl"
                print(events.read_text(encoding="utf-8")[-3000:], flush=True)
            browser.close()
        # The runner's own app, started by this script.
        subprocess.run(["taskkill", "/f", "/t", "/im", app.name], capture_output=True)
        time.sleep(3)
print("SUMMARY stress", runs, "runs", bad, "bad")
