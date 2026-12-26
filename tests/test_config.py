import os
import subprocess
import sys
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from meocosub2.config import (
    MAX_SYNC_BIAS_MS,
    AppConfig,
    config_from_payload,
    config_to_payload,
    load_config,
    normalize_sync_bias_ms,
    overlay_style_payload,
    save_config,
)


def test_default_config() -> None:
    cfg = AppConfig()
    assert cfg.source_language == "en"
    assert cfg.target_language == "zh"
    assert cfg.capture_interval_ms == 250
    assert cfg.fuzzy_threshold == 65
    assert cfg.overlay_port == 8765


@pytest.mark.parametrize("settings,port", [("", 8766), ("[overlay]\nport = 9040", 9040)])
def test_store_uses_private_port_unless_configured(tmp_path, settings, port):
    path = tmp_path / "config.toml"
    if settings:
        path.write_text(settings)
    result = subprocess.check_output(
        [
            sys.executable,
            "-c",
            "import sys; from pathlib import Path; from meocosub2.config import load_config; "
            "print(load_config(Path(sys.argv[1])).overlay_port)",
            str(path),
        ],
        env={**os.environ, "MEOCOSUB2_DISTRIBUTION": "store"},
        text=True,
    )
    assert int(result) == port


@pytest.mark.parametrize("engine", ["auto", "windows", "ppOcrV6"])
def test_ocr_engine_roundtrips_disk_and_partial_api_config(tmp_path, engine):
    path = tmp_path / "config.toml"
    config = config_from_payload({"capture": {"ocrEngine": engine}})
    save_config(config, path)
    assert load_config(path).ocr_engine == engine
    assert config_to_payload(config)["capture"]["ocrEngine"] == engine
    assert config_from_payload({"debug": {"mode": True}}, config).ocr_engine == engine


