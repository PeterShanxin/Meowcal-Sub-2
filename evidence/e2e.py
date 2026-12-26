"""Drive the installed v0.5.0 package the way a viewer does, on a disposable runner."""

import ctypes
import json
import os
import subprocess
import sys
import time
import tomllib
import urllib.request
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab
from playwright.sync_api import sync_playwright

app = Path(sys.argv[1]) / "meowcal-sub-2-shell.exe"
work = Path(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)
UPGRADE = "upgrade" in sys.argv[3:]
shots = work / "shots"
shots.mkdir(exist_ok=True)
profile = Path(os.environ["APPDATA"]) / "meowcal-sub-2"
config = profile / "config.toml"
CDP = 9333
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name, detail, flush=True)


def shot(name):
    ImageGrab.grab().save(shots / f"{name}.png")


def processes():
    out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
    names = ("meowcal-sub-2-shell.exe", "meowcal-core.exe", "llama-server.exe")
    found = [line.split('","')[0].strip('"') for line in out.splitlines()]
    return [n for n in found if n.lower() in names]


def launch(pw):
    env = dict(os.environ, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={CDP}")
    child = subprocess.Popen([str(app)], env=env)
    deadline = time.time() + 90
    while True:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/list", timeout=5) as answer:
                urls = [t["url"] for t in json.load(answer)]
            if any("desktopLaunch" in u for u in urls) and any("/overlay" in u for u in urls):
                break
        except OSError:
            pass
        if time.time() > deadline:
            shot("no-webview")
            raise SystemExit("the app's pages did not appear")
        time.sleep(1)
    browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP}")
    while time.time() < deadline:
        for page in [p for c in browser.contexts for p in c.pages]:
            page.wait_for_timeout(100)
            if "desktopLaunch" in page.url and page.locator('input[data-palette="true"]').count():
                page.on("requestfailed", lambda r: print("REQUEST FAILED", r.method, r.url.split("?")[0], r.failure, flush=True))
                return child, browser, page
        time.sleep(0.5)
    shot("no-studio")
    raise SystemExit("studio did not open: " + str([p.url for c in browser.contexts for p in c.pages]))


def find(browser, part):
    return next(p for c in browser.contexts for p in c.pages if part in p.url)


def close(child):
    """Close the main window as its X button does."""
    user = ctypes.WinDLL("user32")
    pid = wintypes.DWORD()
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        title = ctypes.create_unicode_buffer(200)
        user.GetWindowTextW(hwnd, title, 200)
        if pid.value == child.pid and title.value == "Meowcal Sub 2" and user.IsWindowVisible(hwnd):
            user.PostMessageW(hwnd, 0x0010, 0, 0)
        return True

    user.EnumWindows(proto(each), 0)
    deadline = time.time() + 30
    while time.time() < deadline and processes():
        time.sleep(0.5)
    left = processes()
    check("closing the window ends every app process", not left, str(left))


