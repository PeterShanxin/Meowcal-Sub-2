import ctypes, os, subprocess, tempfile, urllib.parse
from ctypes import wintypes
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
u = ctypes.WinDLL("user32")
def title(h):
    b = ctypes.create_unicode_buffer(512); u.GetWindowTextW(wintypes.HWND(h), b, 512); return b.value
def windows():
    out = []
    def f(h, _):
        c = ctypes.create_unicode_buffer(64); u.GetClassNameW(wintypes.HWND(h), c, 64)
        if u.IsWindowVisible(wintypes.HWND(h)) and c.value in ("Chrome_WidgetWin_1", "MozillaWindowClass") and title(h): out.append(h)
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(f), 0); return out
async def sessions():
    out = []
    for s in (await M.request_async()).get_sessions():
        p = s.get_playback_info(); mp = await s.try_get_media_properties_async()
        out.append((s.source_app_user_model_id, mp.title, int(p.playback_status), p.playback_rate))
    return out
def url(id, title, **k): return "http://localhost:8099/page?" + urllib.parse.urlencode(dict(id=id, title=title, **k))
def find(name):
    tail = dict(chrome=r"Google\Chrome\Application\chrome.exe", edge=r"Microsoft\Edge\Application\msedge.exe", firefox=r"Mozilla Firefox\firefox.exe")[name]
    return next(p for r in ("ProgramFiles", "ProgramFiles(x86)") if os.path.exists(p := os.path.join(os.environ[r], tail)))
def launcher(name, exe):
    prof = tempfile.mkdtemp()
    if name == "firefox":
        open(prof + "/user.js", "w").write('user_pref("media.autoplay.default",0);user_pref("media.autoplay.blocking_policy",0);user_pref("browser.shell.checkDefaultBrowser",false);user_pref("datareporting.policy.dataSubmissionEnabled",false);user_pref("browser.aboutwelcome.enabled",false);user_pref("termsofuse.bypassNotification",true);user_pref("dom.allow_scripts_to_close_windows",true);')
        return [exe, "-no-remote", "-profile", prof], [exe, "-profile", prof]
    b = [exe, f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required", "--window-size=1300,900", "--window-position=0,0"]
    return b, b
def kill(exe): subprocess.run(["taskkill", "/F", "/IM", os.path.basename(exe)], capture_output=True)
