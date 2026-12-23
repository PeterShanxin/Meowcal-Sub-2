"""A real session: real capture and Windows OCR over a synthetic player, a stub for the model."""
import asyncio, ctypes, json, subprocess, sys, time
from pathlib import Path
ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
repo = Path(sys.argv[1]); out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(repo / "src"), str(repo)]
from PIL import ImageGrab
import meocosub2.overlay.controller as cm
from meocosub2 import engine
from meocosub2.models import PreparedRuntime, SourceSubtitleCandidate
from meocosub2.subtitles import align_subtitles, load_subtitle_file
from tests.test_subtitle_editor import editor_server
cm.engine.status = lambda: engine.EngineStatus("ready", "ok")
W, H = ImageGrab.grab().size; REGION = [W // 2 - 550, H - 300, 1100, 90]
FILE = ["We should have left the harbour before the storm came in", "Nobody told me the last ferry was cancelled", "Then we walk to the lighthouse and wait there",
        "My brother kept the keys in an old biscuit tin", "You painted the whole kitchen while I was asleep", "The radio only plays when it rains outside", "I counted eleven gulls on the fishing boat",
        "Please close the window before the candles go out", "He wrote her name on every single envelope", "The baker opens at five even on Sundays", "Your coat is still hanging behind the door",
        "We never found out who sent the flowers", "Take the second road after the stone bridge", "There were footprints all the way to the water", "She learned to swim in that very river", "Tomorrow the train leaves without us"]
OTHER = ["The professor keeps his telescope in the attic", "Your violin lesson starts at a quarter past four", "I never ordered seventeen boxes of oranges", "This elevator only stops on odd floors", "Grandmother repaired that fence twice last summer",
         "Somebody parked a tractor outside the library", "Her passport expired three weeks ago", "The museum lends bicycles to its visitors", "Do not feed the parrot after midnight", "Every umbrella in this shop is yellow"]
reworded = lambda i: {1: "Nobody said that the last ferry had been cancelled", 3: "My brother always hid the keys in a biscuit tin", 5: "That radio only works when it is raining"}.get(i, FILE[i])
SCENES = {
    "the right file, played from the middle": [reworded(i) for i in range(3, 10)],
    "the right file, with a seek": [FILE[i] for i in (0, 1, 2, 3, 10, 11, 12, 13)],
    "the wrong file": OTHER,
    "the wrong file, then the right one": OTHER[:8] + FILE[4:9],
}
stamp = lambda ms: "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
def srt(path, texts): path.write_text("\n".join(f"{i + 1}\n{stamp(i * 2600)} --> {stamp(i * 2600 + 2200)}\n{t}\n" for i, t in enumerate(texts)), encoding="utf-8"); return path
class Stub:
    async def translate(self, text, *a, **k): await asyncio.sleep(0.3); return "AI：" + text[:12]
    async def translate_from_file(self, text, *a, **k): return await self.translate(text)
    async def close(self): pass
async def open_stub(*a, **k): return Stub(), Stub()
async def main():
    work = out / "work"; work.mkdir(exist_ok=True)
    cm.open_live_translator = open_stub
    async def no_embedding(): raise engine.EngineInstallError("no embedding here")
    cm.engine.ensure_embedding_ready = no_embedding
    app = editor_server(work); controller = app.controller; config = controller.config
    config.capture_region = REGION; config.ocr_engine = "windows"; config.ocr_source = "en"; config.source_language = "en"; config.sync_bias_ms = 0
    source = load_subtitle_file(srt(work / "file.srt", FILE)); target = load_subtitle_file(srt(work / "file.zh.srt", [f"第{i + 1}句的译文" for i in range(len(FILE))]))
    began = 0; seen = []
    emit = controller._emit_app_event
    async def spy(kind, payload):
        if kind == "state" and controller._state.status == "running" and (not seen or seen[-1] != controller._state.subtitle_match):
            seen.append(controller._state.subtitle_match); print(f"  {time.time() - began:5.1f}s STATUS {seen[-1]}", flush=True)
        if kind == "subtitle" and payload.get("text"): print(f"  {time.time() - began:5.1f}s strip: {payload['text']} ({payload['source']})", flush=True)
        await emit(kind, payload)
    controller._emit_app_event = spy
    for name, lines in SCENES.items():
        print("==", name, flush=True); (work / "lines.json").write_text(json.dumps(lines), encoding="utf-8")
        controller._prepared_runtime = PreparedRuntime("subtitle_pair", target_lines=target, source_candidates=[SourceSubtitleCandidate("source-1", "file.srt", "Local", "en", str(work / "file.srt"), align_subtitles(source, target))])
        seen.clear(); player = subprocess.Popen([sys.executable, str(Path(__file__).with_name("realplayer.py")), str(work / "lines.json"), str(REGION[1] + 45)])
        await asyncio.sleep(1.2); began = time.time()
        try: await controller.start_session()
        except Exception as error: print("  could not start:", type(error).__name__, error); player.kill(); continue
        await asyncio.sleep(1.5 + len(lines) * 2.6 + 0.5); ImageGrab.grab().save(out / (name.replace(" ", "-").replace(",", "") + ".png"))
        await controller.stop_session(); player.kill(); print("RESULT", name, seen, flush=True)
asyncio.run(main())
