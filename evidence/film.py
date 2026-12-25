"""The same moves on whatever build is given, one take per feature."""
import asyncio, os, sys, time, traceback
from stage import *
from playwright.sync_api import sync_playwright
repo, out, steps, case = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
W, H = ImageGrab.grab().size; k = user.GetDpiForSystem() / 96; c = lambda css: int(round(css * k))
print("screen", W, H, "case", case, "scale", k)
LINE = H - c(230)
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


def press(name, wait=1.0): move(s.at(name), 0.7); time.sleep(0.25); click(); time.sleep(wait)
def controls():
    """Before, only the strip opened them."""
    r = list(s.controller.config.capture_region); move((r[0] + r[2] // 2, r[1] + r[3] // 2) if case == "after" else middle(s.plate()), 0.8); until(s.opened, 2); time.sleep(0.7)


def strip_take():
    m = middle(s.plate()); move(m, 0.8); time.sleep(0.9); drag(m, (W // 2 - c(150), H - c(560)), 1.5); time.sleep(0.7); s.say("末班车早就开走了，\n可我还是没有走。"); time.sleep(1.2); s.say("我在旧车站等了你一整夜。"); time.sleep(0.8)
    if case == "after":
        m = middle(s.plate()); move(m, 0.4); time.sleep(0.4); press("样式", 0.8); press("恢复位置")
    time.sleep(1.2); move(REST, 0.7); time.sleep(1.4)


def rim_take():
    m = middle(s.plate()); home = s.plate(); move(m, 0.9); until(s.opened, 2); time.sleep(1.5); s.shot("hover")
    drag(m, (W // 2 - c(120), H - c(520)), 1.4); time.sleep(1.2); there = s.plate(); check("the strip can be dragged", there[1] < home[1] - c(100), (home, there)); s.shot("dragged")
    s.say("末班车早就开走了，\n可我还是没有走。"); time.sleep(1.2); s.shot("two rows"); s.say("我在旧车站等了你一整夜。"); time.sleep(0.8)
    click(); time.sleep(0.08); click(); time.sleep(1.2); check("a double click puts it back", s.plate() == home, (home, s.plate())); move(REST, 0.7); time.sleep(1.4)


def style_take():
    controls()
    if case != "after": press("设置", 2.6); key(0x1B); time.sleep(1.2); return
    press("样式"); at_ = s.slider("字号"); drag(at_(28), at_(40), 1.3); time.sleep(0.8); press("黄色", 0.9); press("浅色", 1.0); press("深色", 0.7); press("白色", 0.6); drag(at_(s.controller.config.overlay_font_size), at_(28), 0.9); time.sleep(0.6); move(REST, 0.6); click(); time.sleep(1.2)


def language_take():
    controls()
    if case != "after": press("设置", 2.6); key(0x1B); time.sleep(1.2); return
    press(s.language(), 1.0); press("日语", 0.2); time.sleep(1.4); s.say("古い駅で一晩中あなたを待っていた。"); time.sleep(1.6); move(REST, 0.6); click(); time.sleep(1.2); s.controller.config.target_language = "zh"; s.push(); s.say("我在旧车站等了你一整夜。")


def stop_take(): controls(); press("停止同步", 2.6)


def run(pw):
    s.connect(pw)
    async def change(code):
        await asyncio.sleep(1.1); s.controller.config.target_language = code; await s.controller._emit_app_state(); return {"language": code, "targetFileId": None, "usesFile": False}
    s.controller.change_target_language = change; s.controller.config.source_language = "en"; s.controller.config.target_language = "zh"; user.SetCursorPos(*REST); click(); s.begin("matched"); time.sleep(0.2); s.say("我在旧车站等了你一整夜。"); time.sleep(6)
    s.do(s.controller.stop_session()); time.sleep(2); s.controller.config.capture_region = [W // 2 - c(330), LINE - c(30), c(660), c(60)]; s.controller.config.plate_position = None
    s.begin("matched"); time.sleep(0.5); s.say("我在旧车站等了你一整夜。"); time.sleep(5); move(REST, 0.3); click(); time.sleep(0.5)
    take("rim", rim_take)


try:
    with sync_playwright() as pw: run(pw)
except BaseException: traceback.print_exc(); s.shot("error"); results.append(("no error", False))
finally: code = s.close()
os._exit(1 if code else 0)
