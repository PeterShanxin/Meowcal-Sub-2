"""Picture the update controls while an update downloads. argv: folder prefix."""
import json
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from meocosub2.config import AppConfig
from meocosub2.overlay.server import OverlayServer
from tests.conftest import TEST_TOKEN
from tests.studio_http import running_studio

out, name = Path(sys.argv[1]), sys.argv[2]
found = {"enabled": True, "currentVersion": "0.4.3", "availableVersion": "0.5.0", "storeUpdateAvailable": False, "portableUpdateVersion": None, "reason": None}
SHELL = """
window.heard = {};
window.__TAURI__ = {
  core: { invoke: (cmd, args) => cmd === 'check_app_update' ? Promise.resolve(args.automatic && !window.prompting ? null : FOUND)
    : cmd === 'install_app_update' ? new Promise(() => {}) : Promise.resolve(null) },
  event: { listen: async (event, handler) => { window.heard[event] = handler; return () => {}; } },
};
""".replace("FOUND", json.dumps(found))
WORDS = {
    "en-US": ("Open settings", "Settings", "Updates", "Check for updates", "Install update", "App update"),
    "zh-CN": ("打开设置", "设置", "更新", "检查更新", "安装更新", "应用更新"),
}

app = OverlayServer(AppConfig(), Path(tempfile.mkdtemp()) / "config.toml", access_token=TEST_TOKEN)
with running_studio(app) as url, sync_playwright() as pw:
    browser = pw.chromium.launch()
    for locale, (opener, settings, updates, checker, install, prompt) in WORDS.items():
        for prompting in (False, True):
            page = browser.new_page(viewport={"width": 1180, "height": 760}, locale=locale, device_scale_factor=2)
            page.add_init_script(f"window.prompting = {str(prompting).lower()};" + SHELL)
            page.goto(f"{url}/?token={TEST_TOKEN}")
            if prompting:
                area = page.get_by_role("complementary", name=prompt, exact=True)
            else:
                page.get_by_role("button", name=opener, exact=True).click()
                area = page.get_by_role("dialog", name=settings, exact=True)
                area.get_by_role("button", name=updates, exact=True).click()
                area.get_by_role("button", name=checker, exact=True).click()
            area.get_by_role("button", name=install, exact=True).click()
            page.wait_for_timeout(400)
            page.evaluate("window.heard['update-progress']?.({ payload: 43 })")
            page.wait_for_timeout(300)
            area.screenshot(path=out / f"{name}-{'prompt' if prompting else 'settings'}-{locale[:2]}.png")
            page.close()
    browser.close()
