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
    print("language", page.evaluate("navigator.language"))
    button(page, "打开设置", "Open settings").click()
    dialog = page.get_by_role("dialog").first
    button(dialog, "更新", "Updates").click()
    mode("cut")
    button(dialog, "检查更新", "Check for updates").click()
    install = button(dialog, "安装更新", "Install update")
    install.click()
    page.locator("progress").first.wait_for()
    time.sleep(1)
    print("cut:", page.locator(".update-progress").first.inner_text().replace("\n", " "))
    install.wait_for(timeout=120000)
    check("a cut download brings the button back with advice", child.poll() is None)
    page.screenshot(path=out / "desktop-failed.png")

    mode("mirror")
    install.click()
    began, seen, shot = time.time(), [], set()
    while child.poll() is None and time.time() - began < 400:
        try:
            text = page.locator(".update-progress").first.inner_text(timeout=2000).replace("\n", " ")
        except Exception as error:
            print("ended:", str(error)[:80])
            break
        if not seen or seen[-1] != text:
            seen.append(text)
            number = int("".join(c for c in text if c.isdigit()) or 100)
            if number >= 45 and "settings" not in shot:
                shot.add("settings")
                page.screenshot(path=out / "desktop-settings.png")
                button(page, "关闭设置", "Close settings").first.click()
            elif number >= 60 and "prompt" not in shot:
                shot.add("prompt")
                page.screenshot(path=out / "desktop-prompt.png")
        time.sleep(0.3)
    try:
        child.wait(60)
    except subprocess.TimeoutExpired:
        pass
    time.sleep(3)
    check("the bar followed the real download", len(seen) > 10, f"{seen[:3]} ... {seen[-3:]}")
    check("the bar was seen in settings and in the prompt", shot == {"settings", "prompt"}, shot)
    check("the installer started", child.poll() == 0 and marker.exists(), child.poll())

    child, page = launch(pw)
    code = subprocess.run([sys.executable, "evidence/bar.py", str(out)]).returncode
    check("the laptop script works on the desktop build", code == 0)
    child.kill()

raise SystemExit(bool(failed))