def test_overlay_stays_out_of_screen_capture_until_the_viewer_wants_it_there(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[overlay]\nfont_size = 30\n")
    before = load_config(path)
    assert not before.overlay_in_screen_capture

    shown = config_from_payload({"overlay": {"showInScreenCapture": True}}, before)
    save_config(shown, path)
    assert load_config(path).overlay_in_screen_capture
    assert config_to_payload(shown)["overlay"]["showInScreenCapture"] is True
    # The live controls save the style on its own.
    styled = config_from_payload({"overlay": {"fontSize": 40}}, shown)
    assert styled.overlay_in_screen_capture
    assert "showInScreenCapture" not in overlay_style_payload(styled)


@pytest.mark.parametrize("engine", ["unknown", "", 1, None])
def test_invalid_ocr_engine_cannot_replace_existing_config(engine):
    config = AppConfig(ocr_engine="ppOcrV6")
    with pytest.raises(ValueError, match="OCR engine"):
        config_from_payload({"capture": {"ocrEngine": engine}}, config)
    assert config.ocr_engine == "ppOcrV6"


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    cfg = AppConfig(
        opensubtitles_enable_org_fallback=True,
        subdl_api_key="subdl-key",
        source_language="ja",
        target_language="en",
        overlay_font_size=32,
        overlay_theme="glass-cinematic",
        overlay_radius_px=34,
        overlay_shadow_strength=0.6,
    )
    config_file = tmp_path / "config.toml"
    save_config(cfg, config_file)
    loaded = load_config(config_file)
    assert loaded.opensubtitles_enable_org_fallback is True
    assert loaded.subdl_api_key == "subdl-key"
    assert loaded.source_language == "ja"
    assert loaded.target_language == "en"
    assert loaded.overlay_font_size == 32
    assert loaded.overlay_radius_px == 34
    assert loaded.overlay_shadow_strength == 0.6


def test_load_missing_file_returns_defaults(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "missing.toml")
    assert cfg.source_language == "en"


def test_save_creates_parent_dirs(tmp_path: Path) -> None:
    cfg = AppConfig()
    config_file = tmp_path / "sub" / "dir" / "config.toml"
    save_config(cfg, config_file)
    assert config_file.exists()


def test_load_invalid_toml_returns_defaults(tmp_path: Path) -> None:
    config_file = tmp_path / "bad.toml"
    config_file.write_text("[broken", encoding="utf-8")
    cfg = load_config(config_file)
    assert cfg == AppConfig()


def test_config_example_contains_all_sections() -> None:
    payload = tomllib.loads(Path("config.example.toml").read_text(encoding="utf-8"))
    assert set(payload) == {
        "subtitle_sources",
        "languages",
        "capture",
        "matching",
        "translation",
        "overlay",
        "debug",
        "ui",
    }
    assert set(payload["subtitle_sources"]) == {"opensubtitles", "subdl", "assrt"}
    assert "api_key" in payload["subtitle_sources"]["subdl"]


def test_config_to_payload_uses_nested_camel_case_sections() -> None:
    payload = config_to_payload(
        AppConfig(
            overlay_radius_px=36,
            capture_region=[1, 2, 3, 4],
            opensubtitles_enable_org_fallback=True,
            subdl_api_key="subdl-key",
            assrt_enabled=True,
            assrt_token="token",
        )
    )
    assert payload["capture"]["region"] == [1, 2, 3, 4]
    assert payload["capture"]["ocrLanguage"] == "en-US"
    assert payload["subtitleSources"]["opensubtitles"]["enableOrgFallback"] is True
    assert payload["subtitleSources"]["subdl"]["apiKey"] == "subdl-key"
    assert payload["subtitleSources"]["assrt"]["token"] == "token"
    assert payload["opensubtitles"]["enableOrgFallback"] is True
    assert payload["overlay"]["radiusPx"] == 36
    assert payload["overlay"]["theme"] == "glass-cinematic"


def test_config_from_payload_merges_with_fallback() -> None:
    payload = {
        "subtitleSources": {
            "opensubtitles": {"enableOrgFallback": "true"},
            "subdl": {"enabled": False, "apiKey": "subdl-key"},
            "assrt": {"enabled": True, "token": "abc"},
        },
        "languages": {"source": "x-local"},
        "overlay": {"fontSize": 40, "maxWidthVw": 72},
    }
    loaded = config_from_payload(
        payload, fallback=AppConfig(target_language="fr", overlay_blur_px=12)
    )
    assert loaded.opensubtitles_enable_org_fallback is True
    assert loaded.subdl_enabled is False
    assert loaded.subdl_api_key == "subdl-key"
    assert loaded.assrt_enabled is True
    assert loaded.assrt_token == "abc"
    assert loaded.source_language == "x-local"
    assert loaded.target_language == "fr"
    assert loaded.overlay_font_size == 40
    assert loaded.overlay_max_width_vw == 72
    assert loaded.overlay_blur_px == 12


def test_config_ocr_language_follows_source_language() -> None:
    loaded = config_from_payload({"languages": {"source": "zht"}}, fallback=AppConfig())
    assert loaded.ocr_language == "zh-TW"


def test_load_config_preserves_legacy_opensubtitles_section(tmp_path: Path) -> None:
    config_file = tmp_path / "legacy.toml"
    config_file.write_text(
        """
[opensubtitles]
enabled = true
api_key = "legacy-key"
enable_org_fallback = true

[languages]
source = "en"
target = "zht"
""".strip(),
        encoding="utf-8",
    )
    loaded = load_config(config_file)
    assert loaded.opensubtitles_enabled is True
    assert loaded.opensubtitles_api_key == "legacy-key"
    assert loaded.opensubtitles_enable_org_fallback is True


def test_the_legacy_capture_interval_is_moved_to_the_current_default(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[capture]\ninterval_ms = 1500\n", encoding="utf-8")
    assert load_config(path).capture_interval_ms == 250


def test_an_interval_the_user_chose_is_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[capture]\ninterval_ms = 800\n", encoding="utf-8")
    assert load_config(path).capture_interval_ms == 800


def test_a_timing_offset_survives_a_save_and_a_load(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    save_config(replace(AppConfig(), sync_bias_ms=-400), path)
    assert load_config(path).sync_bias_ms == -400


def test_a_timing_offset_is_held_to_what_the_live_controls_can_ask_for() -> None:
    # Every way in goes through the same normaliser, so a hand-edited config
    # cannot put the plate somewhere no button could reach.
    assert normalize_sync_bias_ms(9000) == MAX_SYNC_BIAS_MS
    assert normalize_sync_bias_ms(-9000) == -MAX_SYNC_BIAS_MS
    assert normalize_sync_bias_ms(240) == 200
    assert normalize_sync_bias_ms(140) == 100
    assert normalize_sync_bias_ms(-160) == -200
    assert normalize_sync_bias_ms("not a number", fallback=300) == 300


def test_a_config_save_that_touches_nothing_else_still_carries_the_offset() -> None:
    base = replace(AppConfig(), fuzzy_threshold=71)
    updated = config_from_payload({"sync": {"biasMs": 240}}, fallback=base)
    assert updated.sync_bias_ms == 200
    assert updated.fuzzy_threshold == 71


def test_the_interface_language_survives_a_save_and_a_load(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    save_config(config_from_payload({"ui": {"language": "zh-CN"}}), path)
    assert load_config(path).ui_language == "zh-CN"
    assert config_to_payload(load_config(path))["ui"] == {"language": "zh-CN"}


def test_the_interface_language_follows_the_system_by_default(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[ui]\nlanguage = "fr"\n', encoding="utf-8")
    assert AppConfig().ui_language == "system"
    assert load_config(path).ui_language == "system"
    assert config_from_payload({"ui": {"language": 3}}).ui_language == "system"


def test_a_save_that_omits_the_interface_language_keeps_it() -> None:
    chosen = AppConfig(ui_language="en")
    assert config_from_payload({"debug": {"mode": True}}, chosen).ui_language == "en"
