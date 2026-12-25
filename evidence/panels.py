"""Drag the region and the strip in the real shell, and check what reaches the player and the capture."""
import asyncio, os, sys, time, traceback
from stage import *
from PIL import ImageChops, ImageStat
from playwright.sync_api import sync_playwright

repo, out, steps, case = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
W, H = ImageGrab.grab().size; k = user.GetDpiForSystem() / 96
print("screen", W, H, "build", sys.getwindowsversion().build, "case", case, "scale", k)
c = lambda css: int(round(css * k))
REGION = [W // 2 - c(300), H - c(300), c(600), c(70)]
clicks = Path(out).resolve().parent / f"clicks-{steps}-{case}.txt"; clicks.parent.mkdir(parents=True, exist_ok=True); clicks.write_text(""); os.environ["STILL"] = "1"; os.environ["CLICKS"] = str(clicks)
s = Stage(repo, out, REGION, ("player.py", REGION[1] + REGION[3] // 2), topmost=case == "topmost")
AWAY = (80, 100)
region = lambda: list(s.controller.config.capture_region)
pressed = lambda: len(clicks.read_text().split("\n")) - 1
hands = lambda: [seen_rect(h) for h, _, cls in windows(s.child.pid) if cls == "MeowcalLiveEdit" and seen_rect(h)]
overlap = lambda a, b: a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
box = lambda r: (r[0], r[1], r[0] + r[2], r[1] + r[3])


class Watch(threading.Thread):
    """Grab the region as the backend does, all the time, and compare it with the player alone."""
    def __init__(self, base): super().__init__(daemon=True); self.base, self.on, self.worst, self.count, self.seen = base, True, (0, None), 0, []; self.pause = False; self.start()
    def run(self):
        import mss
        with mss.mss() as grabber:
            while self.on:
                r = region(); image = grabber.grab({"left": r[0], "top": r[1], "width": r[2], "height": r[3]})
                image = Image.frombytes("RGB", image.size, image.bgra, "raw", "BGRX"); self.count += 1
                if r != region() or self.pause: continue
                off = ImageStat.Stat(ImageChops.difference(image, self.base.crop(box(r)))).mean; off = sum(off) / 3
                if off > 0.05:
                    print("SEEN", round(time.time(), 2), round(off, 2), over(r), flush=True)
                    self.seen.append(("black" if not image.getbbox() else round(off, 2), r, results[-1][0]))
                    if image.getbbox(): image.save(s.out / f"seen-{len(self.seen)}.png")
                if off > self.worst[0]:
                    self.worst = (off, r)


def owner_drawn(p):
    """Whether the strip's own dark plate is on screen at its left end."""
    pixel = ImageGrab.grab(bbox=(p[0] + c(14), middle(p)[1], p[0] + c(14) + 1, middle(p)[1] + 1)).convert("RGB").getpixel((0, 0)); return max(pixel) < 45


def leave(): move(AWAY, 0.2); return until(lambda: seen_rect(s.main) is None and not hands(), 14)
def hover(point): move(point, 0.4); t = until(s.opened, 2); time.sleep(0.4); return t


def run(pw):

    s.connect(pw); user.SetCursorPos(*AWAY); studio_before = rect(s.main); strip_text = "我在旧车站等了你一整夜。"
    asked = []
    async def change(code):
        asked.append(code); await asyncio.sleep(1.2); s.controller.config.target_language = code
        s.controller._state.target_language = code; await s.controller._emit_app_state(); return {"language": code, "targetFileId": None, "usesFile": False}
    s.controller.change_target_language = change; s.controller.config.source_language = "en"
    user.ShowWindow(wintypes.HWND(s.main), 0); time.sleep(0.8); base = ImageGrab.grab(); user.ShowWindow(wintypes.HWND(s.main), 5)
    if case != "topmost": click(); time.sleep(0.4)
    s.begin("matched"); time.sleep(0.2); watch = Watch(base); s.say(strip_text); until(s.opened, 3); time.sleep(0.6)
    until(lambda: seen_rect(s.main) is None, 9); click(); time.sleep(0.3); fg = user.GetForegroundWindow(); r = region(); inside = (r[0] + r[2] // 3, r[1] + r[3] // 2)
    tall = lambda: (lambda b: b[3] - b[1] if b else 0)(seen_rect(s.main))
    def press(name): move(s.at(name), 0.3); time.sleep(0.1); click()
    def clear(what): b, p = s.opened(), s.plate(); check(what + " is off the region and the strip", b and not overlap(b, box(region())) and not overlap(b, p) and b[1] >= 0 and b[3] <= H, (b, p, region()))
    # the style
    hover(inside); bar = s.opened(); s.shot("bar"); clear("the bar"); press("样式"); t = until(lambda: tall() >= c(44 + 128) - 2, 2); time.sleep(0.3); b = s.opened()
    check("the style opens on the controls", t is not None, (t, b, bar)); check("and the bar stays put", b and (abs(b[1] - bar[1]) <= 1 or abs(b[3] - bar[3]) <= 1) and b[0] == bar[0], (bar, b)); s.shot("style"); clear("the panel")
    check("the studio did not come up", rect(s.main)[3] - rect(s.main)[1] <= c(290), rect(s.main))
    move(AWAY, 0.3); time.sleep(3); check("it stays while the viewer looks at the strip", s.opened() is not None)
    size = lambda: s.page("/overlay").evaluate("parseFloat(getComputedStyle(document.getElementById('line')).fontSize)")
    at_ = s.slider("字号"); move(at_(28), 0.3); down(); move(at_(44), 0.9); time.sleep(0.4); live = size(); s.shot("size-held"); up(); time.sleep(1)
    check("the strip follows the slider", 42 <= live <= 46, live); check("and the size is saved", s.controller.config.overlay_font_size == round(size()), (s.controller.config.overlay_font_size, size())); clear("the panel over a taller strip"); s.shot("size")
    s.say(""); time.sleep(0.5); line = s.page("/overlay").locator("#line"); check("an empty strip shows a sample", line.inner_text() == "字幕会是这样", line.inner_text()); s.shot("sample")
    press("黄色"); time.sleep(0.6); press("浅色"); time.sleep(0.9); s.shot("light"); check("the colours are saved", s.controller.config.overlay_text_color == "#5E4300" and s.controller.config.overlay_bg_color.startswith("rgba(255"), (s.controller.config.overlay_text_color, s.controller.config.overlay_bg_color))
    s.say(strip_text); time.sleep(0.4); press("深色"); time.sleep(0.5); press("白色"); time.sleep(0.6); at_ = s.slider("字号"); drag(at_(s.controller.config.overlay_font_size), at_(28), 0.6); time.sleep(0.8)
    n = pressed(); move(AWAY, 0.3); click(); t = until(lambda: not s.opened(), 4); check("a click on the player closes it and reaches the player", t is not None and pressed() == n + 1, (t, pressed() - n)); check("and gives it the keyboard", user.GetForegroundWindow() == fg); time.sleep(0.6)
    s.say(""); time.sleep(0.4); check("the sample is gone", line.inner_text() == ""); s.say(strip_text); time.sleep(0.3)
    hover(inside); check("the next time they open without a panel", tall() <= c(50), tall())
    # Escape and the button
    press("样式"); time.sleep(0.6); key(0x1B); time.sleep(0.6); check("Escape closes the panel only", s.opened() and tall() <= c(50), tall()); press("样式"); time.sleep(0.6); press("样式"); time.sleep(0.6); check("so does its button", s.opened() and tall() <= c(50), tall())
    # the language
    press(s.language()); time.sleep(0.6); s.shot("languages"); clear("the list"); info("list height", tall() / k)
    for code in (0x4A, 0x41): key(code); time.sleep(0.1)
    time.sleep(0.4); s.shot("typed"); options = s.studio.locator(".live-languages-choices button"); info("typed ja", (s.studio.get_by_role("searchbox").input_value(), options.count()))
    press("日语"); time.sleep(0.5); s.shot("changing"); t = until(lambda: "日语" in (s.studio.locator(".live-panel-note").inner_text() or "") and "正在" not in s.studio.locator(".live-panel-note").inner_text(), 5); time.sleep(0.3); s.shot("changed")
    check("the language changes on the controls", asked == ["ja"] and t is not None and "日语" in s.language(), (asked, s.language(), s.studio.locator(".live-panel-note").inner_text()))
    # dragging with a panel open
    p = s.plate(); drag(middle(p), (W // 2, int(H * 0.15)), 0.9); time.sleep(0.8); s.shot("dragged"); check("dragging the strip closes the panel", tall() <= c(50) and s.controller.config.plate_position is not None, (tall(), s.plate()))
    leave(); click(); time.sleep(0.3); hover(middle(s.plate())); press("样式"); time.sleep(0.6); s.shot("by-moved-strip"); clear("the panel by a strip at the top"); press("恢复位置"); time.sleep(1.2); check("the strip goes back from the panel", s.controller.config.plate_position is None and tall() <= c(50), s.plate()); s.shot("reset")
    # the region at the bottom
    leave(); click(); r = region(); hover((r[0] + 20, r[1] - c(4))); edge = (r[0] + r[2] // 4, r[1] - c(4)); drag(edge, (edge[0], H), 0.8); time.sleep(1.2); leave(); click(); r = region(); hover((r[0] + r[2] // 3, r[1] + r[3] // 2))
    for name in ("样式", s.language()): press(name); time.sleep(0.7); clear("at the bottom, the panel"); s.shot("bottom-" + ("style" if name == "样式" else "languages"))
    watch.on = False; watch.join(); check("nothing of ours was ever in the region", watch.worst[0] < 0.05, (watch.count, watch.seen[:40]))
    # stop
    move(AWAY, 0.2); click(); leave(); hover((r[0] + r[2] // 3, r[1] + r[3] // 2)); press("停止同步"); worst = 0; began = time.time(); mine = set()
    while time.time() - began < 3:
        for spot in ((W // 2, H // 2), (W // 2, H // 4), (W // 4, H // 2), (3 * W // 4, 3 * H // 4)):
            if owner(spot)[1] == s.main and time.time() - began > 0.1: mine.add((round(time.time() - began, 2), spot))
        time.sleep(0.02)
    s.shot("stopped"); check("the studio does not come over the video", not mine, sorted(mine)[:6]); check("it waits in the taskbar", bool(user.IsIconic(wintypes.HWND(s.main))) and bool(user.IsWindowVisible(wintypes.HWND(s.main)))); check("the strip is gone", not user.IsWindowVisible(wintypes.HWND(s.strip)))
    user.ShowWindow(wintypes.HWND(s.main), 9); user.SetForegroundWindow(wintypes.HWND(s.main)); time.sleep(1.2); s.shot("studio-again"); check("it opens whole and where it was", seen_rect(s.main) == rect(s.main) and rect(s.main) == studio_before, (rect(s.main), seen_rect(s.main), studio_before))


code = 1
try:
    with sync_playwright() as pw: run(pw)
except BaseException: traceback.print_exc(); s.shot("error"); results.append(("no error", False))
finally: code = s.close()
os._exit(1 if code else 0)
