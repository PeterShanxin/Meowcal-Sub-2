"""The matcher's runtime archive, taken from the Core that ships with the app.

Core embeds the llama.cpp archive its own translation runtime comes from, and the
matcher pins the same file. Reading it there spares a second download. Nothing in
the Core executable is run or trusted: the bytes must match the matcher's manifest.
"""

from __future__ import annotations

import hashlib
import mmap
from pathlib import Path

from meocosub2.engine.manifest import Artifact

_FIRST_ENTRY = b"PK\x03\x04"
_END_RECORD = b"PK\x05\x06"
_END_RECORD_BYTES = 22


def copy_bundled_archive(core: Path, archive: Artifact, destination: Path) -> bool:
    """Write the pinned archive to `destination`, or say that this Core has none."""
    with core.open("rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
        start = data.find(_FIRST_ENTRY)
        while start >= 0:
            end = start + archive.size_bytes
            # Every file in a ZIP has an entry header; only the archive's own ends here.
            if data.find(_END_RECORD, end - _END_RECORD_BYTES, end) >= 0:
                found = data[start:end]
                if hashlib.sha256(found).hexdigest() == archive.sha256:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    part = destination.with_name(destination.name + ".bundled.part")
                    part.write_bytes(found)
                    part.replace(destination)
                    return True
            start = data.find(_FIRST_ENTRY, start + 1)
    return False
