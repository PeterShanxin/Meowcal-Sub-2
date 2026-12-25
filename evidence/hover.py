"""Where the pointer opens the live controls in the released code, case by case."""
import sys, time, traceback, os
from stage import *
from playwright.sync_api import sync_playwright

repo, out, steps, case = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
if steps: set_scale(steps)
W, H = ImageGrab.grab().size; print("screen", W, H, "build", sys.getwindowsversion().build, "case", case)
k = user.GetDpiForSystem() / 96
REGION = [int(W / 2 - 300 * k), int(H - 300 * k), int(600 * k), int(70 * k)]
s = Stage(repo, out, REGION, ("player.py", REGION[1] + REGION[3] // 2), topmost=case == "topmost")


def away(): user.SetCursorPos(80, 200); until(lambda: seen_rect(s.main) is None, 12); time.sleep(0.7)
def hover(point): move(point, 0.5); t = until(s.opened, 2); time.sleep(0.4); return t


def run(pw):
    s.connect(pw)
    if case == "maximized": user.ShowWindow(wintypes.HWND(s.main), 3); time.sleep(1)
    user.SetCursorPos(80, 200); s.begin(); time.sleep(1)
    info("strip before any line", (s.plate(), rect(s.strip), "main", rect(s.main), seen_rect(s.main)))
    empty = rect(s.strip); time.sleep(4)
    info("hover the region before any line", hover((REGION[0] + REGION[2] // 2, REGION[1] + REGION[3] // 2))); s.shot("region-no-line"); away()
    info("hover just below the region before any line", hover((REGION[0] + REGION[2] // 2, REGION[1] + REGION[3] + int(20 * k)))); s.shot("below-no-line"); away()
    s.say("我在旧车站等了你一整夜。"); time.sleep(0.8); p = s.plate(); info("strip", (p, rect(s.strip)))
    check("hovering the strip with a line opens the controls", hover(middle(p)) is not None); s.shot("strip-line")
    r = s.opened()
    if r: info("controls", r); info("on top at their middle", owner(middle(r))[0] == s.child.pid)
    away()
    info("hover the region with a line", hover((REGION[0] + REGION[2] // 2, REGION[1] + REGION[3] // 2))); s.shot("region-line"); away()
    s.say(""); time.sleep(0.6)
    info("hover where the strip was, now empty", hover(middle(p))); s.shot("strip-empty"); away()
    s.say("我在旧车站等了你一整夜。"); time.sleep(0.5)
    info("a pointer still on the strip for 3 s", hover(middle(p))); time.sleep(4); info("then they are", s.opened())


code = 1
try:
    with sync_playwright() as pw: run(pw)
except BaseException: traceback.print_exc(); s.shot("error"); results.append(("no error", False))
finally: code = s.close()
os._exit(1 if code else 0)
