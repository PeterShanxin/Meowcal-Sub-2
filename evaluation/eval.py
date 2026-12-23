"""Translate the evaluation scripts through the app's own live translator."""
import asyncio, json, sys, time, urllib.request, pathlib
HERE = pathlib.Path(__file__).parent
from pydantic import TypeAdapter
from meocosub2 import engine, language_catalog, live_translation, prompts, translator
from meocosub2.names.table import NameTable
language_catalog._catalog = language_catalog.LanguageCatalog(TypeAdapter(tuple[language_catalog.Language, ...]).validate_json((HERE / "core-languages.json").read_bytes()))
group, rep = int(sys.argv[1]), int(sys.argv[2])
calls = []
lock = asyncio.Lock()
def post(req):
    r = urllib.request.Request("http://127.0.0.1:18799/v1/chat/completions", json.dumps(req).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=120))
async def complete(req, timeout_s):
    async with lock:
        t = time.perf_counter(); out = await asyncio.to_thread(post, req)
        calls.append((time.perf_counter() - t, out.get("timings", {}).get("prompt_n"), out.get("timings", {}).get("predicted_n")))
        return out
engine.complete = complete
live_translation.NAME_PAUSE_S = 0.0
async def run(s, cond):
    src, tgt = (("zh", "en") if s["lang"] == "zh" else ("en", "zh"))
    names = NameTable.for_languages(src, tgt) if cond == "names" else None
    tr = live_translation.LiveTranslator(translator.TranslationClient(120), src, tgt, names)
    passes = []
    for _ in range(2):
        out = []; tr._cache.clear()
        for line in s["lines"]:
            if cond == "nocontext": tr._context.clear()
            n0 = len(calls); t = time.perf_counter()
            text = await tr.translate(line)
            dt = time.perf_counter() - t; n1 = len(calls)
            if tr._naming: await tr._naming
            out.append({"src": line, "out": text, "s": round(dt, 3), "calls": calls[n0:n1], "naming": calls[n1:], "names": names.names_in(line) if names else []})
        passes.append(out)
    return {"passes": passes, "table": dict(names._renderings) if names else {}}
async def main():
    S = json.loads((HERE / "scripts.json").read_text(encoding="utf-8")); R = {}
    await complete({"messages": [{"role": "user", "content": "你好"}], "max_tokens": 5}, 60)
    for i, (k, s) in enumerate(S.items()):
        if i % 8 != group: continue
        for cond in ("base", "nocontext", "names"):
            R[k + "|" + cond] = await run(s, cond)
        print(k, flush=True)
    p = pathlib.Path("results2"); p.mkdir(exist_ok=True)
    (p / f"{group}-{rep}.json").write_text(json.dumps(R, ensure_ascii=False), encoding="utf-8")
asyncio.run(main())
