"""The live controls' panels, in the page the shell clips."""

import json
import math
import re
from contextlib import contextmanager
from unittest.mock import AsyncMock
from urllib.parse import urljoin

import pytest
from playwright.sync_api import expect

from meocosub2.config import load_config
from meocosub2.errors import TranslationError
from tests.conftest import TEST_TOKEN
from tests.test_studio_browser import _prepared_server, _studio, no_engine  # noqa: F401

SHELL = """window.calls = [];
window.__TAURI__ = {
  core: { invoke: async (command, args) => { window.calls.push([command, args]); return null; } },
  event: { listen: async (name, handler) => {
    if (name === "live-controls-view") window.view = handler;
    return () => {};
  } },
};"""
OPEN = "window.view({ payload: { view: 'controls', leftCss: 0, upward: %s, panelCss: %s } })"


@contextmanager
def _live(tmp_path, language="en", upward=False, room=236, size="default"):
    server = _prepared_server(tmp_path)
    server.controller._state.status = "running"
    server.controller.config.ui_language = language
    with _studio(server, 620, 44 + room) as page:
        page.add_init_script(SHELL)
        page.add_init_script(f"localStorage.setItem('meocosub2.fontScale', '{size}')")
        page.goto(
            urljoin(page.url, f"/?token={TEST_TOKEN}&desktopLaunch=1"), wait_until="networkidle"
        )
        page.wait_for_function("!!window.view")
        page.evaluate(OPEN % (json.dumps(upward), room))
        yield server, page


def _plate(page):
    plate = page.context.browser.new_context(locale="en-US").new_page()
    plate.goto(urljoin(page.url, f"/overlay?token={TEST_TOKEN}"), wait_until="networkidle")
    return plate


def _panel_height(page) -> float:
    heights = [
        args["heightCss"]
        for name, args in page.evaluate("window.calls")
        if name == "set_live_panel"
    ]
    return heights[-1]


@pytest.mark.parametrize("language", ["en", "zh-CN"])
@pytest.mark.parametrize("upward", [False, True])
def test_a_panel_opens_next_to_the_controls_and_shows_whole(tmp_path, language, upward):
    with _live(tmp_path, language, upward) as (_, page):
        bar = page.locator(".live-controls")
        before = bar.bounding_box()
        for index, height in enumerate([128, 236]):
            button = page.locator(".live-controls button[aria-expanded]").nth(index)
            button.click()
            expect(button).to_have_attribute("aria-expanded", "true")
            page.wait_for_timeout(50)
            assert _panel_height(page) == height
            panel = page.locator(".live-panel")
            box = panel.bounding_box()
            assert box["height"] == height
            assert box["y"] == (before["y"] - height if upward else before["y"] + 44)
            assert panel.evaluate("el => el.scrollHeight <= el.clientHeight")
            assert panel.evaluate(
                "el => [...el.querySelectorAll('span, legend')].every(e => e.scrollWidth <= e.clientWidth + 1 || getComputedStyle(e).display === 'inline')"
            )
            assert bar.bounding_box() == before


@pytest.mark.parametrize("upward", [False, True])
@pytest.mark.parametrize(
    ("size", "zoom"), [("compact", 0.88), ("comfortable", 1.12), ("large", 1.25)]
)
def test_the_controls_stay_where_the_shell_cuts_them_out(tmp_path, size, zoom, upward):
    with _live(tmp_path, upward=upward, size=size) as (_, page):
        expect(page.locator(".live-island")).to_have_attribute("data-upward", json.dumps(upward))
        bar = {"x": 0, "y": 236 if upward else 0, "width": 620, "height": 44}
        assert page.locator(".live-controls").bounding_box() == bar
        stop = page.get_by_role("button", name="Stop sync").bounding_box()
        assert stop["x"] + stop["width"] <= 620

        status = page.locator(".live-controls-pill").bounding_box()
        asked = [args for name, args in page.evaluate("window.calls") if args]
        assert {"statusWidthCss": math.ceil(status["width"])} in asked

        page.get_by_role("button", name="Style", exact=True).click()
        page.get_by_role("button", name="More settings").click()
        expect(page.get_by_role("dialog", name="Settings", exact=True)).to_be_visible()
        assert float(page.evaluate("getComputedStyle(document.documentElement).zoom")) == zoom


def test_a_panel_closes_when_the_viewer_goes_back_to_the_player(tmp_path):
    with _live(tmp_path) as (_, page):
        style = page.get_by_role("button", name="Style", exact=True)
        for leave in [
            lambda: page.keyboard.press("Escape"),
            lambda: page.evaluate("window.dispatchEvent(new Event('blur'))"),
            lambda: page.evaluate("window.view({ payload: { view: 'closed', leftCss: 0 } })"),
            lambda: style.click(),
        ]:
            style.click()
            expect(page.locator(".live-panel")).to_be_visible()
            leave()
            expect(page.locator(".live-panel")).to_have_count(0)
            assert _panel_height(page) == 0


