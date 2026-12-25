"""The real desktop shell over a synthetic player, with the backend in this process."""
import asyncio, ctypes, json, os, subprocess, sys, threading, time, urllib.request
from ctypes import wintypes
from pathlib import Path

ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
from PIL import Image, ImageDraw, ImageGrab

HERE = Path(__file__).parent
user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
for name in ("GetForegroundWindow", "WindowFromPoint", "FindWindowW", "GetAncestor"): getattr(user, name).restype = wintypes.HWND
user.WindowFromPoint.argtypes = [wintypes.POINT]
user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
gdi.CreateRectRgn.restype = wintypes.HANDLE
user.GetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE]
gdi.DeleteObject.argtypes = [wintypes.HANDLE]
gdi.GetRgnBox.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.RECT)]
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok))); print(("PASS " if ok else "FAIL ") + name, detail, flush=True); return ok


def info(name, detail=""): print("INFO " + name, detail, flush=True)


def set_scale(steps):
    print("scale steps", steps, user.SystemParametersInfoW(0x9F, steps, None, 1), flush=True); time.sleep(3)


def cursor():
    p = wintypes.POINT(); user.GetCursorPos(ctypes.byref(p)); return p.x, p.y


def over(r):
    """Every visible window that reaches into the region, with its class and program."""
    found = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def look(h, _):
        a, b, c_, d = rect(h)
        if user.IsWindowVisible(wintypes.HWND(h)) and a < r[0] + r[2] and c_ > r[0] and b < r[1] + r[3] and d > r[1]:
            n = ctypes.create_unicode_buffer(80); user.GetClassNameW(wintypes.HWND(h), n, 80); pid = wintypes.DWORD(); user.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(pid)); found.append((n.value, pid.value, (a, b, c_, d)))
        return True
    user.EnumWindows(look, 0); return found


def grab(box=None):
    image = ImageGrab.grab(bbox=box, all_screens=True)
    x, y = cursor(); x -= box[0] if box else 0; y -= box[1] if box else 0
    k = 1.4; arrow = [(0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12)]
    ImageDraw.Draw(image).polygon([(x + a * k, y + b * k) for a, b in arrow], fill="white", outline="black")
    return image


def move(to, seconds=0.35):
    x0, y0 = cursor(); n = max(2, int(seconds * 60))
    for i in range(1, n + 1):
        t = i / n; t = t * t * (3 - 2 * t)
        user.SetCursorPos(int(round(x0 + (to[0] - x0) * t)), int(round(y0 + (to[1] - y0) * t))); time.sleep(seconds / n)


def down(): user.mouse_event(2, 0, 0, 0, 0)
def up(): user.mouse_event(4, 0, 0, 0, 0)
def click(): down(); time.sleep(0.05); up()
def drag(start, end, seconds=0.8, hold=0.15):
    move(start, 0.3); time.sleep(0.1); down(); time.sleep(0.08); move(end, seconds); time.sleep(hold); up()
def key(*codes):
    for c in codes: user.keybd_event(c, 0, 0, 0); time.sleep(0.03)
    for c in reversed(codes): user.keybd_event(c, 0, 2, 0); time.sleep(0.03)


class Recorder(threading.Thread):
    def __init__(self, box, fps=15): super().__init__(daemon=True); self.box, self.frames, self.on, self.fps = box, [], True, fps; self.start()
    def run(self):
        while self.on:
            at = time.time(); self.frames.append((at, grab(self.box))); time.sleep(max(0, 1 / self.fps - (time.time() - at)))
    def save(self, folder):
        self.on = False; self.join(); folder.mkdir(parents=True, exist_ok=True)
        for i, (_, f) in enumerate(self.frames): f.save(folder / f"{i:03d}.jpg", quality=92)
        print(folder.name, len(self.frames), "frames", round(self.frames[-1][0] - self.frames[0][0], 2), "s")


def windows(pid):
    """Every top-level window of a process: (handle, title, class)."""
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        p = wintypes.DWORD(); user.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(p))
        t = ctypes.create_unicode_buffer(200); user.GetWindowTextW(wintypes.HWND(h), t, 200)
        c = ctypes.create_unicode_buffer(200); user.GetClassNameW(wintypes.HWND(h), c, 200)
        if p.value == pid: found.append((h, t.value, c.value))
        return True
    user.EnumWindows(proto(each), 0); return found


def rect(h):
    r = wintypes.RECT(); user.GetWindowRect(wintypes.HWND(h), ctypes.byref(r)); return (r.left, r.top, r.right, r.bottom)


