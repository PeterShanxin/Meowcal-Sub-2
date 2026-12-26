"""Pick a target, press Start, and time the first line on the strip: real engine, real capture and Windows OCR."""
import asyncio, ctypes, json, subprocess, sys, tempfile, time
from pathlib import Path
ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.overlay.controller import GuiController
from meocosub2.subtitle_sources import AggregatedSearchCatalog, AggregatedSubtitleResult, AggregatedTitleMatch
from prepare_time import purge_file_cache

NET, label, HERE = 1.2, sys.argv[1], Path(__file__).parent
work = Path(tempfile.mkdtemp())
EN = ["We should have left before the storm came in", "Nobody told me the last ferry was cancelled", "Then we walk to the lighthouse and wait", "My brother kept the keys in a biscuit tin",
      "You painted the kitchen while I was asleep", "The radio only plays when it rains outside", "I counted eleven gulls on the fishing boat", "Please close the window before you go out",
      "He wrote her name on every envelope", "The baker opens at five even on Sundays", "Your coat is still hanging behind the door", "We never found out who sent the flowers",
      "Take the second road after the stone bridge", "There were footprints down to the water"]
at = lambda ms: "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
def srt(name, texts): (work / name).write_text("\n".join(f"{i + 1}\n{at(i * 2600)} --> {at(i * 2600 + 2200)}\n{t}\n" for i, t in enumerate(texts)), encoding="utf-8")
srt("s.srt", EN)
for n in range(5): srt(f"t{n}.srt", [f"第{i + 1}句的译文" for i in range(len(EN) - n)])
(work / "lines.json").write_text(json.dumps(EN), encoding="utf-8")
user = ctypes.WinDLL("user32"); W, H = user.GetSystemMetrics(0), user.GetSystemMetrics(1)
REGION = [max(10, W // 2 - 480), H - 230, min(960, W - 20), 80]

def entry(i, lang, name, score):
    return AggregatedSubtitleResult(result_id=i, match_id="m", provider="subdl", provider_label="SubDL", title="x", year=2024,
        imdb_id=None, tmdb_id=None, media_type="episode", season=1, episode=1, parent_title="X", language=lang,
        download_count=9, file_name=name, provider_result=object(), match_score=score, provider_rank=1)

async def emit(*a, **k): pass

async def run(name, mode, reading, drawing, purge):
    await asyncio.to_thread(engine._release_translation)
    if purge: purge_file_cache()
    c = GuiController(AppConfig(capture_region=list(REGION)), emit, config_path=work / "config.toml")
    c._state.source_language, c._state.target_language, c._state.title = "en", "zh", "X"
    c.config.source_language, c.config.target_language = "en", "zh"
    c._search_catalog = AggregatedSearchCatalog(matches=[AggregatedTitleMatch(id="m", title="X", year=2024, imdb_id=None, tmdb_id=None,
        media_type="episode", subtitles_count=6, match_score=1, provider_count=1, providers=("subdl",), provider_labels=("SubDL",))],
        results=[entry("s", "en", "s.srt", 90), *(entry(f"t{n}", "zh", f"t{n}.srt", 90 - n) for n in range(5))])
    c._state.search_matches = [{"id": "m", "title": "X", "mediaType": "episode"}]
    fetched = []
    async def download(e):
        fetched.append((time.perf_counter(), e.result_id)); await asyncio.sleep(NET); return work / e.file_name
    c._aggregator.download = download
    shown = []
    async def spy(kind, payload):
        if kind == "subtitle" and payload.get("text"): shown.append((time.perf_counter(), payload["source"], payload["text"][:14]))
    c._emit_app_event = spy
    if mode == "subtitle_pair":
        await c.inspect_source("s", "m"); await asyncio.sleep(reading)
        t1 = time.perf_counter(); await c.prepare_session(mode, "m", "s", "t0")
    else:
        t1 = time.perf_counter(); await c.prepare_session(mode)
    waited = time.perf_counter() - t1
    await asyncio.sleep(drawing)
    player = subprocess.Popen([sys.executable, str(HERE / "realplayer.py"), str(work / "lines.json"), str(REGION[1] + 40)], stdout=subprocess.PIPE, text=True)
    await asyncio.to_thread(player.stdout.readline)  # the first line is on screen
    t2 = time.perf_counter(); await c.start_session(); started = time.perf_counter() - t2
    end = time.perf_counter() + 24
    while time.perf_counter() < end and not any(s == "matched" for _, s, _ in shown) and (mode == "subtitle_pair" or not shown): await asyncio.sleep(0.05)
    first = shown[0] if shown else None; own = next((x for x in shown if x[1] == "matched"), None)
    since = lambda x, t: round(x[0] - t, 2) if x else None
    late = [i for t, i in fetched if t > t2]
    print(json.dumps({"code": label, "case": name, "prepare": round(waited, 2), "Start returns": round(started, 2), "Start to first line": since(first, t2), "Start to file's line": since(own, t2),
        "pick to first line, less drawing": round(first[0] - t1 - drawing, 2) if first else None, "first": first and first[1:], "downloads": [i for _, i in fetched], "begun after Start": late}, ensure_ascii=False), flush=True)
    await c.stop_session(); await c.shutdown(); player.kill()

async def main():
    await run("files, engine on disk, 4 s list, 3 s region", "subtitle_pair", 4, 3, True)
    await run("files, engine on disk, 1.5 s list, 1 s region", "subtitle_pair", 1.5, 1, True)
    await run("files, engine in memory, 4 s list, 3 s region", "subtitle_pair", 4, 3, False)
    await run("no files, engine on disk, 3 s region", "ocr_fallback", 0, 3, True)
    engine.shutdown()

asyncio.run(main())
