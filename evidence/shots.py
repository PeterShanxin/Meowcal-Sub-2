"""Picture the settings: python evidence/shots.py before|after OUT"""
import sys, tempfile, threading, time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

import uvicorn
from playwright.sync_api import sync_playwright

import meocosub2
from pydantic import TypeAdapter
from meocosub2 import engine, language_catalog
from meocosub2.config import AppConfig
from meocosub2.overlay.server import OverlayServer

mode, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
print(mode, meocosub2.__file__)
language_catalog._catalog = language_catalog.LanguageCatalog(TypeAdapter(tuple[language_catalog.Language, ...]).validate_json(Path("tests/fixtures/core-languages.json").read_bytes()))
C = "meocosub2.overlay.controller"
patch(f"{C}.engine.status", lambda: engine.EngineStatus("ready", "Local translation is ready (NPU).")).start()
patch(f"{C}.engine.ensure_ready", AsyncMock()).start()
patch(f"{C}.GuiController.automatic_profile", AsyncMock(return_value={
    "componentId": "optional", "downloadBytes": 0, "canDownload": False, "offer": False,
    "canCalibrate": True, "selected": "npu"})).start()
SHELL = """window.__TAURI__ = { core: { invoke: async () => null }, event: { listen: async () => () => {} } };"""
CURSOR = """addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  c.innerHTML = "<svg width='26' height='26' viewBox='0 0 24 24'><path d='M4 2l15 12-7 1-4 6z' fill='#fff' stroke='#111' stroke-width='1.4'/></svg>";
  c.style.cssText = 'position:fixed;left:0;top:0;z-index:99999;pointer-events:none';
  document.body.append(c);
  addEventListener('mousemove', e => c.style.transform = `translate(${e.clientX-4}px,${e.clientY-2}px)`, true);
});"""
SECTIONS = {
    "before": {"zh-CN": ["外观", "字幕来源", "画面捕获", "字幕浮层样式", "翻译", "匹配", "调试"],
               "en": ["Appearance", "Subtitle sources", "Capture", "Overlay style", "Translation", "Matching", "Debug"]},
    "after": {"zh-CN": ["通用", "字幕来源", "翻译", "字幕样式", "检查与修复", "更新", "诊断"],
              "en": ["General", "Subtitle sources", "Translation", "Subtitle style", "Check & Repair", "Updates", "Diagnostics"]},
}[mode]


@contextmanager
def studio(browser, language, size=(1040, 800), film=None, **config):
    server = OverlayServer(
        AppConfig(subdl_api_key="demo-key-123456", opensubtitles_api_key="demo-key-123456", assrt_enabled=False, ui_language=language,
                  capture_region=[320, 860, 1280, 160], **config),
        Path(tempfile.mkdtemp()) / "config.toml", access_token="t")
    web = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
    threading.Thread(target=web.run, daemon=True).start()
    while not web.started:
        time.sleep(0.05)
    port = web.servers[0].sockets[0].getsockname()[1]
    server._allowed_origins.add(f"http://127.0.0.1:{port}")
    view = {"width": size[0], "height": size[1]}
    options = {"record_video_dir": str(out / "raw"), "record_video_size": view} if film else {"device_scale_factor": 1.5}
    context = browser.new_context(viewport=view, locale="zh-CN", color_scheme="dark", **options)
    opened = time.monotonic()
    page = context.new_page()
    page.set_default_timeout(15000)
    page.add_init_script(SHELL + (CURSOR if film else ""))
    page.goto(f"http://127.0.0.1:{port}/?token=t", wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    page.get_by_role("button", name="打开设置" if language == "zh-CN" else "Open settings", exact=True).click()
    page.wait_for_timeout(500)
    dialog = page.get_by_role("dialog")
    page.opened = opened
    try:
        yield page, dialog
    finally:
        end = time.monotonic() - opened
        context.close()
        if film:
            page.video.save_as(out / f"{film}.webm")
            (out / f"{film}.txt").write_text(f"{page.begin:.2f} {end:.2f}")
        web.should_exit = True


with sync_playwright() as p:
    browser = p.chromium.launch()
    for language in ("zh-CN", "en"):
        with studio(browser, language) as (page, dialog):
            for index, name in enumerate(SECTIONS[language]):
                dialog.get_by_role("button", name=name, exact=True).first.click()
                page.wait_for_timeout(350)
                page.screenshot(path=out / f"{mode}-{language}-{index}.png")
    if mode == "after":
        with studio(browser, "zh-CN", fuzzy_threshold=72, capture_interval_ms=400, source_language="x-local", ocr_language="sv-SE") as (page, dialog):
            dialog.get_by_role("button", name="翻译", exact=True).click()
            page.wait_for_timeout(350)
            page.screenshot(path=out / "after-tuned.png")
        with studio(browser, "zh-CN", size=(640, 760)) as (page, dialog):
            for index, name in enumerate(("翻译", "字幕样式", "通用")):
                dialog.get_by_role("button", name=name, exact=True).first.click()
                page.wait_for_timeout(350)
                page.screenshot(path=out / f"after-narrow-{index}.png")
        with studio(browser, "zh-CN", film="style") as (page, dialog):
            dialog.get_by_role("button", name="字幕样式", exact=True).click()
            page.mouse.move(800, 620)
            page.wait_for_timeout(700)
            page.begin = time.monotonic() - page.opened
            def drag(name, to):
                box = dialog.get_by_role("slider", name=name).bounding_box()
                low, high, now = dialog.get_by_role("slider", name=name).evaluate("e => [+e.min, +e.max, +e.value]")
                at = lambda v: box["x"] + 8 + (box["width"] - 16) * (v - low) / (high - low)
                y = box["y"] + box["height"] / 2
                page.mouse.move(at(now), y, steps=15); page.wait_for_timeout(200)
                page.mouse.down(); page.mouse.move(at(to), y, steps=28); page.wait_for_timeout(150); page.mouse.up()
                page.wait_for_timeout(500)
            def press(name):
                box = dialog.get_by_role("button", name=name, exact=True).first.bounding_box()
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=18)
                page.wait_for_timeout(200); page.mouse.down(); page.mouse.up(); page.wait_for_timeout(650)
            page.wait_for_timeout(500)
            drag("字号", 40)
            press("黄色")
            press("浅色")
            press("深色")
            drag("不透明度", 35)
            press("恢复默认样式")
            page.wait_for_timeout(900)
    browser.close()
