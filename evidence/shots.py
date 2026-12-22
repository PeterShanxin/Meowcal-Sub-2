import os
from pathlib import Path

import pytest

from meocosub2 import engine
from tests.test_studio_browser import _studio, no_engine, search_server  # noqa: F401

CASES = {
    "size": ("Model: 42% (ETA: 1680s) [bytes:475730000]", 42),
    "bytes": ("CORE_INSTALL_BYTES: 16384", 42),
    "source": ("Model download trying another source.", 42),
}


@pytest.mark.parametrize("name", CASES)
def test_shot(search_server, monkeypatch, name):  # noqa: F811
    message, percent = CASES[name]
    monkeypatch.setattr(
        "meocosub2.overlay.controller.engine.status",
        lambda: engine.EngineStatus("installing", message, install_percent=percent),
    )
    out = Path(os.environ["SHOTS"])
    out.mkdir(parents=True, exist_ok=True)
    with _studio(search_server, 1280, 900, "zh-CN") as page:
        page.get_by_role("button", name="打开设置", exact=True).click()
        dialog = page.get_by_role("dialog", name="设置", exact=True)
        dialog.get_by_role("button", name="翻译", exact=True).click()
        page.wait_for_timeout(1500)
        dialog.screenshot(path=out / f"{name}.png")
