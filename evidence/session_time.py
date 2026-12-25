"""One viewer's picks against the real engine, with every download taking a fixed time."""
import asyncio, hashlib, json, random, sys, tempfile, time
from pathlib import Path
from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.overlay.controller import GuiController
from meocosub2.subtitle_sources import AggregatedSearchCatalog, AggregatedSubtitleResult, AggregatedTitleMatch
from prepare_time import purge_file_cache

NET, label = 1.2, sys.argv[1]
work = Path(tempfile.mkdtemp())
ZH = "我们 必须 在 天黑 之前 离开 这里 你 把 那封 信 藏 哪里 了 没有 人 告诉 今天 要 开会 最后 一班 火车 走".split()
EN = "we have to leave before dark where did you hide that letter nobody told me about a meeting the last train is gone".split()

def srt(cues):
    def at(ms): return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"
    return "".join(f"{i}\n{at(a)} --> {at(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(cues, 1))

rng = random.Random(7)
times = [(3000 * i + 500, 3000 * i + 2600) for i in range(450)]
(work / "s.srt").write_text(srt([(a, b, "".join(rng.choices(ZH, k=5))) for a, b in times]), encoding="utf-8")
for n in range(5):
    keep = [t for i, t in enumerate(times) if i % (29 + 11 * n)]
    (work / f"t{n}.srt").write_text(srt([(a + 120, b + 80, " ".join(rng.choices(EN, k=6))) for a, b in keep]), encoding="utf-8")

def entry(i, lang, name, score):
    return AggregatedSubtitleResult(result_id=i, match_id="m", provider="subdl", provider_label="SubDL", title="x", year=2024,
        imdb_id=None, tmdb_id=None, media_type="episode", season=1, episode=1, parent_title="X", language=lang,
        download_count=9, file_name=name, provider_result=object(), match_score=score, provider_rank=1)

async def emit(*a, **k): pass

async def run(name, reading, purge):
    await asyncio.to_thread(engine._release_translation)
    if purge: purge_file_cache()
    c = GuiController(AppConfig(), emit, config_path=work / "config.toml")
    c._state.source_language, c._state.target_language, c._state.title = "zh", "en", "X"
    c._search_catalog = AggregatedSearchCatalog(matches=[AggregatedTitleMatch(id="m", title="X", year=2024, imdb_id=None, tmdb_id=None,
        media_type="episode", subtitles_count=6, match_score=1, provider_count=1, providers=("subdl",), provider_labels=("SubDL",))],
        results=[entry("s", "zh", "s.srt", 90), *(entry(f"t{n}", "en", f"t{n}.srt", 90 - n) for n in range(5))])
    c._state.search_matches = [{"id": "m", "title": "X", "mediaType": "episode"}]
    async def download(e):
        await asyncio.sleep(NET); return work / e.file_name
    c._aggregator.download = download
    t0 = time.perf_counter(); await c.inspect_source("s", "m"); listed = time.perf_counter() - t0
    await asyncio.sleep(reading)
    t1 = time.perf_counter(); await c.prepare_session("subtitle_pair", "m", "s", "t0"); waited = time.perf_counter() - t1
    pair = c._prepared_runtime.source_candidates[0].pair
    track = [pair.presentation.answer(l) for l in pair.source_lines if l.translation_source != "model"]
    # Start: what is left of the engine's start once the viewer has drawn the region.
    await engine.ensure_ready(); left = time.perf_counter() - t1 - waited
    if getattr(c, "_comparison", None): await c._comparison
    advice = [(a["result_id"], a["unpaired_cues"], a["unpaired_ms"]) for a in c.state_snapshot()["prepared_session"]["target_alignment"]]
    await c.shutdown()
    print(json.dumps({"code": label, "case": name, "target list after": round(listed, 2), "wait after target pick": round(waited, 2),
        "engine ready after that": round(left, 2), "answers": hashlib.sha256("|".join(track).encode()).hexdigest()[:10], "cues": len(track),
        "offset": pair.presentation.offset_ms, "advice": advice}), flush=True)

async def main():
    await run("engine files in memory, 4 s reading the list", 4, False)
    await run("engine files on disk, 4 s reading the list", 4, True)
    await run("engine files on disk, 1.5 s reading the list", 1.5, True)
    engine.shutdown()

if __name__ == "__main__":
    asyncio.run(main())
