"""Pictures of the lists, Settings and the selector from the served pages, before or after."""
import sys, json, contextlib
from pathlib import Path
from unittest.mock import AsyncMock
which, repo, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(repo / "src"), str(repo)]
from urllib.parse import urljoin
import tests.test_studio_browser as T
from meocosub2 import engine
import meocosub2.overlay.controller as cm
cm.engine.status = lambda: engine.EngineStatus("ready", "Local translation is installed.")
cm.engine.ensure_ready = AsyncMock()
T.SubdlProvider.search_catalog = T._catalog
work = out / "w"; work.mkdir(exist_ok=True)
async def download(self, result):
    p = work / result.file_name; p.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8"); return p
T.SubdlProvider.download = download
def server():
    return T.OverlayServer(T.AppConfig(subdl_api_key="key", opensubtitles_enabled=False, capture_region=[0, 0, 9, 9], ui_language="zh-CN"), work / "config.toml", access_token=T.TEST_TOKEN)
with T._studio(server(), 1100, 760, "zh-CN") as page:
    T._search(page, "Harbor"); page.get_by_text("Harbor", exact=True).click(); page.wait_for_timeout(700)
    card = page.locator(".work-card").filter(has_text="Harbor"); card.locator(".work-nested [data-cursor-row]").first.click(); page.wait_for_timeout(500)
    card.locator(".work-nested").get_by_text("S01E01", exact=False).click(); page.wait_for_timeout(900)
    page.screenshot(path=out / "after-pick.png")
    s = page.locator('input[data-palette="true"]')
    page.get_by_role("button", name=T.re.compile("^片名|^标题|^Titles")).first.click() if page.get_by_role("button", name=T.re.compile("^片名|^标题|^Titles")).count() else None
    page.wait_for_timeout(500); page.screenshot(path=out / "episodes.png")
with T._studio(server(), 1100, 760, "zh-CN") as page:
    s = T._search(page, "Paper"); page.wait_for_timeout(500); page.screenshot(path=out / "titles.png")
    page.get_by_text("Paper Lanterns").click(); page.wait_for_timeout(300)
    page.get_by_text("Paper.Lanterns.2021.WEB-DL.1080p.en.srt").click(); page.wait_for_timeout(500); page.screenshot(path=out / "targets.png")
    s.press("Shift+Tab"); page.wait_for_timeout(400); page.screenshot(path=out / "sources.png")
    s.press("ArrowDown"); page.wait_for_timeout(300); page.screenshot(path=out / "sources-cursor.png")
    page.keyboard.press("Escape")
    page.locator("body").press(","); page.wait_for_timeout(900); page.screenshot(path=out / "settings.png")
STUB = "window.__TAURI__ = { core: { invoke: async () => null }, event: { listen: async () => () => {} } };"
with T._studio(server(), 1280, 720, "zh-CN") as page:
    page.add_init_script(STUB); page.goto(urljoin(page.url, "/static/selector.html"))
    for name, a, b in (("right", (1180, 560), (1262, 630)), ("top", (300, 8), (900, 90)), ("topright", (1180, 4), (1270, 60)), ("tall", (1000, 4), (1270, 716))):
        page.mouse.move(*a); page.mouse.down(); page.mouse.move(*b, steps=3); page.mouse.up(); page.wait_for_timeout(200)
        page.screenshot(path=out / f"selector-{name}.png")
        print(which, name, page.evaluate("(() => { const r = document.getElementById('selector-toolbar').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom].map(Math.round) })()"))
import shutil; shutil.rmtree(work, ignore_errors=True)
