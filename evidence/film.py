"""The same moves on whatever build is given, one take per feature."""
import os, sys, time, traceback
from stage import *
from playwright.sync_api import sync_playwright
repo, out, steps, case = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
W, H = ImageGrab.grab().size; k = user.GetDpiForSystem() / 96; c = lambda css: int(round(css * k))
print("screen", W, H, "case", case, "scale", k)
LINE = H - c(150)
REGION = [W // 2 - c(330), LINE - c(80), c(660), c(60)]
s = Stage(repo, out, REGION, ("player.py", LINE))
BOX = (W // 2 - 620, H - 700, W // 2 + 620, H)
REST = (W // 2 + 520, H - 640)


def take(name, act):
    move(REST, 0.3); until(lambda: seen_rect(s.main) is None, 8); time.sleep(0.6)
    film = Recorder(BOX, 15); time.sleep(0.6); act(); time.sleep(0.8); film.save(s.out / name)


def region_take():
    r = list(s.controller.config.capture_region); move((r[0] + r[2] // 3, r[1] + r[3] // 2), 0.8); time.sleep(1.0)
    edge = (r[0] + r[2] // 4, r[1] - c(4)); drag(edge, (edge[0], edge[1] + c(50)), 1.2); time.sleep(1.2)
    r = list(s.controller.config.capture_region); corner = (r[0] + r[2] + c(4), r[1] + r[3] + c(4)); drag(corner, (corner[0] + c(50), corner[1] + c(10)), 1.0); time.sleep(1.0); move(REST, 0.7); time.sleep(1.4)


def strip_take():
    m = middle(s.plate()); move(m, 0.8); time.sleep(0.9); drag(m, (W // 2 - c(150), H - c(480)), 1.5); time.sleep(0.7); s.say("末班车早就开走了，\n可我还是没有走。"); time.sleep(1.2); s.say("我在旧车站等了你一整夜。"); time.sleep(0.8)
    m = middle(s.plate()); move(m, 0.4); time.sleep(0.4)
    try: move(s.at("恢复位置") if case == "after" else m, 0.7); time.sleep(0.4); click()
    except Exception as error: print("no reset", type(error).__name__)
    time.sleep(1.2); move(REST, 0.7); time.sleep(1.4)


def island_take():
    r = list(s.controller.config.capture_region); move((r[0] + r[2] // 2, r[1] + r[3] // 2), 0.8); time.sleep(1.4)
    if s.opened():
        move(s.at("设置"), 0.8); time.sleep(0.5); click(); time.sleep(2.4)
    else: time.sleep(2.0)


def run(pw):
    s.connect(pw); user.SetCursorPos(*REST); click(); s.begin("matched"); time.sleep(0.2); s.say("我在旧车站等了你一整夜。"); time.sleep(6)
    take("region", region_take); take("strip", strip_take); take("island", island_take); print("window", rect(s.main))


try:
    with sync_playwright() as pw: run(pw)
except BaseException: traceback.print_exc(); s.shot("error"); results.append(("no error", False))
finally: code = s.close()
os._exit(1 if code else 0)
