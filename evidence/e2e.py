"""The real capture path over a real browser: clock error against the page's own video time.

Sound levels are scripted (these machines have no audio device); picture, window
and player report are real.
"""
import asyncio, os, subprocess, sys, time
code, name = sys.argv[1], sys.argv[2]
sys.path.insert(0, dict(new="src", old="old")[code])
import mss
from PIL import Image
import serve, probe_lib as L
import meocosub2.playback_capture as C
from meocosub2.audio_observation import AudioSession
from meocosub2.timeline import PlaybackTimeline
from meocosub2 import player_window
sound = [True]
C.read_audio_sessions = lambda: [AudioSession(999, 1, .3)] if sound[0] else []
if code == "new":
    real = C.read_media; last = [None]
    def spy(w): last[0] = real(w); return last[0]
    C.read_media = spy
exe = L.find(name); serve.start(); base, again = L.launcher(name, exe)
base = [a.replace("1300,900", "900,650") for a in base]
if len(sys.argv) > 3 and sys.argv[3] == "private": base = base + [dict(chrome="--incognito", edge="--inprivate", firefox="-private-window")[name]]
subprocess.Popen(base + [L.url("a", "Harbour Lights - Episode 3")])
t = serve.wait_truth("a", lambda t: t["ready"] >= 3, 40); time.sleep(2); t = serve.truth["a"]
print(code, name, t, flush=True)
region = (int(t["x"]) + 80, int(t["y"]) + 390, 640, 50)
print("context", player_window.find_visual_context(region), [L.title(h) for h in L.windows()], flush=True)
def truth():
    s = serve.truth["a"]; return s["t"] + (0 if s["paused"] or s["ready"] < 3 else min(.3, time.monotonic() - s["at"]))
class Run:
    def __init__(self): self.cap, self.clock = C.PlaybackCapture(), PlaybackTimeline()
    async def phase(self, label, seconds, audible, command=None):
        sound[0] = audible
        if command: serve.do("a", command)
        end, states, worst, errors = time.monotonic() + seconds, [], 0, []
        while time.monotonic() < end:
            started = time.monotonic(); self.clock.begin_capture(started)
            real_at = truth()
            _, state = await self.cap.capture(grab, region, started)
            if not self.clock.anchored and not states and command and "play" in command and "resume" not in label:
                pass
            self.clock.observe_playback(state, started, self.cap.state_since, time.monotonic())
            p = self.clock.position_ms(started)
            errors.append(None if p is None else p / 1000 - real_at); states.append(state.name[:4])
            await asyncio.sleep(max(0, .4 - (time.monotonic() - started)))
        seen = [e for e in errors if e is not None]
        runs = "".join(s[0] for s in states)
        print(f"  {label:34} end {'LOST' if errors[-1] is None else format(errors[-1], '+.1f'):>6}  worst {max(map(abs, seen), default=0):.1f}  lost {errors.count(None)}/{len(errors)}  {runs}" + (f"  {last[0][1] if last[0] else last[0]}" if code == "new" else ""), flush=True)
    def anchor(self): self.clock.accepts(int(truth() * 1000), 0, 100, now=time.monotonic())
s = mss.MSS()
def grab(r):
    with mss.MSS() as m: i = m.grab(dict(left=r[0], top=r[1], width=r[2], height=r[3])); return Image.frombytes("RGB", i.size, i.rgb)
async def begin(label, at, **k):
    serve.do("a", f"v.pause();v.muted={'true' if k.get('muted') else 'false'};v.currentTime={at};await v.play()")
    await asyncio.sleep(1.5); r = Run(); r.anchor(); print(label, flush=True); return r
async def main():
    r = await begin("A still picture with sound, then a pause", 19)
    await r.phase("moving, sound", 9, True); await r.phase("still, sound", 14, True)
    await r.phase("paused", 8, False, "v.pause()"); await r.phase("resumed, still, sound", 5, True, "await v.play()")
    r = await begin("B black", 21)
    await r.phase("moving, sound", 6, True)
    serve.do("a", "v.pause();v.currentTime=76"); await asyncio.sleep(.5); r.clock = PlaybackTimeline(); serve.do("a", "await v.play()"); await asyncio.sleep(1); r.anchor()
    await r.phase("black, sound", 7, True); await r.phase("black, silent", 6, False)
    await r.phase("paused on black", 8, False, "v.pause()"); await r.phase("resumed, black, sound", 4, True, "await v.play()")
    r = await begin("D muted", 21, muted=1)
    await r.phase("moving, muted", 7, False); await r.phase("still, muted", 7, False); await r.phase("paused", 6, False, "v.pause()")
    r = await begin("C pause with music in another window", 2)
    await r.phase("moving, sound", 12, True)
    serve.do("a", "window.open('/page?id=m&title=Some+Music+Mix','m','popup,left=880,top=600,width=140,height=120')")
    await r.phase("music window opens", 3, True); serve.do("m", "await v.play()"); await asyncio.sleep(.3)
    await r.phase("paused, music", 18, True, "v.pause()"); await r.phase("resumed", 4, True, "await v.play()"); await r.phase("paused again, music", 5, True, "v.pause()")
try: asyncio.run(main())
finally: L.kill(exe)
