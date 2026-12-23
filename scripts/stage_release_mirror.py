"""Lay out the files that the download mirror serves for one published release.

The app tries `https://dl.shanxin.dev/meowcal-sub-2/` when GitHub or Hugging Face
cannot deliver a file. The mirror holds byte-identical copies only:

    latest.json                 the release's own update manifest
    v<version>/<installer>      both signed installers
    engine/<file>               the subtitle matching files the app pins
"""

from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import replace
from pathlib import Path

from write_update_manifest import build_manifest

from meocosub2.engine.download import fetch_verified
from meocosub2.engine.manifest import load_manifest
from meocosub2.engine.paths import file_matches


def _checksums(release: Path) -> dict[str, str]:
    lines = (release / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    return {
        name.lstrip("*"): digest.lower() for digest, name in map(str.split, filter(None, lines))
    }


def stage_release(release: Path, version: str, output: Path) -> None:
    """Copy the update manifest and the installers it names, once they check out."""
    manifest = build_manifest(release, version, f"v{version}")
    published = json.loads((release / "latest.json").read_text(encoding="utf-8"))
    if published != manifest:
        raise ValueError("latest.json does not describe the installers in this release")
    checksums = _checksums(release)
    packages = output / f"v{version}"
    packages.mkdir(parents=True)
    for platform in manifest["platforms"].values():
        name = platform["url"].rsplit("/", 1)[1]
        installer = release / name
        if not file_matches(installer, installer.stat().st_size, checksums.get(name, "")):
            raise ValueError(f"{name} does not match SHA256SUMS.txt")
        shutil.copyfile(installer, packages / name)
    shutil.copyfile(release / "latest.json", output / "latest.json")


def stage_engine(output: Path) -> None:
    """Download the pinned matching files from their own hosts and verify them."""
    manifest = load_manifest()
    for artifact in (
        manifest.embedding.artifact,
        *(runtime.archive for runtime in manifest.runtimes),
    ):
        name = artifact.mirror_url.rsplit("/", 1)[1]
        origin = replace(artifact, mirror_url=None)
        fetch_verified(origin, output / "engine" / name, lambda _: None, lambda _: None)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True, help="downloaded release assets")
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    stage_release(args.release, args.version, args.output)
    stage_engine(args.output)
    for path in sorted(args.output.rglob("*")):
        if path.is_file():
            print(f"{path.stat().st_size:>12}  {path.relative_to(args.output).as_posix()}")


if __name__ == "__main__":
    main()