print("Windows", sys.getwindowsversion(), "screen", ImageGrab.grab().size)
with sync_playwright() as pw:
    child, browser, studio = launch(pw)
    check("installed app opens the studio", True, studio.evaluate("navigator.userAgent"))
    shot("1-first-start")
    studio.get_by_role("button", name="Open settings", exact=True).click()
    dialog = studio.get_by_role("dialog", name="Settings", exact=True)
    dialog.get_by_role("button", name="Translation", exact=True).click()
    time.sleep(3)
    ask = dialog.get_by_role("button", name="Download engine", exact=True)
    if UPGRADE:
        print("after the upgrade the settings row says:", dialog.get_by_text("ocal translation", exact=False).all_inner_texts()[:4])
        check("the upgrade keeps the downloaded model", ask.count() == 0)
        shot("2-after-upgrade")
    if ask.count():
        ask.click()
    began, texts, taken = time.time(), [], False
    status = dialog.get_by_role("status").first
    while time.time() - began < 1500:
        text = " / ".join(dialog.get_by_role("status").all_inner_texts())
        if text and (not texts or texts[-1] != text):
            texts.append(text)
        if "MB" in text and not taken:
            taken = True
            shot("2-download")
        if not dialog.get_by_role("status").count() and time.time() - began > 5:
            if dialog.get_by_text("Local translation is installed", exact=False).count() or dialog.get_by_role("button", name="Retry download").count():
                break
        time.sleep(0.2)
    print("setup texts:", len(texts), texts[:3], texts[len(texts) // 2 : len(texts) // 2 + 2], texts[-3:])
    installed = dialog.get_by_text("Local translation is installed", exact=False).count() > 0
    check("setup finishes in the app", installed, f"{time.time() - began:.0f}s")
    check("no internal text in the setup status", not any("CORE_" in t or "[bytes" in t for t in texts))
    shot("3-installed")
    studio.keyboard.press("Escape")
    time.sleep(1)

    studio.evaluate(
        """fetch('/api/config', {method: 'PUT', headers: {'Content-Type': 'application/json', 'X-Meowcal-Token': window.__MEOWCAL__?.token || ''},
        body: JSON.stringify({overlay: {showInScreenCapture: true}})}).then(r => r.status)"""
    )
    player = subprocess.Popen([sys.executable, str(Path(__file__).with_name("player.py")), str(work)])
    time.sleep(2)
    COVERS = ["taskkill", "/f", "/im", "StartMenuExperienceHost.exe", "/im", "wsl.exe", "/im", "WindowsTerminal.exe", "/im", "OpenConsole.exe"]
    alive = lambda: subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | Where-Object Name -Match 'python|conhost|OpenConsole|Terminal|meowcal|wsl' | ForEach-Object { '{0} {1} parent {2}' -f $_.Name, $_.ProcessId, $_.ParentProcessId }"], capture_output=True, text=True).stdout.split("\n")
    print("before closing what covers the player", alive())
    print(subprocess.run(COVERS, capture_output=True, text=True))
    time.sleep(1)
    print("after", alive())
    studio.get_by_role("button", name="Translate on-screen subtitles").click()
    studio.get_by_role("button", name="Start OCR and sync").click(timeout=60000)
    selector = find(browser, "selector")
    deadline = time.time() + 20
    while time.time() < deadline and selector.evaluate("document.visibilityState") != "visible":
        time.sleep(0.3)
    time.sleep(1.5)
    size = selector.evaluate("[innerWidth, innerHeight]")
    print("selector", size)
    left, right, top, bottom = 60, size[0] - 60, size[1] - 190, size[1] - 110
    selector.mouse.move(left, top)
    selector.mouse.down()
    selector.mouse.move((left + right) / 2, (top + bottom) / 2, steps=5)
    selector.mouse.move(right, bottom, steps=5)
    selector.mouse.up()
    time.sleep(0.5)
    shot("4-selector")
    selector.locator("#selector-confirm").click()
    offer = studio.get_by_role("button", name="Skip and start")
    overlay = None
    deadline = time.time() + 120
    state = {}
    while time.time() < deadline:
        if offer.count():
            print("acceleration offered")
            offer.click()
        state = studio.evaluate("fetch('/api/state', {headers: {'X-Meowcal-Token': window.__MEOWCAL__?.token || ''}}).then(r => r.json())")
        if state.get("status") == "running":
            break
        time.sleep(0.5)
    check("session starts from the area selector", state.get("status") == "running", str({k: state.get(k) for k in ("status", "error", "warning")}))
    overlay = find(browser, "/overlay")
    overlay.evaluate(
        """() => { window.seen = []; const line = document.getElementById('line');
        const note = () => window.seen.push([Date.now() / 1000, line.textContent]);
        new MutationObserver(note).observe(line, {childList: true, characterData: true, subtree: true}); }"""
    )
    time.sleep(3)
    subprocess.run(COVERS, capture_output=True)
    time.sleep(1)
    shot("5-before-play")
    (work / "play").touch()
    began, taken = time.time(), set()
    while not (work / "finished").exists() and time.time() - began < 100:
        subprocess.Popen(COVERS, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        at = time.time() - began
        for mark in (4.5, 10.5, 14.3, 17.5, 22.5):
            if at > mark and mark not in taken:
                taken.add(mark)
                shot(f"5-live-{mark}")
        time.sleep(0.4)
    seen = [(round(t - began, 2), text) for t, text in overlay.evaluate("window.seen")]
    captions = [json.loads(x) for x in (work / "player.jsonl").read_text(encoding="utf-8").splitlines()]
    print("caption timeline:")
    for c in captions:
        print(f"  {c['t'] - began:6.2f} {c['caption']}")
    print("strip timeline:")
    for t, text in seen:
        print(f"  {t:6.2f} {text}")
    lines = [text for _, text in seen if text]
    unique = list(dict.fromkeys(lines))
    check("the strip shows translations over the player", len(unique) >= 11, str(len(unique)))
    check("half captions shown", len(unique) == 11, f"{len(unique) - 11} of 9")
    studio.evaluate("fetch('/api/session/stop', {method: 'POST', headers: {'X-Meowcal-Token': window.__MEOWCAL__?.token || ''}})")
    time.sleep(3)
    (work / "quit").touch()
    player.wait(timeout=10)
    shot("6-stopped")
    report = studio.evaluate(
        """fetch('/api/config', {method: 'PUT', headers: {'Content-Type': 'application/json', 'X-Meowcal-Token': window.__MEOWCAL__?.token || ''},
        body: JSON.stringify({subtitleSources: {subdl: {enabled: true, apiKey: 'synthetic-key'}}, ui: {language: 'zh-CN'}})}).then(r => r.status)"""
    )
    print("saved settings:", report, sorted(p.name for p in profile.iterdir()))
    browser.close()
    close(child)

    before = config.read_bytes()
    stored = tomllib.loads(before.decode())
    print("stored keys:", {k: sorted(v) if isinstance(v, dict) else "" for k, v in stored.items()})
    has_key = b"synthetic-key" in before
    check("settings are stored", has_key)
    config.write_bytes(b"\0" * len(before))
    child, browser, studio = launch(pw)
    time.sleep(3)
    shot("7-after-damaged-settings")
    recovered = config.read_bytes()
    check("a zeroed settings file comes back from the backup", b"synthetic-key" in recovered and (profile / "config.corrupt.toml").exists())
    check("the recovered app keeps its language", studio.evaluate("document.documentElement.lang").lower().startswith("zh"), studio.evaluate("document.documentElement.lang"))
    browser.close()
    close(child)

failed = [r for r in results if not r[1]]
print("SUMMARY", len(results) - len(failed), "passed", len(failed), "failed", [f[0] for f in failed])
sys.exit(bool(failed))
