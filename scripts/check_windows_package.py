"""Validate the architecture and required resources of a portable Windows package."""

from __future__ import annotations

import argparse
import struct
from pathlib import Path
from tempfile import TemporaryDirectory

# The word lists behind the name table, and the license texts they ship under.
NAME_DATA = (
    "zh-common.txt",
    "zh-place.txt",
    "en-common.txt",
    "LICENSE-jieba",
    "COPYRIGHT-scowl",
)


def pe_machine(path: Path) -> int:
    with path.open("rb") as handle:
        if handle.read(2) != b"MZ":
            raise ValueError(f"Not a Windows executable: {path.name}")
        handle.seek(0x3C)
        offset = struct.unpack("<I", handle.read(4))[0]
        handle.seek(offset)
        if handle.read(4) != b"PE\0\0":
            raise ValueError(f"Invalid PE header: {path.name}")
        return struct.unpack("<H", handle.read(2))[0]


def check_bytecode(site_packages: Path) -> None:
    """Every module needs the bytecode that spares each launch a compilation."""
    for source in site_packages.rglob("*.py"):
        compiled = source.parent / "__pycache__" / f"{source.stem}.cpython-314.pyc"
        # The second word holds the flags: 3 is a hash that Python checks against the source.
        if not compiled.is_file() or compiled.read_bytes()[4:8] != b"\x03\0\0\0":
            raise ValueError(
                f"Checked-hash bytecode is missing: {source.relative_to(site_packages).as_posix()}"
            )


def check_package(package: Path, architecture: str) -> None:
    expected = {"x64": 0x8664, "arm64": 0xAA64}[architecture]
    for relative in ("Meowcal Sub 2.exe", "backend/python.exe", "core/meowcal-core.exe"):
        if pe_machine(package / relative) != expected:
            raise ValueError(f"{relative} does not match {architecture}")
    for relative in (
        "LICENSE",
        "backend/LICENSE.txt",
        "backend/MEOWCAL-LICENSE",
        "backend/backend-requirements.txt",
        "backend/python314._pth",
        "backend/Lib/site-packages/meocosub2/overlay/static/index.html",
        *(f"backend/Lib/site-packages/meocosub2/names/data/{name}" for name in NAME_DATA),
        "core/meowcal-core.json",
        "core/LICENSE",
        "third-party-licenses/index.json",
    ):
        if not (package / relative).is_file():
            raise ValueError(f"Required package resource is missing: {relative}")
    if (package / "backend/Lib/site-packages/meocosub2/overlay/ui").exists():
        raise ValueError("Studio development files must not be distributed in the backend.")
    if list((package / "backend/Lib/site-packages").glob("*.dist-info/direct_url.json")):
        raise ValueError("Local wheel provenance must not expose build-machine paths.")
    for scripts_folder in ("bin", "Scripts"):
        if (package / "backend/Lib/site-packages" / scripts_folder).exists():
            raise ValueError("Unused console launchers must not expose build-machine paths.")
    check_bytecode(package / "backend/Lib/site-packages")


def check_matching_runtime(core: Path, architecture: str) -> None:
    """The matcher installs its runtime from Core; another llama.cpp build there means a download."""
    from meocosub2.engine.bundled_runtime import copy_bundled_archive
    from meocosub2.engine.manifest import load_manifest

    machine = {"x64": "x86_64", "arm64": "aarch64"}[architecture]
    runtime = next(item for item in load_manifest().runtimes if item.architecture == machine)
    with TemporaryDirectory() as folder:
        if not copy_bundled_archive(core, runtime.archive, Path(folder) / "runtime.zip"):
            raise ValueError(f"Meowcal Core does not carry {runtime.archive.file_name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("architecture", choices=("x64", "arm64"))
    args = parser.parse_args()
    check_package(args.package, args.architecture)
    check_matching_runtime(args.package / "core/meowcal-core.exe", args.architecture)
    print(f"Windows {args.architecture} package resources and PE architectures passed.")
