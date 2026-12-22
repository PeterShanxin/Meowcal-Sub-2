"""The settings file survives interrupted writes, damage and locks."""

import os
from dataclasses import replace
from pathlib import Path

import pytest

from meocosub2 import config_store
from meocosub2.config import AppConfig, load_config, save_config
from meocosub2.config_store import SettingsSaveError, backup_path, damaged_path

KEYS = AppConfig(subdl_api_key="subdl-key", opensubtitles_api_key="os-key", assrt_token="token")


@pytest.fixture
def path(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(config_store, "_unread", {})
    monkeypatch.setattr(config_store, "RETRY_DELAY_S", 0)
    return tmp_path / "config.toml"


@pytest.fixture
def lock(monkeypatch):
    """Make chosen files unreadable, as a scanner holding them open does on Windows."""
    locked: set[Path] = set()
    read_bytes = Path.read_bytes

    def read(self):
        if self in locked:
            raise PermissionError(13, "in use")
        return read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", read)
    return locked


@pytest.mark.parametrize("step", ["fsync", "replace"])
def test_an_interrupted_save_keeps_the_previous_settings(path, monkeypatch, step) -> None:
    save_config(KEYS, path)

    def fail(*_args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(config_store.os, step, fail)
    with pytest.raises(SettingsSaveError, match="Could not save settings"):
        save_config(replace(KEYS, subdl_api_key="new"), path)
    monkeypatch.undo()
    assert load_config(path) == KEYS
    assert sorted(entry.name for entry in path.parent.iterdir()) == [
        "config.bak.toml",
        "config.toml",
    ]


@pytest.mark.parametrize(
    "damage",
    [b"", b"\0" * 512, b"[subtitle_sources.subdl]\napi_k", b"\xff\xfe\x00"],
    ids=["empty", "zeroed", "cut", "not text"],
)
def test_damaged_settings_come_back_from_the_backup(path, damage) -> None:
    save_config(KEYS, path)
    path.write_bytes(damage)

    assert load_config(path) == KEYS
    assert damaged_path(path).read_bytes() == damage
    # The recovery is on disk already and later saves work as usual.
    assert path.read_bytes() == backup_path(path).read_bytes()
    changed = replace(KEYS, target_language="ja")
    save_config(changed, path)
    assert load_config(path) == changed


def test_the_backup_follows_every_save_and_an_upgrade_creates_it(path) -> None:
    save_config(KEYS, path)
    backup_path(path).unlink()
    load_config(path)
    assert backup_path(path).read_bytes() == path.read_bytes()

    save_config(replace(KEYS, subdl_api_key=""), path)
    assert b"subdl-key" not in path.read_bytes() + backup_path(path).read_bytes()


def test_deleting_the_settings_file_still_resets_the_app(path) -> None:
    save_config(KEYS, path)
    path.unlink()
    assert load_config(path) == AppConfig()


def test_locked_settings_are_not_overwritten_with_the_backup(path, lock) -> None:
    save_config(KEYS, path)
    stale = backup_path(path).read_bytes()
    current = path.read_bytes().replace(b"subdl-key", b"newer-key")
    path.write_bytes(current)
    lock.add(path)
    assert load_config(path) == KEYS

    with pytest.raises(SettingsSaveError, match="Could not save"):
        save_config(replace(KEYS, target_language="ja"), path)
    lock.clear()
    with pytest.raises(SettingsSaveError, match="Restart the app"):
        save_config(replace(KEYS, target_language="ja"), path)
    assert path.read_bytes() == current
    assert backup_path(path).read_bytes() == stale

    assert load_config(path).subdl_api_key == "newer-key"
    save_config(AppConfig(), path)
    assert load_config(path) == AppConfig()


def test_a_locked_backup_is_kept_when_the_settings_are_damaged(path, lock) -> None:
    save_config(KEYS, path)
    path.write_bytes(b"")
    lock.add(backup_path(path))
    assert load_config(path) == AppConfig()

    lock.clear()
    with pytest.raises(SettingsSaveError, match="Restart the app"):
        save_config(AppConfig(), path)
    assert load_config(path) == KEYS


def test_a_backup_is_kept_when_both_files_were_locked_and_the_settings_are_damaged(
    path, lock
) -> None:
    save_config(KEYS, path)
    path.write_bytes(b"")
    lock.update({path, backup_path(path)})
    assert load_config(path) == AppConfig()

    lock.clear()
    with pytest.raises(SettingsSaveError, match="Restart the app"):
        save_config(AppConfig(), path)
    assert load_config(path) == KEYS


def test_saves_resume_once_the_locked_file_is_gone(path, lock) -> None:
    save_config(KEYS, path)
    lock.add(path)
    load_config(path)
    lock.clear()
    path.unlink()
    for language in ("ja", "en"):
        save_config(replace(KEYS, target_language=language), path)
    assert load_config(path).target_language == "en"


def test_a_brief_lock_is_waited_out(path, monkeypatch) -> None:
    save_config(KEYS, path)
    failures = [PermissionError(13, "in use")] * 2
    publish = os.replace

    def busy(source, target):
        if failures:
            raise failures.pop()
        publish(source, target)

    monkeypatch.setattr(config_store.os, "replace", busy)
    save_config(replace(KEYS, target_language="ja"), path)
    assert load_config(path).target_language == "ja"


def test_a_linked_settings_file_stays_a_link(path) -> None:
    target = path.parent / "elsewhere" / "settings.toml"
    target.parent.mkdir()
    target.write_text("[ui]\nlanguage = 'en'\n", encoding="utf-8")
    try:
        path.symlink_to(target)
    except OSError:
        pytest.skip("this account cannot create links")
    save_config(KEYS, path)
    assert path.is_symlink()
    assert load_config(target) == KEYS
