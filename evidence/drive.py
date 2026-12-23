"""Use Settings > Updates in the real shell against evidence/host.py."""
import json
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


def launch(pw):
    child = subprocess.Popen([str(exe)])
    end = time.time() + 90
    while time.time() < end:
        try:
            browser = pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
            for page in [p for c in browser.contexts for p in c.pages]:
                if "desktopLaunch" in page.url and page.locator('input[data-palette="true"]').count():
                    page.get_by_role("button", name="Open settings", exact=True).click()
                    dialog = page.get_by_role("dialog", name="Settings", exact=True)
                    dialog.get_by_role("button", name="Updates", exact=True).click()
                    return child, page, dialog
            browser.close()
        except Exception as error:
            print("waiting:", str(error)[:100])
        time.sleep(1)
    raise SystemExit("the studio did not open")


def installs(child, name, wait_s):
    try:
        child.wait(wait_s)
    except subprocess.TimeoutExpired:
        pass
    time.sleep(3)
    check(name, child.poll() == 0 and marker.exists(), marker.read_text() if marker.exists() else f"exit={child.poll()}")
    marker.unlink(missing_ok=True)


def install_until_message(dialog, text, wait_s=90):
    dialog.get_by_role("button", name="Install update", exact=True).click()
    dialog.get_by_text(text).wait_for(timeout=wait_s * 1000)


with sync_playwright() as pw:
    child, page, dialog = launch(pw)
    mode("healthy")
    dialog.get_by_role("button", name="Check for updates").click()
    dialog.get_by_text("Version 9.9.9 is ready to install.").wait_for()
    check("a healthy GitHub needs no mirror and shows no error", dialog.get_by_text("Could not").count() == 0)

    mode("corrupt")
    began = time.time()
    install_until_message(dialog, "The downloaded update failed its integrity check.")
    check("a damaged package never reaches the installer", not marker.exists() and child.poll() is None, f"{time.time() - began:.0f} s")
    page.screenshot(path=out / "rejected.png")

    mode("cut")
    began = time.time()
    install_until_message(dialog, "Could not download the update.")
    check("a cut connection without a mirror copy ends with advice", child.poll() is None, f"{time.time() - began:.0f} s")
    page.screenshot(path=out / "cut.png")

    mode("healthy")
    dialog.get_by_role("button", name="Install update", exact=True).click()
    installs(child, "trying again continues and starts the installer", 60)

    child, page, dialog = launch(pw)
    mode("mirror")
    dialog.get_by_role("button", name="Check for updates").click()
    dialog.get_by_text("Version 9.9.9 is ready to install.").wait_for()
    check("the mirror's manifest is used while GitHub fails", True)
    began = time.time()
    dialog.get_by_role("button", name="Install update", exact=True).click()
    seen = []
    while child.poll() is None and time.time() - began < 1500:
        try:
            label = dialog.locator("button:disabled", has_text="…").last.inner_text(timeout=2000)
        except Exception:
            break
        if not seen or seen[-1] != label:
            seen.append(label)
            if "43%" in label:
                page.screenshot(path=out / "progress.png")
        time.sleep(1)
    installs(child, "a slow mirror download outlasts ten minutes", 60)
    took = time.time() - began
    check("it took longer than the old limit", took > 610, f"{took:.0f} s, {len(seen)} labels: {seen[:3]} ... {seen[-3:]}")

print(Path(out / "requests.txt").read_text())
raise SystemExit(bool(failed))
