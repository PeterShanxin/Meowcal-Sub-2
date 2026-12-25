"""A real session, with real capture and Windows OCR: does it keep its place while things are dragged?"""
import os, sys, time, traceback, json, asyncio
from stage import *
from playwright.sync_api import sync_playwright
repo, out, steps, case = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
W, H = ImageGrab.grab().size; k = user.GetDpiForSystem() / 96; c = lambda css: int(round(css * k))
print("screen", W, H, "build", sys.getwindowsversion().build, "case", case, "scale", k)
REGION = [max(10, W // 2 - 480), H - c(230), min(960, W - 20), 80]
FILE = ["We should have left before the storm came in", "Nobody told me the last ferry was cancelled", "Then we walk to the lighthouse and wait", "My brother kept the keys in a biscuit tin",
        "You painted the kitchen while I was asleep", "The radio only plays when it rains outside", "I counted eleven gulls on the fishing boat", "Please close the window before you go out",
        "He wrote her name on every envelope", "The baker opens at five even on Sundays", "Your coat is still hanging behind the door", "We never found out who sent the flowers",
        "Take the second road after the stone bridge", "There were footprints down to the water"]
stamp = lambda ms: "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
def srt(path, texts): path.write_text("\n".join(f"{i + 1}\n{stamp(i * 2600)} --> {stamp(i * 2600 + 2200)}\n{t}\n" for i, t in enumerate(texts)), encoding="utf-8"); return path
s = Stage(repo, out, REGION, None)
from meocosub2 import engine
from meocosub2.models import PreparedRuntime, SourceSubtitleCandidate
from meocosub2.subtitles import align_subtitles, load_subtitle_file
import meocosub2.overlay.live_session as ls
class Stub:
    def __init__(self, tag): self.tag = tag
    async def translate(self, text, *a, **kw): await asyncio.sleep(0.3); return self.tag + "：" + text[:12]
    async def translate_from_file(self, text, *a, **kw): return await self.translate(text)
    async def close(self): pass
async def open_stub(config, *a, **kw): t = Stub("JA" if config.target_language == "ja" else "AI"); return t, t
async def no_embedding(): raise engine.EngineInstallError("no embedding here")
ls.open_live_translator = open_stub
async def ready(*a, **kw): return None
s.cm.engine.ensure_ready = ready; s.cm.engine.ensure_embedding_ready = no_embedding
cfg = s.controller.config; cfg.ocr_engine = "auto"; cfg.source_language = "en"
log = []; emit = s.controller._emit_app_event
async def spy(kind, payload):
    if kind == "subtitle": log.append((time.time(), payload.get("text") or "", payload.get("source")))
    if kind == "state" and (not states or states[-1] != s.controller._state.subtitle_match): states.append(s.controller._state.subtitle_match)
    await emit(kind, payload)
states = []; s.controller._emit_app_event = spy


def run(pw):
    s.connect(pw); user.SetCursorPos(60, 60); work = s.out / "work"
    src = load_subtitle_file(srt(work / "file.srt", FILE)); dst = load_subtitle_file(srt(work / "file.zh.srt", [f"第{i + 1}句的译文" for i in range(len(FILE))]))
    s.controller._prepared_runtime = PreparedRuntime("subtitle_pair", target_lines=dst, source_candidates=[SourceSubtitleCandidate("source-1", "file.srt", "Local", "en", str(work / "file.srt"), align_subtitles(src, dst))])
    (work / "lines.json").write_text(json.dumps(FILE), encoding="utf-8")
    s.play(("realplayer.py", work / "lines.json", REGION[1] + REGION[3] // 2)); time.sleep(1.0); s.do(s.controller.start_session(), 60); began = time.time()
    import subprocess, threading
    threading.Thread(target=lambda: [(subprocess.run(["taskkill", "/f", "/im", "wsl.exe"], capture_output=True), time.sleep(1)) for _ in range(45)], daemon=True).start()
    at = lambda sec: time.sleep(max(0, began + sec - time.time()))
    if case == "hands":
        at(9); r = s.controller.config.capture_region; edge = (r[0] + r[2] // 4, r[1] - c(4)); move(edge, 0.4); until(s.opened, 2); time.sleep(0.4); s.shot("hands-open")
        drag(edge, (edge[0] + c(12), edge[1] - c(12)), 0.8); time.sleep(1); print("region", r, s.controller.config.capture_region); move((60, 60)); s.shot("hands-region")
        at(17); m = middle(s.plate()); move(m, 0.4); until(s.opened, 2); time.sleep(0.4); drag(m, (W // 2, REGION[1] - c(170)), 1.2); time.sleep(0.6); s.shot("hands-strip"); print("place", s.controller.config.plate_position); move((60, 60))
        at(25); r = s.controller.config.capture_region; move((r[0] + r[2] // 2, r[1] + r[3] // 2), 0.4); time.sleep(3); s.shot("hands-hover"); move((60, 60))
    if case == "panel":
        def region_point(): r = s.controller.config.capture_region; return (r[0] + r[2] // 2, r[1] + r[3] // 2)
        def press(name): move(s.at(name), 0.3); time.sleep(0.1); click(); time.sleep(0.6)
        at(8); move(region_point(), 0.4); until(s.opened, 2); time.sleep(0.4); press("样式"); s.shot("panel-style")
        b = s.slider("字号"); drag(b(28), b(40), 1.5); time.sleep(1); s.shot("panel-size"); print("size", s.controller.config.overlay_font_size); check("the size is saved", 38 <= s.controller.config.overlay_font_size <= 42)
        press(s.language()); s.shot("panel-languages"); changed = time.time() - began; press("日语"); until(lambda: s.controller.config.target_language == "ja", 5); time.sleep(1.5); s.shot("panel-ja")
        check("the language is saved", s.controller.config.target_language == "ja"); move((60, 60)); click()
        at(24); move(region_point(), 0.4); until(s.opened, 2); time.sleep(0.4); press(s.language()); back = time.time() - began; press("中文（简体）"); time.sleep(1.5); s.shot("panel-zh"); move((60, 60)); click()
        at(2.6 * len(FILE) + 1.5); got = [(round(t - began, 1), x) for t, x, _ in log if x]
        ja = [x for t, x in got if x.startswith("JA")]; info("JA lines", ja); order = [next((i for i, l in enumerate(FILE) if x == "JA：" + l[:12]), None) for x in dict.fromkeys(ja)]
        check("the lines go on in the new language, in order", len(order) >= 3 and None not in order and order == list(range(order[0], order[0] + len(order))), order)
        again = [x for t, x in got if t > back + 1.5]; check("and come from the file again after changing back", again and all(x.startswith("第") for x in again), again)
        check("every line of the file was shown once in either language", len({x for _, x in got if x.startswith("第")}) + len(order) >= len(FILE) - 2, len(order))
    if case.startswith("hover"):
        seen = []; on = [True]
        def look():
            last = None
            while on[0]:
                r = s.controller.config.capture_region; h9 = max(r[3], r[2] * 9 // 16); top = max(0, r[1] + r[3] - h9); hh = r[1] + r[3] - top; now = []
                for px, py in [(r[0] + r[2] * i // 4, r[1] + r[3] // 2) for i in (1, 2, 3)] + [(r[0] + r[2] * i // 4, top + hh // 4) for i in (1, 2, 3)]:
                    t = ctypes.create_unicode_buffer(80); user.GetClassNameW(wintypes.HWND(owner((px, py))[1]), t, 80); now.append(t.value)
                if now != last: seen.append((round(time.time() - began, 2), now)); last = now
                time.sleep(0.02)
        threading.Thread(target=look, daemon=True).start(); opens = 0
        at(6)
        while time.time() < began + 33:
            r = s.controller.config.capture_region; move((r[0] + r[2] // 2, r[1] + r[3] // 2), 0.3); opens += until(s.opened, 1.5) is not None; time.sleep(0.5); move((60, 60), 0.3); until(lambda: not s.opened(), 3); time.sleep(0.2)
        on[0] = False; print("OPENS", opens); print("ON TOP", seen)
    at(2.6 * len(FILE) + 1.5); s.do(s.controller.stop_session(), 30)
    shown = [(round(t - began, 1), x, src) for t, x, src in log if x]
    lines = list(dict.fromkeys(x for _, x, src in shown if src != "translated" and not x.startswith("AI")))
    print("STATES", states); print("SHOWN", shown)
    if case != "panel": check("most of the file was shown", len(lines) >= len(FILE) - 4, lines)
    check("the file matched and stayed matched", "matched" in states and "unmatched" not in states[states.index("matched"):], states)
    late = [x for t, x, _ in shown if t > 8 and x.startswith("AI")]; info("AI lines after the first 8 s", late)


code = 1
try:
    with sync_playwright() as pw: run(pw)
except BaseException: traceback.print_exc(); s.shot("error"); results.append(("no error", False))
finally: code = s.close()
os._exit(1 if code else 0)
