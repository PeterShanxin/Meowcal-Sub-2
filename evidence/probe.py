import asyncio, ctypes, os, subprocess, sys, tempfile, time, urllib.parse
from ctypes import wintypes
import serve
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
u = ctypes.WinDLL("user32")
SW = {}
def windows():
    out = []
    cb = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def f(h, _):
        b = ctypes.create_unicode_buffer(512); u.GetWindowTextW(h, b, 512)
        c = ctypes.create_unicode_buffer(64); u.GetClassNameW(h, c, 64)
        if u.IsWindowVisible(h) and c.value in ("Chrome_WidgetWin_1", "MozillaWindowClass") and b.value: out.append(b.value)
        return True
    u.EnumWindows(cb(f), 0); return out
async def sessions():
    m = await M.request_async(); out = []
    for s in m.get_sessions():
        p = s.get_playback_info(); t = s.get_timeline_properties()
        try: mp = await s.try_get_media_properties_async(); title, artist = mp.title, mp.artist
        except OSError as e: title = artist = repr(e)
        out.append((s.source_app_user_model_id, p.playback_status.name, p.playback_rate, title, artist, round(t.position.total_seconds(), 1)))
    return out
def show(step, page):
    time.sleep(1.5)
    print(f"[{step}] truth={serve.truth.get(page)}\n    smtc={asyncio.run(sessions())}\n    windows={windows()}", flush=True)
def url(id, title, **k): return "http://localhost:8099/page?" + urllib.parse.urlencode(dict(id=id, title=title, **k))
def main(name, exe):
    print("=====", name, flush=True)
    prof = tempfile.mkdtemp()
    if name == "firefox":
        open(prof + "/user.js", "w").write('user_pref("media.autoplay.default",0);user_pref("media.autoplay.blocking_policy",0);user_pref("browser.shell.checkDefaultBrowser",false);user_pref("datareporting.policy.dataSubmissionEnabled",false);user_pref("browser.aboutwelcome.enabled",false);user_pref("termsofuse.bypassNotification",true);')
        base, priv, new = [exe, "-no-remote", "-profile", prof], ["-private-window"], ["-new-window"]
        again = [exe, "-profile", prof]
    else:
        base = [exe, f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required", "--window-size=1300,900"]
        again, priv, new = base, ["--inprivate" if name == "edge" else "--incognito"], ["--new-window"]
    ps = [subprocess.Popen(base + [url("a", "Harbour Lights Episode 3")])]
    a = "a" + name
    serve.wait_truth("a", lambda t: t["ready"] >= 3, 40)
    show("loaded, never played", "a")
    serve.do("a", "await v.play()"); serve.wait_truth("a", lambda t: t["t"] > 1); show("playing moving", "a")
    serve.do("a", "v.pause()"); show("paused moving", "a")
    serve.do("a", "v.currentTime=40;await v.play()"); show("playing still picture", "a"); time.sleep(4); show("still picture 5s later", "a")
    serve.do("a", "v.pause()"); show("paused still picture", "a")
    serve.do("a", "v.currentTime=80;await v.play()"); show("playing black", "a")
    serve.do("a", "v.playbackRate=1.5"); show("black at 1.5x", "a")
    serve.do("a", "v.playbackRate=1;v.muted=true"); show("muted while playing", "a"); time.sleep(5); show("muted 5s later", "a")
    serve.do("a", "v.pause()"); show("paused while muted", "a")
    serve.do("a", "v.muted=false;await v.play()"); show("unmuted playing", "a")
    serve.do("a", "v.volume=0"); show("volume zero", "a"); serve.do("a", "v.volume=1")
    serve.do("a", "navigator.mediaSession.metadata=new MediaMetadata({title:'Episode 3',artist:'Harbour Lights'})"); show("site sets its own metadata", "a")
    serve.do("a", "navigator.mediaSession.metadata=null;v.currentTime=1")
    ps.append(subprocess.Popen(again + [url("b", "Some Music Mix")])); serve.wait_truth("b", lambda t: t["ready"] >= 2, 20)
    show("second tab in front, silent", "a")
    serve.do("b", "await v.play()"); show("second tab plays, first plays too", "a")
    serve.do("a", "v.pause()"); show("first paused, second plays", "a")
    serve.do("b", "v.pause()"); show("both paused", "a")
    serve.do("a", "await v.play()"); show("first plays, second paused", "a")
    serve.do("b", "window.close()"); 
    ps.append(subprocess.Popen(again + new + [url("c", "Rainfall Film", src="/stall.webm")])); serve.wait_truth("c", lambda t: t["ready"] >= 3, 20)
    serve.do("a", "v.pause()"); serve.do("c", "await v.play()"); show("new window playing, will run dry", "c")
    serve.wait_truth("c", lambda t: t["ready"] < 3 and t["t"] > 0, 40); show("buffering", "c"); time.sleep(3); show("buffering 4s later", "c")
    serve.release.set(); serve.wait_truth("c", lambda t: t["ready"] >= 3, 20); show("buffer filled", "c"); serve.release.clear()
    serve.do("c", "v.pause()")
    ps.append(subprocess.Popen(again + new + [url("d", "Outer Site Title", frame=1)])); serve.wait_truth("d-in", lambda t: t["ready"] >= 3, 20)
    serve.do("d-in", "await v.play()"); show("player in an iframe from another host", "d-in"); serve.do("d-in", "v.pause()"); show("iframe paused", "d-in")
    ps.append(subprocess.Popen(again + priv + [url("e", "Private Film")])); serve.wait_truth("e", lambda t: t["ready"] >= 3, 20)
    serve.do("e", "await v.play()"); show("private window", "e")
    for p in ps: subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    subprocess.run(["taskkill", "/F", "/IM", os.path.basename(exe)], capture_output=True)
    serve.truth.clear(); serve.commands.clear(); time.sleep(2)
serve.start()
P = [os.environ["ProgramFiles"], os.environ["ProgramFiles(x86)"]]
for name, tail in (("chrome", r"Google\Chrome\Application\chrome.exe"), ("edge", r"Microsoft\Edge\Application\msedge.exe"), ("firefox", r"Mozilla Firefox\firefox.exe")):
    exe = next((os.path.join(r, tail) for r in P if os.path.exists(os.path.join(r, tail))), None)
    if not exe or (len(sys.argv) > 1 and name != sys.argv[1]): print(name, "absent or skipped"); continue
    try: main(name, exe)
    except Exception as e: print("FAILED", name, repr(e))
