"""Time each part of preparing a subtitle session with the real engine and a real provider."""
import asyncio, ctypes, sys, time
from pathlib import Path
from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.live_translation import prepare_session_translation
from meocosub2.subtitle_sources.subdl import BASE_URL, SubdlProvider
from meocosub2.subtitles import align_subtitles, alignment_report, load_subtitle_file


def purge_file_cache():
    """Drop Windows' standby list, so the next model load reads the disk as after a reboot."""
    adv, k, nt = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    k.GetCurrentProcess.restype = ctypes.c_void_p
    token = ctypes.c_void_p()
    adv.OpenProcessToken(ctypes.c_void_p(k.GetCurrentProcess()), 0x28, ctypes.byref(token))
    class P(ctypes.Structure):
        _pack_ = 4
        _fields_ = [("n", ctypes.c_uint32), ("luid", ctypes.c_uint64), ("attr", ctypes.c_uint32)]
    luid = ctypes.c_uint64()
    adv.LookupPrivilegeValueW(None, "SeProfileSingleProcessPrivilege", ctypes.byref(luid))
    p = P(1, luid.value, 2)
    adv.AdjustTokenPrivileges(token, False, ctypes.byref(p), 0, None, None)
    cmd = ctypes.c_int(4)
    return hex(nt.NtSetSystemInformation(80, ctypes.byref(cmd), 4) & 0xFFFFFFFF)


async def timed(label, work):
    t = time.perf_counter()
    try:
        out = await work
    except Exception as e:
        out = e
    print(f"{label:46s} {time.perf_counter() - t:7.2f} s  {type(out).__name__ if isinstance(out, Exception) else ''} {str(out)[:90] if isinstance(out, Exception) else ''}", flush=True)
    return out


async def provider(work):
    p = SubdlProvider(AppConfig())
    p._cache_dir = work / "subdl"
    for sd in ("sd1300064", "sd1656864"):
        page = await timed(f"subdl page {sd}", p._fetch_next_data(f"{BASE_URL}/en/subtitle/{sd}/x"))
        if isinstance(page, Exception):
            continue
        seasons = (page.get("movieInfo") or {}).get("seasons") or []
        if seasons:
            page = await timed("subdl season page", p._fetch_next_data(f"{BASE_URL}/en/subtitle/{sd}/x/{seasons[0]['number']}"))
            if isinstance(page, Exception):
                continue
        found = [r for r in p._parse_page_subtitles(title="x", year=None, match_id="m", requested_languages={"en", "zh"}, page_props=page)][:5]
        print("files", len(found))
        paths = []
        for i, r in enumerate(found):
            got = await timed(f"  subdl download {i + 1}, one after another", p.download(r))
            if isinstance(got, Path):
                paths.append(got)
        async def both():
            return await asyncio.gather(*(p.download(r) for r in found[:4]))
        await timed("  the same 4 at once", both())
        for path in paths[:2]:
            t = time.perf_counter(); lines = load_subtitle_file(path); a = time.perf_counter() - t
            t = time.perf_counter(); align_subtitles(lines, lines); alignment_report(lines, lines); b = time.perf_counter() - t
            print(f"  read a file of {len(lines)} cues {a:.3f} s, pair and weigh it {b:.3f} s", flush=True)
        if paths:
            return


async def main():
    work = Path(sys.argv[1]); work.mkdir(parents=True, exist_ok=True)
    await provider(work)
    t = time.perf_counter()
    engine.install_engine()
    while engine.status().phase == "installing":
        await asyncio.sleep(1)
    print("installed", engine.status(), round(time.perf_counter() - t), flush=True)
    for turn in range(3):
        await timed(f"engine cold, files in memory ({turn})", prepare_session_translation(required=True))
        await timed("engine already warm", prepare_session_translation(required=True))
        await asyncio.to_thread(engine._release_translation)
    for turn in range(2):
        print("purge", purge_file_cache())
        await timed(f"engine cold, files read from disk ({turn})", prepare_session_translation(required=True))
        print(engine.status().message)
        await asyncio.to_thread(engine._release_translation)
    engine.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
