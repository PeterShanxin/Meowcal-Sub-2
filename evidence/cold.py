"""The first launch on a fresh machine, nothing cleared away: does the studio come up, and when?"""
import ctypes, json, subprocess, sys, time, urllib.request
from ctypes import wintypes
from pathlib import Path
from PIL import ImageGrab
exe, out, label = sys.argv[1], Path(sys.argv[2]), sys.argv[3]; out.mkdir(parents=True, exist_ok=True)
user = ctypes.WinDLL("user32"); ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
def windows(pid):
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        p = wintypes.DWORD(); user.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid:
            t = ctypes.create_unicode_buffer(80); user.GetWindowTextW(h, t, 80); r = wintypes.RECT(); user.GetWindowRect(h, ctypes.byref(r))
            if t.value.startswith("Meowcal"): found.append((t.value, bool(user.IsWindowVisible(h)), (r.left, r.top, r.right, r.bottom)))
        return True
    user.EnumWindows(each, 0); return found
def front():
    h = user.GetForegroundWindow(); t = ctypes.create_unicode_buffer(120); user.GetWindowTextW(h, t, 120); return t.value
print(label, "in front before:", front(), flush=True); ImageGrab.grab().save(out / f"{label}-before.png")
began = time.time(); child = subprocess.Popen([exe]); last = None
while time.time() - began < 45:
    try: urls = sorted(t["url"].split("?")[0][:60] + ("?launch" if "desktopLaunch" in t["url"] else "") for t in json.load(urllib.request.urlopen("http://127.0.0.1:9333/json/list", timeout=2)) if t["type"] == "page")
    except OSError: urls = None
    now = (urls, windows(child.pid), front())
    if now != last: print(label, round(time.time() - began, 1), json.dumps(now, ensure_ascii=False), flush=True); last = now
    time.sleep(0.25)
ImageGrab.grab().save(out / f"{label}-after.png")
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    t = time.time(); b = pw.chromium.connect_over_cdp("http://127.0.0.1:9333"); time.sleep(3)
    print(label, "PLAYWRIGHT after", round(time.time() - t, 1), [[p.url.split("?")[0] for p in c.pages] for c in b.contexts], flush=True)
subprocess.run(["taskkill", "/f", "/t", "/pid", str(child.pid)], capture_output=True); time.sleep(4)
