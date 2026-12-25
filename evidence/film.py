"""Film the studio with invented titles: python evidence/film.py before|after OUT"""

import asyncio
import base64
import re
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

from meocosub2 import engine
from meocosub2.capture import OcrResolution
from meocosub2.config import AppConfig
from meocosub2.models import SearchRequest
from meocosub2.overlay.server import OverlayServer
from meocosub2.subtitle_sources.aggregator import SubtitleSearchAggregator
from meocosub2.subtitle_sources.subdl import SubdlProvider
from meocosub2.subtitle_sources.types import (
    ProviderSearchCatalog,
    ProviderSubtitleMatch,
    ProviderSubtitleResult,
)

mode, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
import meocosub2

print(mode, meocosub2.__file__)
TOKEN = "film"
SHOWS = {
    "港湾灯火": (2023, {1: range(1, 9), 2: range(1, 7)}, "#24506b", "#e8b26a"),
    "北岸来信": (2021, {1: range(1, 7)}, "#5a3b52", "#d9a5a0"),
    "雨季列车": (2024, {1: [1, 2, 3, 5]}, "#2f4f43", "#c9d6a3"),
}
FILMS = {"纸灯笼": (2019, "#6b3324", "#f1cf8e")}


def poster(title, dark, light):
    svg = f"""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 120 176'>
<defs><linearGradient id='g' x2='0' y2='1'><stop stop-color='{light}'/><stop offset='1' stop-color='{dark}'/></linearGradient></defs>
<rect width='120' height='176' fill='url(#g)'/><circle cx='84' cy='46' r='20' fill='{light}'/>
<path d='M0 126q30-26 60-8t60-10v68H0z' fill='{dark}'/></svg>"""
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


POSTERS = {t: poster(t, d, l) for t, (_, _, d, l) in SHOWS.items()} | {
    t: poster(t, d, l) for t, (_, d, l) in FILMS.items()
}


def match(ident, title, kind, year, **extra):
    return ProviderSubtitleMatch(ident, "subdl", "SubDL", title, year, None, None, kind, **extra)


def files(m, stem):
    return [
        ProviderSubtitleResult(
            f"{m.id}-{language}-{rank}", m.id, "subdl", "SubDL", m.title, m.year, None,
            m.media_type, language, 4200 - rank * 900, f"{stem}.{release}.srt",
            season=m.season, episode=m.episode, parent_title=m.parent_title,
        )
        for language, releases in (
            ("en", ("WEB-DL.1080p.en", "BluRay.720p.en", "HDTV.x264.en")),
            ("zh", ("WEB-DL.1080p.chs", "BluRay.chs")),
        )
        for rank, release in enumerate(releases)
    ]


async def catalog(self, query, languages):
    await asyncio.sleep(0.9)
    matches, results = [], []
    for title, (year, seasons, *_) in SHOWS.items():
        if title not in query:
            continue
        stem = {"港湾灯火": "Harbor.Lights", "北岸来信": "North.Shore", "雨季列车": "Monsoon.Train"}[title]
        for season, episodes in seasons.items():
            for episode in episodes:
                m = match(f"{stem}-{season}-{episode}", "", "episode", year, season=season,
                          episode=episode, parent_title=title)
                matches.append(m)
                results += files(m, f"{stem}.S{season:02d}E{episode:02d}")
    for title, (year, *_) in FILMS.items():
        if title in query:
            m = match("lantern", title, "movie", year)
            matches.append(m)
            results += files(m, "Paper.Lanterns.2019")
    return ProviderSearchCatalog(matches=matches, results=results)


build_works = SubtitleSearchAggregator._build_works


def posters(self, *args):
    return [replace(w, poster_url=POSTERS.get(w.title)) for w in build_works(self, *args)]


async def download(self, result):
    await asyncio.sleep(0.2)
    path = Path(tempfile.mkdtemp()) / result.file_name
    line = "刚才还在桌上。" if result.language == "zh" else "It was on the table a minute ago."
    path.write_text(
        "\n".join(f"{i+1}\n00:00:{i*3+1:02d},000 --> 00:00:{i*3+3:02d},000\n{line} {i}\n" for i in range(12)),
        encoding="utf-8",
    )
    return path


async def run_nothing(self, runtime, config):
    await asyncio.sleep(3600)


