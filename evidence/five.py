"""The five changes of #277 on the installed package, with a stand-in for the subtitle site."""

import ctypes
import http.server
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
import urllib.parse
import urllib.request
import zipfile
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab
from playwright.sync_api import sync_playwright

root, work = Path(sys.argv[1]), Path(sys.argv[2])
app = root / "meowcal-sub-2-shell.exe"
shots = work / "five"
shots.mkdir(parents=True, exist_ok=True)
profile = Path(os.environ["APPDATA"]) / "meowcal-sub-2"
config = profile / "config.toml"
CDP, SITE = 9333, 18765
results, asked = [], []
user = ctypes.WinDLL("user32")
gdi = ctypes.WinDLL("gdi32")
user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
FILE = "Paper.Lanterns.2021.zh.srt"
SRT = "".join(
    f"{i}\n00:00:{i * 4:02},000 --> 00:00:{i * 4 + 3:02},000\n{t}\n\n"
    for i, t in enumerate(["火车七点出发。", "我在旧车站等你。", "她打开门，什么也没说。", "我们应该走了。"], 1)
)


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        asked.append((url.path, query.get("languages"), "sd_id" in query))
        if url.path.startswith("/api"):
            title = {"sd_id": 77, "name": "Paper Lanterns", "type": "movie", "year": 2021, "imdb_id": "tt0000077"}
            entry = {"id": 1, "name": FILE, "release_name": FILE, "language": "ZH", "url": "/subtitle/1.zip"}
            subs = [entry] if "sd_id" in query else []
            body, kind = json.dumps({"status": True, "results": [title], "subtitles": subs}).encode(), "application/json"
        else:
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as z:
                z.writestr(FILE, SRT)
            body, kind = data.getvalue(), "application/zip"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name, detail, flush=True)


def shot(name):
    ImageGrab.grab().save(shots / f"{name}.png")


def windows(pid):
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            title, cls = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200)
            user.GetWindowTextW(hwnd, title, 200)
            user.GetClassNameW(hwnd, cls, 200)
            found.append((hwnd, title.value, cls.value, bool(user.IsWindowVisible(hwnd)), rect(hwnd)))
        return True

    user.EnumWindows(proto(each), 0)
    return found


def tops():
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        title = ctypes.create_unicode_buffer(200)
        user.GetWindowTextW(hwnd, title, 200)
        found.append((hwnd, title.value))
        return True

    user.EnumWindows(proto(each), 0)
    return found


def rect(hwnd):
    r = wintypes.RECT()
    user.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def client(hwnd):
    r = wintypes.RECT()
    user.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(r))
    p = wintypes.POINT(0, 0)
    user.ClientToScreen(wintypes.HWND(hwnd), ctypes.byref(p))
    return (p.x, p.y, r.right, r.bottom)


def clipped(hwnd):
    """The part of the window that shows, or None when all of it does."""
    r = wintypes.RECT()
    kind = user.GetWindowRgnBox(wintypes.HWND(hwnd), ctypes.byref(r))
    return None if kind == 0 else (r.left, r.top, r.right, r.bottom)


def mouse(x, y):
    user.SetCursorPos(int(x), int(y))
    user.mouse_event(1, 1, 0, 0, 0)
    user.mouse_event(1, ctypes.c_ulong(-1).value & 0xFFFFFFFF, 0, 0, 0)


def button(down):
    user.mouse_event(2 if down else 4, 0, 0, 0, 0)


COVERS = ["StartMenuExperienceHost.exe", "wsl.exe", "WindowsTerminal.exe", "OpenConsole.exe"]


def uncover():
    for hwnd, title in tops():
        if "hosted-compute-agent" in title:
            user.ShowWindow(wintypes.HWND(hwnd), 6)
        if title == "System Properties":  # Windows telling about its paging file
            user.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)
    subprocess.run(["taskkill", "/f", *[x for n in COVERS for x in ("/im", n)]], capture_output=True)


def launch(pw):
    child = subprocess.Popen([str(app)])
    deadline = time.time() + 120
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/list", timeout=5) as answer:
                urls = [t["url"] for t in json.load(answer)]
            if any("desktopLaunch" in u for u in urls) and any("/overlay" in u for u in urls):
                break
        except OSError:
            pass
        time.sleep(1)
    browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP}")
    while time.time() < deadline:
        for page in [p for c in browser.contexts for p in c.pages]:
            page.wait_for_timeout(100)
            if "desktopLaunch" in page.url and page.locator('input[data-palette="true"]').count():
                page.set_default_timeout(20000)
                return child, browser, page
    shot("no-studio")
    raise SystemExit("studio did not open")


