from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path

import pytest

from meocosub2.engine.bundled_runtime import copy_bundled_archive
from meocosub2.engine.manifest import Artifact


def a_zip(*names: str) -> bytes:
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        for name in names:
            archive.writestr(name, name.encode())
    return packed.getvalue()


RUNTIME = a_zip("server.exe", "server.dll")
PINNED = Artifact(
    "runtime.zip", "https://example.invalid", len(RUNTIME), hashlib.sha256(RUNTIME).hexdigest()
)


@pytest.mark.parametrize(
    "before", [b"MZ code", b"MZ" + a_zip("other.dll"), b"MZ" + RUNTIME.replace(b"dll", b"dlx")]
)
def test_the_pinned_archive_is_found_among_other_data(tmp_path: Path, before: bytes) -> None:
    core = tmp_path / "meowcal-core.exe"
    core.write_bytes(before + RUNTIME + b"more code PK\x03\x04")
    target = tmp_path / "engine" / "runtime.zip"
    assert copy_bundled_archive(core, PINNED, target)
    assert target.read_bytes() == RUNTIME


@pytest.mark.parametrize("carried", [b"", a_zip("server.exe"), RUNTIME[:-1]])
def test_a_core_with_another_archive_writes_nothing(tmp_path: Path, carried: bytes) -> None:
    core = tmp_path / "meowcal-core.exe"
    core.write_bytes(b"MZ code" + carried)
    target = tmp_path / "runtime.zip"
    assert not copy_bundled_archive(core, PINNED, target)
    assert not target.exists()