C = "meocosub2.overlay.controller"
for target, value in {
    f"{C}.prepare_session_translation": AsyncMock(return_value=""),
    f"{C}.restore_session_translation": AsyncMock(return_value=""),
    f"{C}.prepare_ocr": AsyncMock(return_value=OcrResolution("en-US", "en-US")),
    f"{C}.GuiController._run_sync_loop": run_nothing,
    f"{C}.engine.status": lambda: engine.EngineStatus("ready", ""),
    f"{C}.engine.ensure_ready": AsyncMock(),
}.items():
    patch(target, value).start()
patch.object(SubdlProvider, "search_catalog", catalog).start()
patch.object(SubdlProvider, "download", download).start()
patch.object(SubtitleSearchAggregator, "_build_works", posters).start()


def server_for(folder, port=8765, language="zh-CN"):
    config = AppConfig(subdl_api_key="k", opensubtitles_enabled=False, assrt_enabled=False,
                       capture_region=[0, 0, 900, 120], ui_language=language,
                       source_language="en", target_language="zh", overlay_port=port)
    return OverlayServer(config, Path(folder) / "config.toml", access_token=TOKEN)


async def watch(server, title, season=None, episode=None):
    c = server.controller
    found = await c.search(SearchRequest(title, "en", "zh"))
    work = found["works"][0]
    match_id = work["primaryMatchId"]
    if season:
        match_id = (await c.hydrate_episode(work_id=work["id"], title=work["title"], season=season, episode=episode))["matchId"]
    pick = lambda lang: next(r["resultId"] for r in c.state_snapshot()["search_results"] if r["matchId"] == match_id and r["language"] == lang)
    await c.prepare_session("subtitle_pair", match_id, pick("en"), pick("zh"))
    await c.start_session()
    await c.stop_session()


CURSOR = """addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  c.innerHTML = "<svg width='26' height='26' viewBox='0 0 24 24'><path d='M4 2l15 12-7 1-4 6z' fill='#fff' stroke='#111' stroke-width='1.4'/></svg>";
  c.style.cssText = 'position:fixed;left:0;top:0;z-index:99999;pointer-events:none;transition:transform .05s linear';
  document.body.append(c);
  addEventListener('mousemove', e => c.style.transform = `translate(${e.clientX-4}px,${e.clientY-2}px)`, true);
  addEventListener('mousedown', () => c.style.filter = 'drop-shadow(0 0 7px #f2c78f)', true);
  addEventListener('mouseup', () => setTimeout(() => c.style.filter = '', 220), true);
});"""


