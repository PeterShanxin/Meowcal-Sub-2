"""Drive the real desktop shell over a synthetic player, before or after the change."""
import asyncio, ctypes, json, os, subprocess, sys, threading, time, traceback, urllib.request
from ctypes import wintypes
from pathlib import Path

ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
from PIL import Image, ImageDraw, ImageGrab
from playwright.sync_api import sync_playwright

which, repo, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
AFTER = which != "before"
if which == "after125": print("scale", ctypes.WinDLL("user32").SystemParametersInfoW(0x9F, 1, None, 1)); time.sleep(3)
sys.path[:0] = [str(repo / "src"), str(repo)]
from meocosub2 import auth
from meocosub2.cli import studio_http_server
from tests.test_subtitle_editor import editor_server

user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
user.GetForegroundWindow.restype = wintypes.HWND
user.WindowFromPoint.restype = wintypes.HWND
for f in ("GetWindowRect", "ClientToScreen", "IsWindowVisible", "IsIconic", "ShowWindow"): getattr(user, f).argtypes = None
gdi.CreateRectRgn.restype = wintypes.HANDLE
user.GetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE]
gdi.DeleteObject.argtypes = [wintypes.HANDLE]
gdi.GetRgnBox.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.RECT)]
W, H = ImageGrab.grab().size
print("screen", W, H, "windows", sys.getwindowsversion().build)
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name, detail, flush=True)


def cursor():
    p = wintypes.POINT(); user.GetCursorPos(ctypes.byref(p)); return p.x, p.y


def grab(box=None):
    image = ImageGrab.grab(bbox=box)
    x, y = cursor(); x -= box[0] if box else 0; y -= box[1] if box else 0
    arrow = [(0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12)]
    ImageDraw.Draw(image).polygon([(x + a, y + b) for a, b in arrow], fill="white", outline="black")
    return image


def shot(name, box=None):
    grab(box).save(out / f"{name}.png")


def move(to, seconds=0.35):
    x0, y0 = cursor(); n = max(2, int(seconds * 60))
    for i in range(1, n + 1):
        t = i / n; t = t * t * (3 - 2 * t)
        user.SetCursorPos(int(x0 + (to[0] - x0) * t), int(y0 + (to[1] - y0) * t)); time.sleep(seconds / n)


def click():
    user.mouse_event(2, 0, 0, 0, 0); time.sleep(0.05); user.mouse_event(4, 0, 0, 0, 0)


def key(*codes):
    for c in codes: user.keybd_event(c, 0, 0, 0); time.sleep(0.03)
    for c in reversed(codes): user.keybd_event(c, 0, 2, 0); time.sleep(0.03)


class Recorder(threading.Thread):
    def __init__(self, box): super().__init__(daemon=True); self.box, self.frames, self.on = box, [], True; self.start()
    def run(self):
        while self.on:
            at = time.time(); self.frames.append((at, grab(self.box))); time.sleep(max(0, 1 / 15 - (time.time() - at)))
    def save(self, name):
        self.on = False; self.join()
        d = out / name; d.mkdir(exist_ok=True)
        for i, (_, f) in enumerate(self.frames): f.save(d / f"{i:03d}.jpg", quality=92)
        print(name, len(self.frames), "frames", round(self.frames[-1][0] - self.frames[0][0], 2), "s")


def windows(pid):
    found = {}
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        p = wintypes.DWORD(); user.GetWindowThreadProcessId(h, ctypes.byref(p))
        t = ctypes.create_unicode_buffer(200); user.GetWindowTextW(h, t, 200)
        if p.value == pid and t.value: found.setdefault(t.value, h)
        return True
    user.EnumWindows(proto(each), 0); return found


def seen_rect(hwnd):
    """What is left of a window after its clip, on the desktop; None when nothing is."""
    if not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd): return None
    r = wintypes.RECT(); user.GetWindowRect(hwnd, ctypes.byref(r))
    region = gdi.CreateRectRgn(0, 0, 0, 0); kind = user.GetWindowRgn(hwnd, region)
    if kind == 1: gdi.DeleteObject(region); return None
    if kind == 0: gdi.DeleteObject(region); return (r.left, r.top, r.right, r.bottom)
    b = wintypes.RECT(); gdi.GetRgnBox(region, ctypes.byref(b)); gdi.DeleteObject(region)
    return (r.left + b.left, r.top + b.top, r.left + b.right, r.top + b.bottom)


