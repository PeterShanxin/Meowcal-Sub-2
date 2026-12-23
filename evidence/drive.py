"""The merged progress bar in the real shell, against evidence/host.py."""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

exe, out = Path(sys.argv[1]), Path(sys.argv[2])
marker = Path(os.environ["TEMP"]) / "update-marker.txt"
failed = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name, detail, flush=True)
    if not ok:
        failed.append(name)


def mode(name):
    urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:8099/{name}", data=b"", method="POST"))


def button(area, zh, en):
    return area.get_by_role("button", name=zh, exact=True).or_(area.get_by_role("button", name=en, exact=True))


def launch(pw):
    child = subprocess.Popen([str(exe)])
    end = time.time() + 90
    while time.time() < end:
        try:
            browser = pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
            for page in [p for c in browser.contexts for p in c.pages]:
                if "desktopLaunch" in page.url and page.locator('input[data-palette="true"]').count():
                    return child, page
            browser.close()
        except Exception as error:
            print("waiting:", str(error)[:100])
        time.sleep(1)
    raise SystemExit("the studio did not open")


with sync_playwright() as pw:
    child, page = launch(pw)
    code = subprocess.run([sys.executable, "evidence/bar.py", str(out)]).returncode
    check("the laptop script works on the desktop build", code == 0)
    child.kill()

raise SystemExit(bool(failed))
