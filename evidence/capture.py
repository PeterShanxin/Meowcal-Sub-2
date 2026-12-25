"""What a screen capture shows of the strip and the live controls, and whether a pause is still noticed."""
import asyncio, os, re, sys, time, traceback
from stage import *
from PIL import ImageChops, ImageStat
from playwright.sync_api import sync_playwright

repo, out, case = sys.argv[1], sys.argv[2], sys.argv[3]
W, H = ImageGrab.grab().size; k = user.GetDpiForSystem() / 96; c = lambda css: int(round(css * k))
print("screen", W, H, "build", sys.getwindowsversion().build, case, "scale", k)
LINE = H - c(230); REGION = [W // 2 - c(330), LINE - c(35), c(660), c(70)]
os.environ["STILL"] = "1"
s = Stage(repo, out, REGION, ("player.py", LINE))
AWAY = (60, 100); LINES = ["我在旧车站等了你一整夜。", "末班车早就开走了，\n可我还是没有走。", "天快亮的时候，雨停了。"]
box = lambda r: (r[0], r[1], r[0] + r[2], r[1] + r[3])
HIGH, MID = (W // 2 - c(120), int(H * 0.2)), (W // 2 + c(150), int(H * 0.42))


def front():
    """The player over whatever else a fresh runner has on its desktop."""
    h = wintypes.HWND(user.FindWindowW(None, "Player"))
    for order in (-1, -2): user.SetWindowPos(h, wintypes.HWND(order), 0, 0, 0, 0, 0x13)
    user.SetWindowPos(wintypes.HWND(s.strip), wintypes.HWND(-1), 0, 0, 0, 0, 0x13); time.sleep(0.3)


def affinity(h):
    v = wintypes.DWORD(); user.GetWindowDisplayAffinity(wintypes.HWND(h), ctypes.byref(v)); return v.value


def gdi_shot():
    import mss
    with mss.mss() as m: i = m.grab({"left": 0, "top": 0, "width": W, "height": H})
    return Image.frombytes("RGB", i.size, i.bgra, "raw", "BGRX")


def ours(base, area=None):
    """The box of whatever a capture shows that the player alone does not."""
    a, b = gdi_shot(), base
    if area: a, b = a.crop(area), b.crop(area)
    return ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 6 else 0).getbbox()


def leave(): move(AWAY, 0.2); return until(lambda: seen_rect(s.main) is None, 14)
def hover(p): move(p, 0.4); t = until(s.opened, 3); time.sleep(0.5); return t


def places(base, shown):
    word = "shows" if shown else "leaves out"
    for name, to in (("beside the region", None), ("in the middle", MID), ("high over the picture", HIGH)):
        if to:
            m = middle(s.plate()); hover(m); drag(m, to, 0.8); time.sleep(0.5)
            check(f"the strip went {name}", abs(middle(s.plate())[1] - to[1]) < 5, s.plate())
        leave(); time.sleep(0.4); p = s.plate(); found = ours(base)
        check(f"a capture {word} the strip {name}", (found is not None) == shown and user.IsWindowVisible(wintypes.HWND(s.strip)), (found, p, hex(affinity(s.strip))))
        s.shot(f"{case}-{'on' if shown else 'off'}-{name.split()[-1]}")
        hover(middle(p)); time.sleep(0.6); bar = s.opened(); found = ours(base, bar) if bar else "no controls"
        check(f"and {word} the controls there", bar and (found is not None) == shown, (bar, found, hex(affinity(s.main))))
        check("nothing of ours is in the region", ours(base, box(s.controller.config.capture_region)) is None)
        s.shot(f"{case}-{'on' if shown else 'off'}-{name.split()[-1]}-open")


def pick_switch(on, watching=False):
    if watching:
        r = s.controller.config.capture_region; hover((r[0] + r[2] // 3, r[1] + r[3] // 2)); move(s.at("样式"), 0.3); time.sleep(0.2); click(); time.sleep(0.6); move(s.at("更多设置"), 0.3); time.sleep(0.2); click(); time.sleep(1.5)
    else: s.studio.get_by_role("button", name="打开设置", exact=True).first.click(); time.sleep(0.8)
    d = s.studio.get_by_role("dialog").first; d.get_by_role("button", name=re.compile("^字幕(浮层)?样式$")).first.click(); time.sleep(0.5)
    if on is not None:
        it = d.get_by_role("checkbox", name="在录屏和串流中显示浮窗"); info("switch was", it.is_checked()); changed = it.is_checked() != on
        if it.is_checked() != on:
            it.focus(); key(0x20) if user.GetForegroundWindow() == s.main else it.press("Space"); time.sleep(0.4)
        s.studio.screenshot(path=str(s.out / f"settings-{case}-{'on' if on else 'off'}.png"))
        if changed: d.get_by_role("button", name="保存更改").click(); time.sleep(0.8)
        check("the switch is saved", s.controller.config.overlay_in_screen_capture == on)
    else: s.studio.screenshot(path=str(s.out / f"settings-{case}.png"))
    s.shot(f"settings-desktop-{case}-{on}"); check("the studio itself is in a capture", affinity(s.main) == 0, hex(affinity(s.main)))
    if watching:
        from meocosub2.player_window import captured_windows as cw
        check("the studio opened in a session is not taken for our controls", user.IsWindowVisible(wintypes.HWND(s.main)) and not any(w[2] > 440 * s.dpr and w[3] > 300 for w in cw()), (cw(), rect(s.main)))
    s.studio.keyboard.press("Escape"); time.sleep(0.8)


def begin(): s.begin("matched"); time.sleep(0.8); s.say(LINES[0]); until(lambda: seen_rect(s.main) is None, 9); time.sleep(0.3)
def end(): s.do(s.controller.stop_session()); time.sleep(1.8)


def film(name):
    still = os.environ.pop("STILL", None); s.play(("player.py", LINE)); time.sleep(2.5); front(); move(AWAY, .1); click()
    if still: os.environ["STILL"] = still
    leave(); time.sleep(0.4); r = Recorder((0, 0, W, H), 10); time.sleep(0.8)
    m = middle(s.plate()); move(m, 0.7); time.sleep(0.8); drag(m, HIGH, 1.6); time.sleep(0.5); move((HIGH[0] + c(480), HIGH[1] + c(260)), 0.7); time.sleep(0.4); s.say(LINES[1]); time.sleep(2.0); s.say(LINES[2]); time.sleep(1.6); r.save(s.out / name)
    m = middle(s.plate()); hover(m); click(); time.sleep(.08); click(); time.sleep(0.6); s.say(LINES[0]); s.play(("player.py", LINE)); time.sleep(2); front(); move(AWAY, .1); click(); time.sleep(0.4)


def pause_seen(limit=16):
    """Seconds from the pause until the backend holds the clock, with a new line every 1.5 s."""
    import mss
    from meocosub2.playback_capture import PlaybackCapture
    from meocosub2.timeline import PlaybackState
    stop = s.out / "pause"; stop.unlink(missing_ok=True); region = tuple(s.controller.config.capture_region)
    async def go():
        probe, shown, began, paused, states = PlaybackCapture(), 0, time.monotonic(), None, []
        def grab(r):
            with mss.mss() as m: i = m.grab({"left": r[0], "top": r[1], "width": r[2], "height": r[3]})
            return Image.frombytes("RGB", i.size, i.bgra, "raw", "BGRX")
        while True:
            at = time.monotonic()
            if at - began > shown * 1.5: shown += 1; await asyncio.to_thread(s.say, LINES[shown % 3])
            if paused is None and at - began > 5: stop.touch(); paused = at
            _, state = await probe.capture(grab, region, at); states.append(state.name)
            if paused and state is PlaybackState.STOPPED: return round(at - paused, 2), sum(x == "ADVANCING" for x in states), len(states)
            if paused and at - paused > limit: return None, sum(x == "ADVANCING" for x in states), len(states)
            await asyncio.sleep(max(0, 0.25 - (time.monotonic() - at)))
    box = {}; t = threading.Thread(target=lambda: box.update(r=asyncio.run(go()))); t.start(); t.join(); result = box['r']; stop.unlink(missing_ok=True); time.sleep(0.5); return result


def run(pw):
    s.connect(pw); user.SetCursorPos(*AWAY)
    subprocess.run(['taskkill', '/f', '/im', 'StartMenuExperienceHost.exe'], capture_output=True); front(); move((W // 2, H // 2), .1); click(); move(AWAY, .1)
    user.ShowWindow(wintypes.HWND(s.main), 0); time.sleep(0.8)
    for attempt in range(25):
        base = gdi_shot(); near = lambda p, q: all(abs(a - b) < 6 for a, b in zip(p, q))
        if all(near(base.getpixel((x, y)), (0x22, 0x38, 0x4f)) for x in (12, W - 12) for y in (12, H // 2)): break
        subprocess.run(['taskkill', '/f', '/im', 'StartMenuExperienceHost.exe'], capture_output=True); front(); move((W // 2, H // 2), .1); click(); move(AWAY, .1); time.sleep(1)
    info("the player was in front after", attempt); base.save(s.out / "base.png")
     user.ShowWindow(wintypes.HWND(s.main), 5); time.sleep(0.5)
    pick_switch(None if case == "before" else False); click(); time.sleep(0.4)
    begin()
    if case == "before":
        for name, to in (("beside", None), ("high", HIGH)):
            if to: m = middle(s.plate()); hover(m); drag(m, to, 0.8); time.sleep(0.5)
            leave(); time.sleep(0.4); info(f"before, {name}: a capture shows", ours(base))
        m = middle(s.plate()); hover(m); click(); time.sleep(.08); click(); time.sleep(0.6); film("film-before"); return
    places(base, False); m = middle(s.plate()); hover(m); click(); time.sleep(.08); click(); time.sleep(0.6); film("film-off")
    pick_switch(True, watching=True); time.sleep(1.5); s.say(LINES[0]); check("back in the session it is in captures", user.IsWindowVisible(wintypes.HWND(s.strip)) and affinity(s.strip) == 0, hex(affinity(s.strip)))
    end(); check("stopped, the studio is in captures", affinity(s.main) == 0, hex(affinity(s.main))); user.SetCursorPos(*AWAY); click(); begin(); check("the next session has it there too", affinity(s.strip) == 0)
    places(base, True)
    from meocosub2.player_window import captured_windows as cw
    r = s.controller.config.capture_region; hover((r[0] + r[2] // 3, r[1] + r[3] // 2)); time.sleep(0.6); o = seen_rect(s.main); found = cw()
    check("open controls and the strip are both known to be in captures", o and len(found) == 2 and any(abs(w[0] - o[0]) < 3 and abs(w[1] - o[1]) < 3 and abs(w[0] + w[2] - o[2]) < 3 for w in found), (found, o)); leave(); time.sleep(0.5)
    # a pause, with the strip over the picture that is watched
    os.environ["PAUSE"] = str(s.out / "pause"); s.play(("picture.py", LINE)); time.sleep(4); front(); move(AWAY, .1); click(); time.sleep(0.5); s.shot("pause-scene")
    import meocosub2.playback_capture as pc, meocosub2.player_window as pw_
    real, players = pc.captured_windows, pw_.DESKTOP_PLAYERS; r = s.controller.config.capture_region
    NEAR = (W // 2, r[1] + r[3] - int(r[2] * 9 / 16 * 0.72))
    WIDE = [c(12), r[1], W - c(24), r[3]]; small = list(r); wide = (W // 2, max(c(90), WIDE[1] + WIDE[3] - int(WIDE[2] * 9 / 16 * 0.72)))
    for kind, to, r, limit in (("a web video", wide, WIDE, 3), ("a small web video", NEAR, small, 6), ("a desktop player", HIGH, small, 3)):
        s.controller.config.capture_region = list(r)
        pw_.DESKTOP_PLAYERS = frozenset({"python.exe"}) if kind == "a desktop player" else players
        m = middle(s.plate()); hover(m); drag(m, to, 0.8); leave(); s.shot("pause-" + kind.replace(" ", "-"))
        info("windows a capture shows", (pc.captured_windows(), pw_.find_player_window(tuple(r)), pw_.find_visual_context(tuple(r))))
        seen = pause_seen(); check(f"a pause of {kind} is noticed under a strip that keeps changing", seen[0] is not None and seen[0] < limit and seen[1] > 5, seen)
        pc.captured_windows = lambda: frozenset(); info("without leaving the strip out of the comparison", pause_seen(12)); pc.captured_windows = real
    pw_.DESKTOP_PLAYERS = players; s.controller.config.capture_region = small
    s.play(("player.py", LINE)); time.sleep(2); front(); move(AWAY, .1); click(); time.sleep(0.4); s.say(LINES[0])
    m = middle(s.plate()); hover(m); click(); time.sleep(.08); click(); time.sleep(0.6); film("film-on")
    # a region without any space around it
    end(); s.controller.config.capture_region = [0, 0, W, H]; s.do(s.controller._emit_config() if hasattr(s.controller, "_emit_config") else asyncio.sleep(0))
    s.studio.reload(); time.sleep(2.5); s.begin("matched"); time.sleep(0.8); s.say(LINES[0]); time.sleep(0.8); r = s.plate()
    check("over the region the strip is never captured", affinity(s.strip) == 0x11, (hex(affinity(s.strip)), r))


code = 1
try:
    with sync_playwright() as pw: run(pw)
except BaseException: traceback.print_exc(); s.shot("error"); results.append(("no error", False))
finally: code = s.close()
os._exit(1 if code else 0)