def until(test, seconds):
    began = time.time()
    while time.time() - began < seconds:
        if test(): return round(time.time() - began, 2)
        time.sleep(0.02)
    return None


# ---- the backend, with no engine behind it
import meocosub2.overlay.controller as controller_module
from meocosub2 import engine
controller_module.engine.status = lambda: engine.EngineStatus("ready", "Local translation is installed.")
work = out / "work"; work.mkdir(exist_ok=True)
app = editor_server(work)
config = app.controller.config
config.subdl_api_key = "key"; config.ui_language = "zh-CN"; config.overlay_port = 8765; config.sync_bias_ms = 0
REGION = [W // 2 - 400, H - 320, 800, 80]
config.capture_region = REGION
app._allowed_origins = {"http://127.0.0.1:8765"}
auth.publish_runtime(app._access_token, 8765)
loop_box = {}
def serve():
    async def main(): loop_box["loop"] = asyncio.get_running_loop(); await studio_http_server(app).serve()
    asyncio.run(main())
threading.Thread(target=serve, daemon=True).start()
until(lambda: "loop" in loop_box, 10); time.sleep(1)
def do(coroutine): return asyncio.run_coroutine_threadsafe(coroutine, loop_box["loop"]).result(10)
def say(text, source="matched"): do(app.controller.broadcast_overlay_subtitle(text, source))
def push(): do(app.controller._emit_app_state())

player = subprocess.Popen([sys.executable, str(Path(__file__).with_name("player.py")), str(REGION[1] + REGION[3] // 2)])
subprocess.run(["taskkill", "/f", "/im", "StartMenuExperienceHost.exe"], capture_output=True)
user.FindWindowW.restype = wintypes.HWND
user.ShowWindow(user.FindWindowW("Shell_TrayWnd", None), 0)
time.sleep(2)
exe = repo / "src-tauri/target/debug/meowcal-sub-2-shell.exe"
CDP = 9333
child = subprocess.Popen([str(exe)], env=dict(os.environ, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={CDP}"))


def pages_up():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/list", timeout=3) as a: urls = [t["url"] for t in json.load(a)]
        return any("desktopLaunch" in u for u in urls) and any("/overlay" in u for u in urls)
    except OSError: return False


def run(pw):
    if not until(pages_up, 60): shot("no-app"); raise SystemExit("the app's pages did not appear")
    browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP}")
    page = lambda part: next(p for c in browser.contexts for p in c.pages if part in p.url)
    studio = page("desktopLaunch"); time.sleep(4)
    main = windows(child.pid)["Meowcal Sub 2"]
    before_rect = wintypes.RECT(); user.GetWindowRect(main, ctypes.byref(before_rect))
    user.SetCursorPos(80, 200)
    from dataclasses import replace
    state = app.controller._state
    state.prepared_session = replace(state.prepared_session, title="Harbor", feature_id="ep")
    state.search_matches = [{"matchId": "ep", "title": "Night Ferry", "parentTitle": "Harbor", "season": 1, "episode": 2}]
    state.subtitle_match = "matching"; state.status = "running"
    video = (REGION[0] - 200, H - 420, REGION[0] + REGION[2] + 200, H)
    intro = Recorder(video)
    push(); time.sleep(0.6); say("我在旧车站等了你一整夜。")
    names = windows(child.pid); print("dpr", studio.evaluate("devicePixelRatio"))
    plate_h = names["Meowcal Subtitles"]; dpr = studio.evaluate("devicePixelRatio")
    def opened():
        r = seen_rect(main); return r if r and r[2] - r[0] > 480 * dpr else None
    def pill_text(): return studio.evaluate("document.querySelector('.live-controls-pill').textContent")
    def follow(state): do(app.controller._report_match(state))

    def plate():
        r = wintypes.RECT(); user.GetWindowRect(plate_h, ctypes.byref(r))
        w = page("/overlay").evaluate("document.getElementById('plate').getBoundingClientRect().width * devicePixelRatio")
        m = (r.left + r.right) // 2
        return (int(m - w / 2), r.top, int(m + w / 2), r.bottom)

    if not AFTER:
        time.sleep(1.5); intro.on = False
        shot("rest-full"); shot("rest", video); print("resting", seen_rect(main), "plate", plate())
        shot("corner-rest", (W - 460, 0, W, 90))
        say("今晚的船票已经卖完了。", "translated"); time.sleep(0.6); shot("provisional", video)
        move((W - 38, 38)); time.sleep(0.9); shot("corner-open", (W - 460, 0, W, 90)); shot("open-full")
        move((80, 200)); time.sleep(0.6)
    else:
        t = until(lambda: seen_rect(main), 3); check("a status shows when a session starts", t is not None, t)
        time.sleep(0.9); shot("status-matching", video); r, p = seen_rect(main), plate(); print("status", r, "plate", p, "region", REGION)
        check("it is a pill just below the plate, centred on it", r and r[2] - r[0] < 200 * dpr and 0 < r[1] - p[3] <= 14 and abs(r[0] + r[2] - p[0] - p[2]) <= 4, (r, p))
        check("and says the match is under way", pill_text() == "正在匹配字幕", pill_text())
        time.sleep(0.6); follow("matched"); time.sleep(0.7); shot("status-matched", video); r2 = seen_rect(main)
        check("the match replaces it at its own width", r2 and r2[2] - r2[0] > r[2] - r[0], (r, r2)); check("and names the episode", pill_text() == "已匹配HarborS01E02", pill_text())
        t = until(lambda: seen_rect(main) is None, 5); check("it goes away by itself", t is not None and t < 3.2, t)
        time.sleep(0.8); intro.save("start"); clip = Recorder(video)
        follow("matching"); say("今晚的船票已经卖完了。", "translated"); time.sleep(0.8); check("losing the place briefly shows nothing", seen_rect(main) is None)
        follow("matched"); say("我在旧车站等了你一整夜。"); time.sleep(0.8); check("nor does finding it again", seen_rect(main) is None)
        clip.on = False; clip = Recorder(video); time.sleep(0.6)
        follow("matching"); say("今晚的船票已经卖完了。", "translated"); time.sleep(0.9); follow("unmatched"); time.sleep(0.8); shot("status-unmatched", video)
        check("not matching for long is said", seen_rect(main) and pill_text() == "暂未匹配，AI 翻译中", pill_text())
        until(lambda: seen_rect(main) is None, 5); time.sleep(0.5); say("我在旧车站等了你一整夜。"); follow("matched"); time.sleep(0.7)
        check("and so is matching after that", seen_rect(main) is not None, seen_rect(main)); r = seen_rect(main); shot("status-again", video)
        move(((r[0] + r[2]) // 2, (r[1] + r[3]) // 2), 0.4); t = until(opened, 1.5); check("the pointer opens the controls from the status", t is not None, t)
        time.sleep(0.6); move((video[0] + 60, video[1] + 60), 0.4); until(lambda: seen_rect(main) is None, 5); time.sleep(0.6); clip.save("unmatched"); p = plate()
        time.sleep(0.3); shot("rest-full"); shot("rest", video)
        cx, cy = (p[0] + p[2]) // 2, (p[1] + p[3]) // 2
        fg = user.GetForegroundWindow()
        clip = Recorder(video)
        time.sleep(0.8); move((cx, cy), 0.6)
        t = until(opened, 1.5); check("moving onto the plate opens them", t is not None, t)
        time.sleep(0.35); r = seen_rect(main)
        check("opening them does not take focus from the player", user.GetForegroundWindow() == fg)
        plus = studio.get_by_role("button", name="字幕提前显示").bounding_box(); dpr = studio.evaluate("devicePixelRatio")
        def at(b):
            inner = wintypes.POINT(0, 0); user.ClientToScreen(main, ctypes.byref(inner))
            return (int(inner.x + (b["x"] + b["width"] / 2) * dpr), int(inner.y + (b["y"] + b["height"] / 2) * dpr))
        move(at(plus), 0.4); time.sleep(0.2); click(); time.sleep(0.35); click(); time.sleep(0.4)
        check("clicking + twice moves the timing by 0.2 s", app.controller.config.sync_bias_ms == 200, app.controller.config.sync_bias_ms)
        shot("open", video); shot("open-full")
        bar = studio.locator(".live-controls-status").inner_text().split(); check("the controls keep saying what matched", bar == ["已匹配", "Harbor", "S01E02"], bar)
        follow("translating"); time.sleep(0.3); shot("open-translating", video); follow("unmatched"); time.sleep(0.3); shot("open-unmatched", video); follow("matching"); time.sleep(0.3); shot("open-matching", video); follow("matched"); time.sleep(0.3)
        move((video[0] + 60, video[1] + 60), 0.5); until(lambda: seen_rect(main) is None, 3); time.sleep(0.9); clip.save("hover")
        move((cx, cy), 0.3); until(opened, 2); move(at(plus), 0.3); r = seen_rect(main)
        say("末班车早就开走了，\n可我还是没有走。"); time.sleep(0.7)
        shot("open-two-lines", video)
        check("a taller line leaves them where the pointer is", seen_rect(main)[:2] == r[:2], (seen_rect(main), r))
        say("她推开门，什么也没说。"); time.sleep(0.5)
        user.SetCursorPos((p[0] + p[2]) // 2, (p[1] + p[3]) // 2 - 5); time.sleep(0.4); first = seen_rect(main)
        say("末班车早就开走了，\n可我还是没有走。"); time.sleep(0.7); second, two = seen_rect(main), plate(); shot("two-lines-settled", video)
        check("after a two-row line they leave room for it", second and second[1] >= two[3] and second == first, (first, second, two))
        say("她推开门，什么也没说。"); time.sleep(0.5)
        move((video[0] + 60, video[1] + 60), 0.5); gone = time.time()
        t = until(lambda: seen_rect(main) is None, 3); check("moving away closes them", t is not None, t)
        # crossing
        user.SetCursorPos(cx, p[1] - 60); time.sleep(0.8); seen = False
        for y in range(p[1] - 60, p[3] + 70, 18): user.SetCursorPos(cx, y); time.sleep(0.008)
        quick = until(opened, 0.8); check("crossing the plate quickly does not open them", quick is None, quick)
        user.SetCursorPos(80, 200)
        # model line
        say("今晚的船票已经卖完了。", "translated"); time.sleep(0.6); shot("provisional", video)
        # tray and a second start share one path
        say(""); time.sleep(0.4)
        subprocess.Popen([str(exe)]); t = until(opened, 6)
        check("bringing the app forward with no line showing opens them", t is not None, t); time.sleep(5)
        check("and holds them open", seen_rect(main) is not None); shot("held", video)
        check("the app has the keyboard", user.GetForegroundWindow() == main)
        for _ in range(6):
            key(0x09); time.sleep(0.15)
            if studio.evaluate("document.activeElement.getAttribute('aria-label')") == "字幕延后显示": break
        key(0x0D); time.sleep(0.5); shot("keyboard", video)
        check("Tab and Enter reach the timing control", app.controller.config.sync_bias_ms == 100, app.controller.config.sync_bias_ms)
        user.SetCursorPos(200, 260); click(); t = until(lambda: seen_rect(main) is None, 2); user.SetCursorPos(80, 200)
        check("going back to the player closes them", t is not None, t)
        key(0x12, 0x09); t = until(lambda: seen_rect(main), 3); print("foreground is app:", user.GetForegroundWindow() == main)
        check("Alt+Tab opens them", t is not None, t); time.sleep(0.5)
        user.SetCursorPos(200, 260); click(); until(lambda: seen_rect(main) is None, 2); user.SetCursorPos(80, 200)
        # minimized
        user.ShowWindow(main, 6); time.sleep(0.5); say("我在旧车站等了你一整夜。"); time.sleep(0.4)
        move((cx, cy), 0.3); t = until(opened, 2); check("they open from the plate even if the app was minimized", t is not None, t)
        move((80, 200)); until(lambda: seen_rect(main) is None, 3)
        # a warning
        app.controller._state.warning_message = "PP-OCRv6 could not start. Using Windows OCR."; push()
        t = until(opened, 2); check("a new warning opens them", t is not None, t); time.sleep(0.5); shot("warning", video)
        t = until(lambda: seen_rect(main) is None, 10); check("and they close again", t is not None, t)
        move((cx, cy), 0.3); until(opened, 2); time.sleep(0.5); shot("after-warning", video)
        check("the next look starts with the controls", studio.get_by_role("button", name="停止同步").count() == 1)
        # reselect, near the right edge and at the bottom of the screen
        move(at(studio.get_by_role("button", name="选区").bounding_box()), 0.3); time.sleep(0.2); click()
    if not AFTER:
        user.SetCursorPos(80, 200)
        studio.evaluate("window.__TAURI__.core.invoke('open_area_selector')")
    selector = page("selector"); sel = windows(child.pid)["Select Capture Area"]
    t = until(lambda: user.IsWindowVisible(sel), 8); time.sleep(1.5)
    user.SetCursorPos(W - 150, H - 190); time.sleep(0.2); user.mouse_event(2, 0, 0, 0, 0)
    move((W - 20, H - 120), 0.4); user.mouse_event(4, 0, 0, 0, 0); time.sleep(0.6)
    shot("selector-right"); shot("selector-right-crop", (W - 620, H - 330, W, H - 60))
    print("toolbar", selector.evaluate("JSON.stringify(document.getElementById('selector-toolbar').getBoundingClientRect())"), "inner", selector.evaluate("innerWidth"))
    if AFTER:
        box = selector.locator("#selector-confirm").bounding_box(); s = selector.evaluate("devicePixelRatio")
        move((int((box["x"] + box["width"] / 2) * s), int((box["y"] + box["height"] / 2) * s)), 0.3); time.sleep(0.2); click(); time.sleep(1.5)
        say("我在旧车站等了你一整夜。"); time.sleep(0.8)
        r, p, region = seen_rect(main), plate(), list(app.controller.config.capture_region)
        print("region", region, "plate", p, "controls", r); shot("moved-full")
        check("a new region moves the plate and shows the controls beside it", r is not None and region != REGION, r)
        if r:
            check("still off the region and on the screen", (r[3] <= region[1] or r[1] >= region[1] + region[3] or r[0] >= region[0] + region[2] or r[2] <= region[0]) and r[0] >= 0 and r[2] <= W and r[3] <= H)
        user.SetCursorPos(80, 200); t = until(lambda: seen_rect(main) is None, 7); check("then they close", t is not None, t)
        # a region above the plate's room: plate beside the edge
        for name, region in (("plate-above", [W // 2 - 400, H - 100, 800, 80]), ("plate-at-edge", [W // 2 - 400, H - 185, 800, 80])):
            app.controller.config.capture_region = region; app.controller._state.warning_message = "PP-OCRv6 could not start. Using Windows OCR." if name == "plate-above" else ""
            do(app.controller.stop_session()); time.sleep(1.5)
            if name == "plate-above":
                r2 = wintypes.RECT(); user.GetWindowRect(main, ctypes.byref(r2))
                same = all(abs(getattr(r2, k) - getattr(before_rect, k)) <= 2 for k, _ in r2._fields_)
                check("stopping gives the studio window back", seen_rect(main) and same, (seen_rect(main), [getattr(before_rect, k) for k, _ in r2._fields_])); shot("stopped")
            app.controller._state.subtitle_match = "matching"; app.controller._state.status = "running"; push(); time.sleep(0.8); say("我在旧车站等了你一整夜。"); time.sleep(0.9)
            r, p = seen_rect(main), plate(); print(name, "region", region, "plate", p, "controls", r); shot(name, video)
            if name == "plate-above": check("a warning present at the start shows then", opened() and studio.locator(".live-controls-warning").count() == 1, r)
            check(name + ": off the region", r and (r[3] <= region[1] or r[1] >= region[1] + region[3]), r)
            check(name + ": the status is next to the plate", r and (abs(r[0] + r[2] - p[0] - p[2]) <= 4 or 0 < r[0] - p[2] <= 14 or 0 < p[0] - r[2] <= 14), (r, p))
        # the button itself ends the session
        p = plate(); move(((p[0] + p[2]) // 2, (p[1] + p[3]) // 2), 0.3); check("they open there too", until(opened, 2) is not None); time.sleep(0.4); r = seen_rect(main); shot("edge-open", video)
        check("off the region or beside it", r and (r[3] <= region[1] or r[1] >= region[1] + region[3]) and r[0] >= 0 and r[2] <= W and r[3] <= H, r)
        move(at(studio.get_by_role("button", name="停止同步").bounding_box()), 0.3); time.sleep(0.2); click(); time.sleep(1.2)
        check("Stop sync ends the session", app.controller._state.status == "idle", app.controller._state.status)
        check("the plate is gone after stopping", not user.IsWindowVisible(plate_h))
        shot("stopped-by-button")


try:
    with sync_playwright() as pw: run(pw)
except BaseException:
    traceback.print_exc(); shot("error"); results.append(("no error", False))
finally:
    log = Path(os.environ["APPDATA"]) / "meowcal-sub-2/logs/meowcal-sub-2.events.jsonl"
    if log.exists(): print("\n".join(l for l in log.read_text(encoding="utf-8").splitlines() if "failed" in l)[-3000:])
    child.kill(); player.kill()
bad = [n for n, ok in results if not ok]
print("SUMMARY", len(results) - len(bad), "passed;", len(bad), "failed", bad, flush=True)
os._exit(1 if bad else 0)
