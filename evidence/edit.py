"""Drag the region and the strip in the real shell, and check what reaches the player and the capture."""
import os, sys, time, traceback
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
    s.connect(pw); user.SetCursorPos(*AWAY)
    user.ShowWindow(wintypes.HWND(s.main), 0); time.sleep(0.8); base = ImageGrab.grab(); user.ShowWindow(wintypes.HWND(s.main), 5)
    if case != "topmost": click(); time.sleep(0.4)
    s.begin("matched"); time.sleep(0.2); watch = Watch(base); s.say("我在旧车站等了你一整夜。")
    check("a session opens with the controls", until(s.opened, 3) is not None); time.sleep(0.5)
    check("and with both outlines", len(hands()) == 2, hands()); s.shot("start")
    t = until(lambda: seen_rect(s.main) is None and not hands(), 8); check("they go by themselves", t is not None and t < 5, t); s.shot("rest")
    time.sleep(1); check("no status repeats after them", seen_rect(s.main) is None)
    # the region
    click(); time.sleep(0.3); fg = user.GetForegroundWindow(); info("foreground is the player", owner(AWAY)[1] == fg)
    r = region(); inside = (r[0] + r[2] // 3, r[1] + r[3] // 2)
    check("the pointer opens them from the region", hover(inside) is not None); s.shot("region-open")
    p = s.plate(); check("the strip is in front of the player", owner_drawn(p)); bar = s.opened(); check("off the region and the strip", bar and not overlap(bar, box(r)) and not overlap(bar, p), (bar, p, r))
    n = pressed(); click(); time.sleep(0.2); check("a click inside the region reaches the player", pressed() == n + 1, pressed() - n)
    n = pressed(); edge = (r[0] + r[2] // 4, r[1] - c(4)); move(edge, 0.2); click(); time.sleep(0.2); check("a click on its frame does not", pressed() == n and region() == r)
    drag(edge, (edge[0] + c(40), edge[1] - c(60)), 0.7); done = until(lambda: region() != r, 3); time.sleep(0.6); r2 = region()
    check("dragging the frame moves the region", done is not None and abs(r2[0] - r[0] - c(40)) <= 2 and abs(r2[1] - r[1] + c(60)) <= 2 and r2[2:] == r[2:], (r, r2)); s.shot("region-moved")
    p2 = s.plate(); check("the strip goes with it", abs((p2[1] - p[1]) + c(60)) <= 3 and abs(p2[0] - p[0] - c(40)) <= 3, (p, p2))
    check("the player keeps the keyboard", user.GetForegroundWindow() == fg)
    corner = (r2[0] + r2[2] + c(4), r2[1] + r2[3] + c(4)); drag(corner, (corner[0] + c(50), corner[1] + c(20)), 0.6); time.sleep(0.8); r3 = region()
    check("a corner resizes it", r3[:2] == r2[:2] and abs(r3[2] - r2[2] - c(50)) <= 2 and abs(r3[3] - r2[3] - c(20)) <= 2, (r2, r3)); s.shot("region-resized")
    check("the controls are back after it", s.opened() is not None or hover((r3[0] + 20, r3[1] - c(4))) is not None)
    # the strip
    p = s.plate(); m = middle(p); check("the strip opens them", (leave(), hover(m))[1] is not None); s.shot("strip-open")
    target = (W // 2 - c(200), int(H * 0.2)); drag(m, target, 1.0); time.sleep(0.5); q = s.plate(); s.shot("strip-moved")
    check("the strip goes where it is dragged", abs(middle(q)[0] - target[0]) <= 3 and abs(middle(q)[1] - target[1]) <= 3, (q, target))
    check("the place is saved", s.controller.config.plate_position is not None, s.controller.config.plate_position)
    check("the region stays", region() == r3); now = user.GetForegroundWindow(); t = ctypes.create_unicode_buffer(200); user.GetClassNameW(wintypes.HWND(now), t, 200); check("the player still has the keyboard", now == fg, t.value)
    s.say("末班车早就开走了，\n可我还是没有走。"); time.sleep(0.6); q2 = s.plate(); check("two rows keep the edge away from the region", abs(q2[3] - q[3]) <= 2 and abs(middle(q2)[0] - middle(q)[0]) <= 2, (q, q2)); s.shot("strip-two-rows")
    s.say("我在旧车站等了你一整夜。"); time.sleep(0.4)
    leave(); check("the region still opens them, next to itself", hover((r3[0] + r3[2] // 3, r3[1] + r3[3] // 2)) is not None); bar = s.opened()
    check("not next to the strip", bar and r3[1] - bar[3] < c(40) and not overlap(bar, box(r3)), (bar, r3)); s.shot("apart")
    q = s.plate(); drag(middle(q), (r3[0] + r3[2] // 2, r3[1] + r3[3] // 3), 0.9); time.sleep(0.5); q3 = s.plate(); s.shot("strip-on-region")
    check("let go of over the region it stops beside it", not overlap(q3, box(r3)), (q3, r3))
    s.say(""); time.sleep(0.4); hover(middle(q3)); check("an empty strip has no outline", len(hands()) == 1, hands()); s.say("我在旧车站等了你一整夜。"); time.sleep(0.4)
    # a line that ends while the strip is held
    m = middle(s.plate()); hover(m); move(m, 0.1); down(); move((m[0], m[1] - c(120)), 0.3); s.say(""); time.sleep(0.3)
    text = s.page("/overlay").locator("#line").inner_text(); up(); time.sleep(0.5); check("a held strip keeps its line", text != "", ""); s.say("我在旧车站等了你一整夜。"); time.sleep(0.5)
    # a session that ends while the strip is held
    m = middle(s.plate()); hover(m); move(m, 0.1); down(); move((m[0] + c(60), m[1]), 0.3); time.sleep(0.2); watch.pause = True; s.do(s.controller.stop_session()); time.sleep(1.5); up(); time.sleep(0.3)
    move(AWAY, 0.2); s.begin("matched"); time.sleep(0.8); s.say("我在旧车站等了你一整夜。"); time.sleep(0.5); s.say(""); time.sleep(0.5)
    check("a session ended mid-drag leaves no line stuck", s.page("/overlay").locator("#plate").get_attribute("class") == "plate is-empty"); s.say("我在旧车站等了你一整夜。"); until(lambda: seen_rect(s.main) is None, 9); click(); watch.pause = False; time.sleep(0.4)
    # it is remembered
    kept = s.plate(); watch.pause = True; time.sleep(0.2); s.do(s.controller.stop_session()); time.sleep(1.5); check("nothing is left after stopping", not hands() and not user.IsWindowVisible(wintypes.HWND(s.strip)))
    s.begin("matched"); time.sleep(0.8); s.say("我在旧车站等了你一整夜。"); time.sleep(0.8); watch.pause = False; again = s.plate(); check("the next session starts with it there", all(abs(a - b) <= 3 for a, b in zip(kept, again)), (kept, again)); s.shot("remembered")
    # back to automatic
    hover(middle(again)); move(s.at("样式"), 0.3); time.sleep(0.2); click(); time.sleep(0.6); move(s.at("恢复位置"), 0.3); time.sleep(0.2); s.shot("reset-button"); click(); time.sleep(0.8); auto = s.plate(); r = region()
    check("the button puts it back", s.controller.config.plate_position is None and abs(auto[1] - r[1] - r[3] - c(12)) <= 3, (auto, r))
    leave(); hover(middle(auto)); drag(middle(auto), (W // 2, c(300)), 0.6); time.sleep(0.5); m = middle(s.plate()); move(m, 0.2); time.sleep(0.6); click(); time.sleep(0.08); click(); time.sleep(0.8)
    check("a double click does too", s.controller.config.plate_position is None and abs(s.plate()[1] - auto[1]) <= 3, s.plate())
    # to the bottom edge, where the strip has no room below
    leave(); hover((r[0] + 20, r[1] - c(4))); edge = (r[0] + r[2] // 4, r[1] - c(4)); drag(edge, (edge[0], H), 0.8); time.sleep(0.9); r = region(); p = s.plate(); s.shot("region-at-bottom")
    check("the region stops at the edge of the screen, with the strip above", r[1] + r[3] == H and p[3] <= r[1], (r, p))
    watch.on = False; watch.join(); check("nothing of ours was ever in the region", watch.worst[0] < 0.05, (watch.count, watch.seen[:40]))
    # the capture selector: nothing of ours on its still
    leave(); hover((r[0] + r[2] // 3, r[1] + r[3] // 2)); move(s.at("选区"), 0.3); time.sleep(0.2); click(); sel = s.names["Select Capture Area"]
    check("the selector opens", until(lambda: user.IsWindowVisible(wintypes.HWND(sel)), 8) is not None); time.sleep(1.2); s.shot("selector"); check("without the outlines", not hands(), hands())
    key(0x1B); time.sleep(1); check("and closes on Escape", not user.IsWindowVisible(wintypes.HWND(sel)))
    # settings
    leave(); hover((r[0] + r[2] // 3, r[1] + r[3] // 2)); move(s.at("样式"), 0.3); time.sleep(0.2); click(); time.sleep(0.6); move(s.at("更多设置"), 0.3); time.sleep(0.2); click(); time.sleep(1.5); s.shot("settings")
    check("settings are in front", owner((middle(rect(s.main))[0], rect(s.main)[1] + 200))[1] == s.main)
    check("settings open from the controls", s.studio.get_by_role("dialog").count() > 0 and rect(s.main)[3] - rect(s.main)[1] > c(300), rect(s.main)); check("with nothing left over the player", not hands())
    key(0x1B); time.sleep(1.5); check("closing them returns to the session", user.IsWindowVisible(wintypes.HWND(s.strip)) and rect(s.main)[3] - rect(s.main)[1] < c(320) and (seen_rect(s.main) or (0, 0, 0, 0))[3] - (seen_rect(s.main) or (0, 0, 0, 0))[1] < c(60), (rect(s.main), seen_rect(s.main)))


code = 1
try:
    with sync_playwright() as pw: run(pw)
except BaseException: traceback.print_exc(); s.shot("error"); results.append(("no error", False))
finally: code = s.close()
os._exit(1 if code else 0)
