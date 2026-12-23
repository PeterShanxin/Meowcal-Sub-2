"""The app's own no-file session on Windows: real capture, recognition and translation."""
import asyncio, json, statistics, subprocess, sys, time, pathlib, os
HERE = pathlib.Path(__file__).parent
import meocosub2
from meocosub2 import engine, live_translation
from meocosub2.config import AppConfig
from meocosub2.models import PreparedRuntime
from meocosub2.sync import DirectTranslationSession, run_session_loop
from meocosub2.capture import capture_region
print("package", meocosub2.__file__, flush=True)
lang = sys.argv[1]; work = pathlib.Path("screen"); work.mkdir(exist_ok=True); out = pathlib.Path("results2"); out.mkdir(exist_ok=True)
S = json.loads((HERE / "scripts.json").read_text(encoding="utf-8"))
lines = S["old_" + lang]["lines"] + S["new_" + lang]["lines"]
(work / "lines.json").write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
config = AppConfig(source_language=lang, target_language="en" if lang == "zh" else "zh")
config.ocr_source = "zh-Hans" if lang == "zh" else "en"; config.ocr_engine = "ppOcrV6"; config.capture_region = (50, 280, 900, 110)
async def run(cond):
    (work / "finished").unlink(missing_ok=True)
    naming = []; reads = []; shown = []; opened = []
    async def factory():
        if not opened:
            opened.append(await live_translation.open_live_translator(config, PreparedRuntime("ocr_fallback") if cond == "names" else None))
            client = opened[0][0]; plain = client.translate
            async def timed(text, *a, **k):
                t = time.time(); r = await plain(text, *a, **k)
                (naming if len(a) == 2 and not k else reads).append({"text": text, "out": r, "s": time.time() - t, "t": t, "names": k.get("names")})
                return r
            client.translate = timed
        return opened[0][1]
    await factory()
    player = subprocess.Popen([sys.executable, str(HERE / "captions.py"), str(work), str(work / "lines.json"), lang])
    async def show(text, source): shown.append({"t": time.time(), "text": text})
    session = DirectTranslationSession([], config, factory)
    loop = asyncio.create_task(run_session_loop(session, config, show))
    await asyncio.sleep(20); capture_region((0, 0, 1000, 400)).save(work / f"{lang}-{cond}.png")
    while not (work / "finished").exists() and not loop.done(): await asyncio.sleep(1)
    await asyncio.sleep(4); loop.cancel(); r = await asyncio.gather(loop, return_exceptions=True); print(cond, r, flush=True)
    if hasattr(opened[0][1], "close"): await opened[0][1].close()
    player.wait(10)
    s = sorted(x["s"] for x in reads)
    captions = [json.loads(l) for l in (work / "player.jsonl").read_text(encoding="utf-8").splitlines()]
    late = sorted(min((x["t"] + x["s"] for x in reads if c["t"] < x["t"] < c["t"] + 2.9), default=c["t"]) - c["t"] for c in captions)
    print(cond, "captions", len(captions), "lines", len(reads), "blank", sum(not x["out"] for x in reads), "median", round(statistics.median(s), 2), "p95", round(s[int(len(s) * .95)], 2), "max", round(s[-1], 2), "| caption to answer median", round(statistics.median(late), 2), "p95", round(late[int(len(late) * .95)], 2), "| naming", len(naming), round(statistics.median([x["s"] for x in naming] or [0]), 2), flush=True)
    return {"reads": reads, "naming": naming, "shown": shown, "captions": captions}
async def main():
    engine.install_engine()
    while engine.status().phase == "installing": await asyncio.sleep(3)
    print(engine.status(), flush=True)
    await engine.ensure_ready(); R = {}
    for cond in ("before", "names"): R[cond] = await run(cond)
    engine.shutdown()
    (out / f"screen-{lang}.json").write_text(json.dumps(R, ensure_ascii=False), encoding="utf-8")
asyncio.run(main())