def test_the_style_shows_on_the_plate_and_is_saved_where_a_drag_ends(tmp_path):
    with _live(tmp_path) as (server, page):
        plate = _plate(page)
        line = plate.locator("#line")
        expect(line).to_have_text("")
        page.get_by_role("button", name="Style", exact=True).click()
        expect(line).to_have_text("Subtitles look like this")

        page.get_by_role("slider", name="Text size").fill("40")
        expect(line).to_have_css("font-size", "40px")
        page.get_by_role("button", name="Yellow").click()
        page.get_by_role("button", name="Light", exact=True).click()
        expect(page.get_by_role("button", name="Brown")).to_have_attribute("aria-pressed", "true")
        expect(line).to_have_css("color", "rgb(94, 67, 0)")
        expect(plate.locator("#plate")).to_have_css("background-color", "rgba(255, 255, 255, 0.75)")

        # Leaving at once still keeps what was chosen, and takes the sample away.
        page.keyboard.press("Escape")
        expect(line).to_have_text("")
        expect(line).to_have_css("font-size", "40px")
        saved = load_config(tmp_path / "config.toml")
        assert (saved.overlay_font_size, saved.overlay_text_color) == (40, "#5E4300")
        assert saved.overlay_bg_color == "rgba(255,255,255,0.75)"


def test_a_line_on_the_plate_is_not_replaced_by_the_sample(tmp_path):
    with _live(tmp_path) as (server, page):
        server.controller._state.last_subtitle = "Synthetic line"
        plate = _plate(page)
        page.get_by_role("button", name="Style", exact=True).click()
        page.get_by_role("slider", name="Text size").fill("40")
        expect(plate.locator("#line")).to_have_css("font-size", "40px")
        expect(plate.locator("#line")).to_have_text("Synthetic line")


def test_a_style_sent_during_a_drag_does_not_keep_a_line_that_ended(tmp_path):
    with _studio(_prepared_server(tmp_path), 900, 500) as page:
        page.add_init_script(
            """window.__TAURI__ = { event: { listen: async (name, handler) => {
              if (name === "plate-held") window.held = (payload) => handler({ payload });
            } } };"""
        )
        sent = []
        page.route_web_socket("**/ws/app*", sent.append)
        page.goto(urljoin(page.url, f"/overlay?token={TEST_TOKEN}"))
        plate, line = page.locator("#plate"), page.locator("#line")

        def say(text):
            sent[-1].send(json.dumps({"type": "subtitle", "text": text, "source": "matched"}))

        say("Synthetic line")
        expect(line).to_have_text("Synthetic line")
        page.evaluate("window.held(true)")
        say("")
        # The Style panel closes as a drag begins, and then sends the style once more.
        sent[-1].send(json.dumps({"type": "style", "style": {"fontSize": 40}, "sample": False}))
        expect(line).to_have_css("font-size", "40px")
        expect(line).to_have_text("Synthetic line")
        page.evaluate("window.held(false)")
        expect(plate).to_have_class("plate is-empty")


def test_the_language_changes_on_the_controls(tmp_path):
    with _live(tmp_path) as (server, page):
        change = AsyncMock(
            side_effect=[
                TranslationError("Start a session before changing its language."),
                {"language": "fr", "targetFileId": None, "usesFile": False},
            ]
        )
        server.controller.change_target_language = change
        page.locator(".live-controls-language").click()
        page.get_by_role("searchbox").fill("french")
        french = page.locator(".live-languages-choices button").first
        french.click()
        note = page.locator(".live-panel-note")
        expect(note).to_have_text("Start a session before changing its language.")
        french.click()
        expect(note).to_have_text("French: translated by AI")
        expect(page.locator(".live-controls-language")).to_have_text("French")
        assert change.await_args.args == ("fr",)
        source = server.controller.config.source_language
        page.get_by_role("searchbox").fill(source)
        assert page.locator(".live-languages-choices button:disabled").count() == 1


def test_stopping_beside_the_video_leaves_the_studio_in_the_taskbar(tmp_path):
    with _live(tmp_path) as (_, page):
        page.get_by_role("button", name="Stop sync").click()
        page.wait_for_function("window.calls.some(([name]) => name === 'exit_live_mode')")
        calls = dict(page.evaluate("window.calls"))
        assert calls["exit_live_mode"] == {"quietly": True}


def test_more_settings_opens_the_studio(tmp_path):
    with _live(tmp_path) as (_, page):
        page.get_by_role("button", name="Style", exact=True).click()
        page.get_by_role("button", name="More settings").click()
        page.wait_for_function("window.calls.some(([name]) => name === 'exit_live_mode')")
        assert dict(page.evaluate("window.calls"))["exit_live_mode"] == {"quietly": False}


def test_settings_keep_the_languages_of_a_running_session(tmp_path):
    with _live(tmp_path) as (_, page):
        page.get_by_role("button", name="Style", exact=True).click()
        page.get_by_role("button", name="More settings").click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        dialog.get_by_role("button", name="Translation", exact=True).click()
        for side in ("Source", "Target"):
            picker = dialog.get_by_role("button", name=re.compile(f"^{side} language: "))
            expect(picker).to_be_disabled()
        expect(dialog.get_by_text("Stop sync to change languages here.")).to_have_count(1)