def seen_rect(h):
    """What is left of a window after its clip, on the desktop; None when nothing is."""
    h = wintypes.HWND(h)
    if not user.IsWindowVisible(h) or user.IsIconic(h): return None
    r = rect(h.value); region = gdi.CreateRectRgn(0, 0, 0, 0); kind = user.GetWindowRgn(h, region)
    if kind == 1: gdi.DeleteObject(region); return None
    if kind == 0: gdi.DeleteObject(region); return r
    b = wintypes.RECT(); gdi.GetRgnBox(region, ctypes.byref(b)); gdi.DeleteObject(region)
    return (r[0] + b.left, r[1] + b.top, r[0] + b.right, r[1] + b.bottom)


def owner(point):
    """The process and class of the window a click at this point would reach."""
    h = user.GetAncestor(user.WindowFromPoint(wintypes.POINT(*point)), 2)
    p = wintypes.DWORD(); user.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(p)); return p.value, h


def until(test, seconds):
    began = time.time()
    while time.time() - began < seconds:
        if test(): return round(time.time() - began, 2)
        time.sleep(0.02)
    return None


class Stage:
    CDP = 9333

    def __init__(self, repo, out, region, player=("player.py",), topmost=False, language="zh-CN"):
        def quiet():
            while True: subprocess.run(["taskkill", "/f", "/im", "wsl.exe", "/im", "StartMenuExperienceHost.exe", "/im", "SearchHost.exe"], capture_output=True); time.sleep(0.7)
        threading.Thread(target=quiet, daemon=True).start()
        def hide():
            # The runner's own terminals come up over the player.
            while True:
                for name, title in (("CASCADIA_HOSTING_WINDOW_CLASS", None), ("ConsoleWindowClass", None), ("#32770", "System Properties")):
                    h = user.FindWindowW(name, title)
                    if h and user.IsWindowVisible(wintypes.HWND(h)): print('HID', name, rect(h), round(time.time(), 2), flush=True); user.ShowWindow(wintypes.HWND(h), 0)
                time.sleep(0.01)
        threading.Thread(target=hide, daemon=True).start()
        self.repo, self.out = Path(repo).resolve(), Path(out).resolve(); self.out.mkdir(parents=True, exist_ok=True)
        os.environ["APPDATA"] = str(self.out / "appdata"); (self.out / "appdata").mkdir(exist_ok=True)
        sys.path[:0] = [str(self.repo / "src"), str(self.repo)]
        from meocosub2 import auth, engine
        from meocosub2.cli import studio_http_server
        from tests.test_subtitle_editor import editor_server
        import meocosub2.overlay.controller as cm
        self.cm = cm; cm.engine.status = lambda: engine.EngineStatus("ready", "Local translation is installed.")
        work = self.out / "work"; work.mkdir(exist_ok=True)
        self.app = editor_server(work); self.controller = self.app.controller
        c = self.controller.config
        c.subdl_api_key = "key"; c.ui_language = language; c.overlay_port = 8765; c.sync_bias_ms = 0; c.capture_region = list(region)
        self.app._allowed_origins = {"http://127.0.0.1:8765"}
        auth.publish_runtime(self.app._access_token, 8765)
        box = {}
        async def main(): box["loop"] = asyncio.get_running_loop(); await studio_http_server(self.app).serve()
        threading.Thread(target=lambda: asyncio.run(main()), daemon=True).start()
        until(lambda: "loop" in box, 10); time.sleep(1); self.loop = box["loop"]
        self.player = None
        if player: self.play(player, topmost)
        user.ShowWindow(user.FindWindowW("Shell_TrayWnd", None), 0)
        # A fresh ARM64 runner still shows the first-run privacy page over everything.
        for name in ("StartMenuExperienceHost", "WWAHost", "UserOOBEBroker", "FirstLogonAnim", "msoobe", "CloudExperienceHostBroker"): subprocess.run(["taskkill", "/f", "/im", name + ".exe"], capture_output=True)
        time.sleep(1.5)
        agent = user.FindWindowW('ConsoleWindowClass', None)
        if agent: user.ShowWindow(wintypes.HWND(agent), 0)
        for spot in ((80, 100), (user.GetSystemMetrics(0) // 2, user.GetSystemMetrics(1) // 2)):
            pid, h = owner(spot); t = ctypes.create_unicode_buffer(200); user.GetClassNameW(wintypes.HWND(h), t, 200)
            info(f"on top at {spot}", (t.value, subprocess.run(["tasklist", "/fi", f"pid eq {pid}", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout.strip()))
        self.exe = self.repo / "src-tauri/target/debug/meowcal-sub-2-shell.exe"
        self.child = subprocess.Popen([str(self.exe)], env=dict(os.environ, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={self.CDP}"))

    def play(self, player, topmost=False):
        if self.player: self.player.kill()
        self.player = subprocess.Popen([sys.executable, str(HERE / player[0]), *map(str, player[1:])], env=dict(os.environ, TOPMOST="1" if topmost else ""))

    def do(self, coroutine, timeout=20): return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)
    def say(self, text, source="matched"): self.do(self.controller.broadcast_overlay_subtitle(text, source))
    def push(self): self.do(self.controller._emit_app_state())

    def connect(self, pw):
        def up():
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.CDP}/json/list", timeout=3) as a: urls = [t["url"] for t in json.load(a)]
                return any("desktopLaunch" in u for u in urls) and any("/overlay" in u for u in urls)
            except OSError: return False
        if not until(up, 90): grab().save(self.out / "no-app.png"); raise SystemExit("the app's pages did not appear")
        for attempt in range(6):
            self.browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{self.CDP}"); time.sleep(3)
            urls = [p.url for c in self.browser.contexts for p in c.pages]; info("pages", [u.split("token")[0] for u in urls])
            if any("desktopLaunch" in u for u in urls): break
            self.browser.close(); time.sleep(5)
        self.studio = self.page("desktopLaunch")
        names = {t: h for h, t, _ in windows(self.child.pid) if t}
        self.main, self.strip = names["Meowcal Sub 2"], names["Meowcal Subtitles"]; self.names = names
        self.dpr = self.studio.evaluate("devicePixelRatio"); info("dpr", self.dpr)

    def page(self, part): return next(p for c in self.browser.contexts for p in c.pages if part in p.url)

    def begin(self, match="matching"):
        """A session as the studio sees it, without a capture loop behind it."""
        from dataclasses import replace
        state = self.controller._state
        state.prepared_session = replace(state.prepared_session, title="Harbor", feature_id="ep")
        state.search_matches = [{"matchId": "ep", "title": "Night Ferry", "parentTitle": "Harbor", "season": 1, "episode": 2}]
        state.subtitle_match = match; state.status = "running"; self.push()

    def opened(self):
        r = seen_rect(self.main); return r if r and r[2] - r[0] > 440 * self.dpr else None

    def plate(self):
        """The strip as drawn, whether or not it has text."""
        r = rect(self.strip)
        b = self.page("/overlay").evaluate("(() => { const b = document.getElementById('plate').getBoundingClientRect(); return [b.x, b.y, b.width, b.height].map(v => v * devicePixelRatio) })()")
        return tuple(int(round(v)) for v in (r[0] + b[0], r[1] + b[1], r[0] + b[0] + b[2], r[1] + b[1] + b[3]))

    def at(self, name):
        """The middle of a studio button on the desktop."""
        b = self.studio.get_by_role("button", name=name, exact=True).bounding_box()
        inner = wintypes.POINT(0, 0); user.ClientToScreen(wintypes.HWND(self.main), ctypes.byref(inner))
        return (int(inner.x + (b["x"] + b["width"] / 2) * self.dpr), int(inner.y + (b["y"] + b["height"] / 2) * self.dpr))

    def spot(self, locator, across=0.5):
        b = locator.bounding_box(); inner = wintypes.POINT(0, 0); user.ClientToScreen(wintypes.HWND(self.main), ctypes.byref(inner))
        return (int(inner.x + (b["x"] + b["width"] * across) * self.dpr), int(inner.y + (b["y"] + b["height"] / 2) * self.dpr))

    def slider(self, name):
        """Where the thumb of a slider is for a value."""
        it = self.studio.get_by_role("slider", name=name); low, high = float(it.get_attribute("min")), float(it.get_attribute("max")); width = it.bounding_box()["width"]
        return lambda value: self.spot(it, (8 + (width - 16) * (value - low) / (high - low)) / width)

    def language(self): return self.studio.locator(".live-controls-language").get_attribute("aria-label")

    def shot(self, name, box=None): grab(box).save(self.out / f"{name}.png")

    def close(self):
        log = Path(os.environ["APPDATA"]) / "meowcal-sub-2/logs/meowcal-sub-2.events.jsonl"
        if log.exists(): print("\n".join(l for l in log.read_text(encoding="utf-8").splitlines() if "failed" in l)[-3000:])
        self.child.kill()
        if self.player: self.player.kill()
        bad = [n for n, ok in results if not ok]
        print("SUMMARY", len(results) - len(bad), "passed;", len(bad), "failed", bad, flush=True)
        return len(bad)


def middle(r): return ((r[0] + r[2]) // 2, (r[1] + r[3]) // 2)
