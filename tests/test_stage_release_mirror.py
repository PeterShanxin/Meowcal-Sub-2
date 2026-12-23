from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import stage_release_mirror  # noqa: E402
from write_update_manifest import build_manifest  # noqa: E402

INSTALLERS = [f"meowcal-sub-2-v0.5.0-windows-{arch}-setup.exe" for arch in ("x64", "arm64")]


@pytest.fixture
def release(tmp_path: Path) -> Path:
    folder = tmp_path / "release"
    folder.mkdir()
    checksums = []
    for name in INSTALLERS:
        (folder / name).write_bytes(name.encode())
        (folder / f"{name}.sig").write_text(f"signature of {name}\n", encoding="utf-8")
        checksums.append(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}\n")
    (folder / "SHA256SUMS.txt").write_text("".join(checksums), encoding="utf-8")
    manifest = build_manifest(folder, "0.5.0", "v0.5.0")
    (folder / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def test_the_mirror_holds_the_manifest_and_its_installers(release: Path, tmp_path: Path) -> None:
    output = tmp_path / "mirror"
    stage_release_mirror.stage_release(release, "0.5.0", output)
    staged = {path.relative_to(output).as_posix() for path in output.rglob("*") if path.is_file()}
    assert staged == {"latest.json", *(f"v0.5.0/{name}" for name in INSTALLERS)}
    assert (output / "latest.json").read_bytes() == (release / "latest.json").read_bytes()


def test_a_damaged_installer_is_not_staged(release: Path, tmp_path: Path) -> None:
    (release / INSTALLERS[1]).write_bytes(b"damaged")
    with pytest.raises(ValueError, match="does not match SHA256SUMS"):
        stage_release_mirror.stage_release(release, "0.5.0", tmp_path / "mirror")


def test_a_manifest_that_names_other_files_is_refused(release: Path, tmp_path: Path) -> None:
    manifest = json.loads((release / "latest.json").read_text(encoding="utf-8"))
    manifest["platforms"]["windows-x86_64"]["url"] = "https://example.invalid/setup.exe"
    (release / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="latest.json does not describe"):
        stage_release_mirror.stage_release(release, "0.5.0", tmp_path / "mirror")