@contextmanager
def studio(browser, server, name=None, size=(1180, 820)):
    web = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
    threading.Thread(target=web.run, daemon=True).start()
    while not web.started:
        time.sleep(0.05)
    port = web.servers[0].sockets[0].getsockname()[1]
    server._allowed_origins.add(f"http://127.0.0.1:{port}")
    view = {"width": size[0], "height": size[1]}
    options = {"record_video_dir": str(out / "raw"), "record_video_size": view} if name else {}
    context = browser.new_context(viewport=view, locale="zh-CN", **options)
    opened = time.monotonic()
    page = context.new_page()
    page.set_default_timeout(15000)
    if name:
        page.add_init_script(CURSOR)
    page.goto(f"http://127.0.0.1:{port}/?token={TOKEN}", wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    page.mouse.move(900, 700)
    page.wait_for_timeout(400)
    begin = time.monotonic() - opened
    try:
        yield page
    finally:
        end = time.monotonic() - opened
        context.close()
        if name:
            page.video.save_as(out / f"{name}.webm")
            (out / f"{name}.txt").write_text(f"{begin:.2f} {end:.2f}")
        web.should_exit = True


def click(page, locator):
    locator.wait_for()
    box = locator.bounding_box()
    page.mouse.move(box["x"] + min(box["width"] / 2, 160), box["y"] + box["height"] / 2, steps=22)
    page.wait_for_timeout(250)
    page.mouse.down()
    page.wait_for_timeout(70)
    page.mouse.up()


def button(page, text):
    return page.get_by_role("button", name=re.compile(text)).first


def pick_files(page):
    click(page, button(page, r"WEB-DL\.1080p\.en"))
    click(page, button(page, r"WEB-DL\.1080p\.chs"))
    expect(button(page, "开始识别并同步")).to_be_enabled()


folder = tempfile.mkdtemp()
seen = server_for(folder)

async def past():
    await watch(seen, "雨季列车", 1, 3)
    await watch(seen, "纸灯笼")
    await watch(seen, "北岸来信", 1, 6)
    await watch(seen, "港湾灯火", 1, 2)

asyncio.run(past())


with sync_playwright() as p:
    browser = p.chromium.launch()
    # The next evening: open the app, go to the next episode.
    with studio(browser, server_for(folder), f"{mode}-next") as page:
        page.screenshot(path=out / f"{mode}-home.png")
        if mode == "before":
            box = page.locator('input[data-palette="true"]')
            click(page, box)
            page.keyboard.type("港湾灯火", delay=170)
            page.keyboard.press("Enter")
            click(page, page.locator(".work-row").first)
            click(page, button(page, "第 1 季"))
            page.wait_for_timeout(500)
            click(page, button(page, "S01E03"))
        else:
            click(page, button(page, "下一集 S01E03"))
        expect(page.get_by_text("Harbor.Lights.S01E03.WEB-DL.1080p.en.srt")).to_be_visible()
        page.wait_for_timeout(1800)

    # The same episode again.
    with studio(browser, server_for(folder), f"{mode}-again") as page:
        if mode == "before":
            box = page.locator('input[data-palette="true"]')
            click(page, box)
            page.keyboard.type("港湾灯火", delay=170)
            page.keyboard.press("Enter")
            click(page, page.locator(".work-row").first)
            click(page, button(page, "第 1 季"))
            page.wait_for_timeout(500)
            click(page, button(page, "S01E02"))
            pick_files(page)
        else:
            click(page, page.locator(".watched-title").first)
            expect(button(page, "开始识别并同步")).to_be_enabled()
        page.wait_for_timeout(1800)

    if mode == "after":
        with studio(browser, server_for(folder)) as page:
            page.locator(".watched-row").nth(1).hover()
            page.screenshot(path=out / "after-hover.png")
            click(page, button(page, "下一集 S01E04"))
            page.wait_for_timeout(500)
            page.screenshot(path=out / "after-opening.png")
            page.get_by_text("用识别|识别屏幕").first.wait_for() if False else page.wait_for_timeout(3500)
            page.screenshot(path=out / "after-no-subtitles.png")
            click(page, page.get_by_role("button", name=re.compile(r"^影视")).first)
            page.wait_for_timeout(400)
            page.screenshot(path=out / "after-results.png")
            click(page, button(page, "^最近看过$"))
            page.wait_for_timeout(400)
            page.screenshot(path=out / "after-over-results.png")
        with studio(browser, server_for(folder), size=(640, 760)) as page:
            page.screenshot(path=out / "after-narrow.png")
        with studio(browser, server_for(folder, language="en")) as page:
            page.keyboard.press("ArrowDown")
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(200)
            page.screenshot(path=out / "after-en-keyboard.png")

    # Straight on after stopping.
    with studio(browser, server_for(tempfile.mkdtemp()), f"{mode}-stop") as page:
        page.locator('input[data-palette="true"]').fill("港湾灯火")
        page.keyboard.press("Enter")
        page.locator(".work-row").first.click()
        button(page, "第 1 季").click()
        page.wait_for_timeout(500)
        button(page, "S01E02").click()
        pick_files(page)
        button(page, "开始识别并同步").click()
        page.get_by_role("button", name="停止同步").press("Enter")
        expect(button(page, "开始识别并同步")).to_be_enabled()
        page.wait_for_timeout(700)
        (out / f"{mode}-stop.from").write_text("cut")
        mark = time.monotonic()
        page.screenshot(path=out / f"{mode}-stopped.png")
        if mode == "before":
            click(page, page.get_by_role("button", name=re.compile(r"^影视")).first)
            page.wait_for_timeout(500)
            click(page, button(page, "S01E03"))
        else:
            click(page, button(page, "下一集 S01E03"))
        expect(page.get_by_text("Harbor.Lights.S01E03.WEB-DL.1080p.en.srt")).to_be_visible()
        page.wait_for_timeout(1500)
        (out / f"{mode}-stop.from").write_text(f"{time.monotonic() - mark:.2f}")
    browser.close()