CALL = """([path, method, body]) => fetch(path, {method, headers: {'Content-Type': 'application/json',
  'X-Meowcal-Token': window.__MEOWCAL__?.token || ''}, body: body && JSON.stringify(body)}).then(r => r.json())"""


def close(browser, child, main):
    browser.close()
    user.PostMessageW(wintypes.HWND(main), 0x0010, 0, 0)
    child.wait(timeout=60)
    time.sleep(3)


def wait(what, seconds=60):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if value := what():
            return value
        time.sleep(0.2)
    return None


server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), Site)
threading.Thread(target=server.serve_forever, daemon=True).start()
with sync_playwright() as pw:
    child, browser, studio = launch(pw)
    api = lambda path, method="GET", body=None: studio.evaluate(CALL, [path, method, body])
    status = lambda: api("/api/state").get("status")
    main = next(w[0] for w in windows(child.pid) if w[1] == "Meowcal Sub 2" and w[3])
    api("/api/config", "PUT", {
        "ui": {"language": "en"}, "overlay": {"showInScreenCapture": True},
        "languages": {"source": "en", "target": "zh"},
        "subtitleSources": {"subdl": {"enabled": True, "apiKey": "synthetic-key"}, "opensubtitles": {"enabled": False},
                            "assrt": {"enabled": False}},
    })
    close(browser, child, main)
    child, browser, studio = launch(pw)
    main = next(w[0] for w in windows(child.pid) if w[1] == "Meowcal Sub 2" and w[3])
    region = api("/api/config")["capture"]["region"]
    print("region", region, "windows", windows(child.pid))

    # 1. The largest interface size.
    studio.get_by_role("button", name="Open settings", exact=True).click()
    dialog = studio.get_by_role("dialog", name="Settings", exact=True)
    dialog.get_by_role("button", name="General", exact=True).click()
    dialog.get_by_role("button", name="Large", exact=True).click()
    time.sleep(1)
    shot("1a-interface-size-large")
    box = lambda l: l.evaluate("e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom, innerWidth, innerHeight]; }")
    whole = lambda b: b[0] >= 0 and b[1] >= 0 and b[2] <= b[4] + 1 and b[3] <= b[5] + 1
    places = [box(dialog), box(dialog.get_by_role("button", name="Large", exact=True)), box(studio.locator("[aria-label='Open settings']"))]
    check("at the largest size, Settings and its button are inside the window", all(whole(b) for b in places), str(places))
    studio.keyboard.press("Escape")
    time.sleep(1)

    search = studio.locator('input[data-palette="true"]')
    search.fill("Paper Lanterns")
    search.press("Enter")
    studio.locator(".work-row").first.wait_for()
    studio.locator(".work-row").first.click()
    time.sleep(2)
    shot("0-title-picked")
    print("rows", studio.locator("button").all_inner_texts()[:40])
    ocr = studio.get_by_role("button", name=re.compile("Use on-screen OCR"))
    if ocr.count():
        ocr.first.click()
    studio.get_by_role("button", name=re.compile(re.escape(FILE))).first.click()
    start = studio.get_by_role("button", name="Start OCR and sync")
    wait(lambda: start.count() and start.is_enabled())
    prepared = api("/api/state")["prepared_session"]
    print("prepared", {k: prepared.get(k) for k in ("session_mode", "source_file_name", "target_file_name")})
    check("the test session reads the screen and has a translated file",
          prepared["session_mode"] == "ocr_fallback" and prepared["target_file_name"] == FILE)

    check("at the largest size, Start is inside the window", whole(box(start)), str(box(start)))
    player = subprocess.Popen([sys.executable, str(Path(__file__).with_name("player.py")), str(work), "hold"])
    time.sleep(2)
    uncover()
    before = client(main)

    def begin(minimize=False):
        studio.evaluate("[...document.querySelectorAll('button')].find(b => /Start OCR and sync/.test(b.ariaLabel || b.textContent)).click()")
        selector = next(p for c in browser.contexts for p in c.pages if "selector" in p.url)
        wait(lambda: selector.evaluate("document.visibilityState") == "visible", 20)
        time.sleep(1.5)
        if minimize:
            user.ShowWindow(wintypes.HWND(main), 6)
            time.sleep(0.5)
            print("before the start: minimized", bool(user.IsIconic(wintypes.HWND(main))))
        width, height = selector.evaluate("[innerWidth, innerHeight]")
        left, right, top, bottom = 60, width - 60, height - 190, height - 110
        selector.mouse.move(left, top)
        selector.mouse.down()
        selector.mouse.move((left + right) / 2, (top + bottom) / 2, steps=5)
        selector.mouse.move(right, bottom, steps=5)
        selector.mouse.up()
        time.sleep(0.5)
        selector.locator("#selector-confirm").click()
        def running():
            skip = studio.get_by_role("button", name="Skip and start")
            if skip.count():
                skip.click()
            return status() == "running"
        ok = wait(running, 120)
        wait(lambda: clipped(main) is not None, 20)
        time.sleep(1.5)
        return ok

    def plate():
        return next(w[4] for w in windows(child.pid) if w[2] != "MeowcalLiveEdit" and w[3] and w[0] != main and w[4][2] - w[4][0] > 100)

    def open_controls():
        x = (region[0] + region[2] / 2) if region[2] > 0 else 500
        p = plate()
        mouse((p[0] + p[2]) / 2, (p[1] + p[3]) / 2)
        shown = wait(lambda: (lambda c: c and c[2] - c[0] > 300 and c[3] - c[1] > 30)(clipped(main)), 10)
        time.sleep(1)
        return shown

    def on_screen(locator):
        """Where a control is in screen pixels, whatever the page's zoom."""
        box = locator.evaluate("e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height, devicePixelRatio]; }")
        left, top, _, _ = client(main)
        ratio = box[4]
        return (left + box[0] * ratio, top + box[1] * ratio, box[2] * ratio, box[3] * ratio)

    check("a session starts at the largest size", begin())
    print("windows", windows(child.pid), "clip", clipped(main))
    check("the controls open over the strip", open_controls())
    shot("1b-controls-large")
    clip, place = clipped(main), rect(main)
    shown = (place[0] + clip[0], place[1] + clip[1], place[0] + clip[2], place[1] + clip[3])
    whole, listed = True, []
    for i, b in enumerate(studio.locator(".live-controls button").all()):
        x, y, w, h = on_screen(b)
        inside = x >= shown[0] - 1 and y >= shown[1] - 1 and x + w <= shown[2] + 1 and y + h <= shown[3] + 1
        fits = b.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        listed.append((b.inner_text() or b.get_attribute("aria-label"), [round(v) for v in (x, y, w, h)], inside, fits))
        whole &= inside and (fits or i == 4)
    print("controls", shown, listed)
    check("every control is whole at the largest size", whole and len(listed) >= 6, str(len(listed)))
    x, y, w, h = on_screen(studio.get_by_role("button", name="Stop sync"))
    mouse(x + w / 2, y + h / 2)
    time.sleep(0.5)
    button(True); time.sleep(0.05); button(False)
    check("Stop sync answers a real click at the largest size", wait(lambda: status() != "running", 20), str(status()))
    time.sleep(3)
    minimized = bool(user.IsIconic(wintypes.HWND(main)))
    shot("1c-stopped")
    user.SwitchToThisWindow(wintypes.HWND(main), True)
    time.sleep(1.5)
    after = client(main)
    shot("5a-studio-after-stopping")
    check("after stopping, the studio is in the taskbar and opens at its size", minimized and after == before and clipped(main) is None,
          f"minimized {minimized} {before} {after} clip {clipped(main)}")

    # 5. Minimized just before the session takes the window.
    check("a session starts with the studio minimized", begin(minimize=True))
    print("live window", client(main), clipped(main), "iconic", user.IsIconic(wintypes.HWND(main)))
    check("the controls open after a minimized start", open_controls())
    shot("5b-controls-after-minimized-start")
    x, y, w, h = on_screen(studio.get_by_role("button", name="Stop sync"))
    mouse(x + w / 2, y + h / 2); time.sleep(0.5)
    button(True); time.sleep(0.05); button(False)
    wait(lambda: status() != "running", 20)
    time.sleep(3)
    user.SwitchToThisWindow(wintypes.HWND(main), True)
    time.sleep(1.5)
    shot("5c-studio-after-minimized-start")
    check("minimized before the start, the studio opens from the taskbar at its size", client(main) == before and clipped(main) is None,
          f"{before} {client(main)} clip {clipped(main)}")

    # 4. Straight from recently watched, in a new run of the app.
    close(browser, child, main)
    child, browser, studio = launch(pw)
    main = next(w[0] for w in windows(child.pid) if w[1] == "Meowcal Sub 2" and w[3])
    studio.locator(".watched-row").first.wait_for()
    shot("4a-recently-watched")
    began = time.time()
    studio.locator(".watched-title").first.click()
    start = studio.get_by_role("button", name="Start OCR and sync")
    ready = wait(lambda: start.count() and start.is_enabled())
    prepared = api("/api/state")["prepared_session"] or {}
    time.sleep(1)
    shot("4b-prepared-from-recently-watched")
    check("a title watched with OCR and a translated file is prepared in one click",
          ready and prepared.get("session_mode") == "ocr_fallback" and prepared.get("target_file_name") == FILE,
          f"{time.time() - began:.1f}s {prepared.get('session_mode')} {prepared.get('target_file_name')}")

    # 2. Languages cannot change in Settings during a session.
    uncover()
    check("the session from recently watched starts", begin())
    open_controls()

    def settings():
        open_controls()
        studio.get_by_role("button", name="Style", exact=True).click()
        studio.get_by_role("button", name="More settings").click()
        dialog.wait_for()
        time.sleep(1.5)

    dialog = studio.get_by_role("dialog", name="Settings", exact=True)
    settings()
    dialog.get_by_role("button", name="Translation", exact=True).click()
    time.sleep(0.5)
    uncover()
    shot("2-languages-during-a-session")
    pickers = [dialog.get_by_role("button", name=re.compile(f"^{s} language: ")).is_disabled() for s in ("Source", "Target")]
    check("both languages are greyed out in Settings during a session, with the reason",
          all(pickers) and dialog.get_by_text("Stop sync to change languages here.").is_visible(), str(pickers))

    # 3. An edit that was not saved, then a drag, then another edit that is saved.
    reader = dialog.get_by_role("combobox", name="Subtitle recognition")
    was = reader.input_value()
    reader.select_option("windows" if was != "windows" else "ppOcrV6")
    shot("3a-edit-not-saved")
    dialog.get_by_title("Close settings").click()
    wait(lambda: clipped(main) is not None, 20)
    (work / "play").touch()
    strip = next(p for c in browser.contexts for p in c.pages if "/overlay" in p.url)
    line = lambda: strip.locator("#line").inner_text().strip()
    print("line", wait(lambda: "旧车站" in line() and line(), 30))
    time.sleep(2)
    uncover()
    open_controls()
    shot("3b-strip-before-the-drag")
    old = plate()
    print("plate", old, [w for w in windows(child.pid) if w[3]])
    x, y = (old[0] + old[2]) / 2, old[1] + 16
    user.WindowFromPoint.argtypes = [wintypes.POINT]
    mouse(x, y); time.sleep(0.6)
    print('under the pointer', user.WindowFromPoint(wintypes.POINT(int(x), int(y))), [w[:3] for w in windows(child.pid) if w[2] == 'MeowcalLiveEdit'])
    button(True)
    for step in range(1, 21):
        mouse(x - 2 * step, y - 15 * step); time.sleep(0.03)
    time.sleep(0.3); button(False)
    time.sleep(1.5)
    moved = plate()
    position = api("/api/config")["plate"]["position"]
    shot("3b-strip-dragged")
    check("the strip moves with the drag and its place is saved", moved != old and position is not None, f"{old} {moved} {position}")
    settings()
    dialog.get_by_role("button", name="Translation", exact=True).click()
    check("the edit that was not saved is gone", dialog.get_by_role("combobox", name="Subtitle recognition").input_value() == was)
    dialog.get_by_role("button", name="Subtitle sources", exact=True).click()
    dialog.get_by_placeholder("SubDL API key").fill("synthetic-key-2")
    dialog.get_by_role("button", name="Save changes").click()
    dialog.get_by_text("Settings saved.").wait_for()
    dialog.get_by_title("Close settings").click()
    wait(lambda: clipped(main) is not None, 20)
    time.sleep(2)
    uncover()
    open_controls()
    shot("3c-after-saving-another-setting")
    stored = tomllib.loads(config.read_text(encoding="utf-8"))
    check("saving another setting leaves the strip where it was dragged",
          api("/api/config")["plate"]["position"] == position and abs(plate()[1] - moved[1]) <= 2
          and "synthetic-key-2" in config.read_text(encoding="utf-8"),
          f"{moved} {plate()} {stored.get('plate')}")

    # A file in the other Chinese script does not count as the chosen one.
    open_controls()
    studio.locator(".live-controls-language").click()
    studio.get_by_role("searchbox").fill("zht")
    studio.locator(".live-languages-choices button").first.click()
    text = wait(lambda: "舊" in line() and line(), 30) or line()
    time.sleep(1)
    shot("6-traditional-chosen")
    check("with only a Simplified file, Traditional chosen shows Traditional", "舊" in text and "旧" not in text, text)
    (work / "quit").touch()
    api("/api/session/stop", "POST")
    time.sleep(3)
    print("asked of the site", asked)
    close(browser, child, main)

failed = [name for name, ok in results if not ok]
print("SUMMARY five", len(results) - len(failed), "passed", len(failed), "failed", failed)
sys.exit(bool(failed))
