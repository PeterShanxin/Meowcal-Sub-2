import asyncio, ctypes, os, subprocess, sys, tempfile, time, statistics
from ctypes import wintypes
sys.path.insert(0, "src")
import serve, probe_lib as L
from meocosub2 import windows_media as W
def aumid(h):
    class K(ctypes.Structure): _fields_ = [("g", ctypes.c_ubyte * 16), ("p", ctypes.c_ulong)]
    from meocosub2.windows_audio import _guid, _call
    sh = ctypes.WinDLL("shell32"); ctypes.WinDLL("ole32").CoInitializeEx(None, 0)
    sh.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p]
    ps = ctypes.c_void_p()
    if sh.SHGetPropertyStoreForWindow(h, ctypes.byref(_guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")), ctypes.byref(ps)) < 0: return "ERR"
    k = K(_guid("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), 5); v = (ctypes.c_ubyte * 24)()
    _call(ps, 5, (ctypes.c_void_p, ctypes.c_void_p), ctypes.byref(k), ctypes.byref(v))
    p = ctypes.c_void_p.from_buffer(v, 8).value
    return ctypes.wstring_at(p) if v[0] == 31 and p else f"vt{v[0]}"
def state(step, page):
    time.sleep(1.2)
    print(f"[{step}] {serve.truth.get(page)}\n  mine={W.read_media_sessions()}\n  win={[(L.title(h), aumid(h)) for h in L.windows()]}", flush=True)
name, exe = sys.argv[1], L.find(sys.argv[1])
serve.start(); base, again = L.launcher(name, exe)
subprocess.Popen(base + [L.url("a", "Harbour Lights - Episode 3")]); serve.wait_truth("a", lambda t: t["ready"] >= 3, 40)
serve.do("a", "await v.play()"); state("playing", "a"); print("  pywinrt=", asyncio.run(L.sessions()))
ts = []
for _ in range(40):
    t = time.perf_counter(); r = W.read_media_sessions(); ts.append((time.perf_counter() - t) * 1000); assert r, r
print("read ms median %.1f max %.1f" % (statistics.median(ts), max(ts)), flush=True)
serve.do("a", "v.pause()"); t0 = time.time(); 
while W.read_media_sessions()[0].status == 4 and time.time() < t0 + 5: pass
print("pause seen after ~%.0f ms (includes command delivery)" % ((time.time() - t0) * 1000))
subprocess.Popen(again + ["--new-window" if name != "firefox" else "-new-window", L.url("c", "Rainfall Film", src="/stall.webm")]); serve.wait_truth("c", lambda t: t["ready"] >= 3, 20)
serve.do("a", "window.close()"); serve.do("c", "await v.play();navigator.mediaSession.setPositionState({duration:120,playbackRate:1,position:v.currentTime})"); state("site-set position, playing", "c")
serve.wait_truth("c", lambda t: t["ready"] < 3 and t["t"] > 0, 40); state("site-set position, buffering", "c"); serve.release.set()
if name == "edge":
    L.kill(exe)
    for lang in ("zh-CN", "zh-TW", "ja", "ko", "de", "fr"):
        serve.truth.clear(); serve.commands.clear()
        os.environ["LANGUAGE"] = lang
        b, _ = L.launcher(name, exe); b.append("--lang=" + lang)
        subprocess.Popen(b + [L.url("a", "TITLE"), "about:blank", L.url("b", "OTHER")]); time.sleep(5)
        print(lang, [ascii(L.title(h)) for h in L.windows()], flush=True); L.kill(exe); time.sleep(1)
L.kill(exe)
