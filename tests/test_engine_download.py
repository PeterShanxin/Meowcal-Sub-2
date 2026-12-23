"""Interrupted, slow, damaged and missing downloads, against a loopback server."""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from meocosub2.engine import download, install
from meocosub2.engine.manifest import Artifact, load_manifest

FILE = bytes(range(256)) * (8 * download.MIN_PROGRESS // 256)
HALF = len(FILE) // 2

Handler = BaseHTTPRequestHandler


class Host:
    """A loopback file host whose replies a test scripts per path."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, int | None]] = []
        self.replies: dict[str, Callable[[Handler, int], None]] = {}
        host = self

        class Handle(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                found = re.fullmatch(r"bytes=(\d+)-", self.headers.get("Range", ""))
                offset = int(found[1]) if found else None
                host.requests.append((self.path, offset))
                host.replies[self.path](self, offset or 0)

            def log_message(self, *_: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handle)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.server.server_port}{path}"


def send(
    handler: Handler,
    offset: int,
    *,
    until: int = len(FILE),
    body: bytes = FILE,
    pace_s: float = 0,
) -> None:
    """Announce the rest of the file and close the connection at `until`."""
    handler.send_response(206 if offset else 200)
    handler.send_header("Content-Length", str(len(body) - offset))
    if offset:
        handler.send_header("Content-Range", f"bytes {offset}-{len(body) - 1}/{len(body)}")
    handler.end_headers()
    step = max(1, (until - offset + 3) // 4)
    for start in range(offset, until, step):
        time.sleep(pace_s)
        handler.wfile.write(body[start : min(start + step, until)])
        handler.wfile.flush()


def fail(status: int) -> Callable[[Handler, int], None]:
    return lambda handler, _: handler.send_error(status)


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> Iterator[Host]:
    monkeypatch.setattr(download, "FIRST_RETRY_DELAY_S", 0.005)
    monkeypatch.setattr(download, "TIMEOUT", httpx.Timeout(0.4))
    started = Host()
    yield started
    started.server.shutdown()
    started.server.server_close()


def fetch(host: Host, target: Path, *, mirror: bool = True) -> list[str]:
    artifact = Artifact(
        file_name=target.name,
        url=host.url("/origin"),
        size_bytes=len(FILE),
        sha256=hashlib.sha256(FILE).hexdigest(),
        mirror_url=host.url("/mirror") if mirror else None,
    )
    messages: list[str] = []
    install._download(
        artifact, target, "subtitle matching model", lambda text, _: messages.append(text), 0, 100
    )
    return messages


def leftovers(target: Path) -> list[str]:
    return sorted(path.name for path in target.parent.iterdir() if path != target)


def test_a_dropped_connection_continues_from_the_last_byte(host: Host, tmp_path: Path) -> None:
    host.replies["/origin"] = lambda handler, offset: send(
        handler, offset, until=len(FILE) if offset else HALF
    )
    target = tmp_path / "model.gguf"
    messages = fetch(host, target)
    assert target.read_bytes() == FILE
    assert host.requests == [("/origin", None), ("/origin", HALF)]
    assert "Subtitle matching model download reconnecting." in messages
    assert messages[-1] == "Subtitle matching model: 100%"
    assert leftovers(target) == []


def test_a_slow_download_outlasts_the_read_timeout(host: Host, tmp_path: Path) -> None:
    host.replies["/origin"] = lambda handler, offset: send(handler, offset, pace_s=0.2)
    target = tmp_path / "model.gguf"
    fetch(host, target)
    assert target.read_bytes() == FILE
    assert host.requests == [("/origin", None)]


def test_a_later_run_continues_the_partial_file(host: Host, tmp_path: Path) -> None:
    host.replies["/origin"] = lambda handler, offset: (
        fail(503)(handler, offset) if offset else send(handler, offset, until=HALF)
    )
    host.replies["/mirror"] = fail(404)
    target = tmp_path / "model.gguf"
    with pytest.raises(install.EngineInstallError, match="failed: HTTP 503"):
        fetch(host, target)
    assert not target.exists()
    assert leftovers(target) == ["model.gguf.part"]

    host.requests.clear()
    host.replies["/origin"] = lambda handler, offset: send(handler, offset)
    fetch(host, target)
    assert target.read_bytes() == FILE
    assert host.requests == [("/origin", HALF)]
    assert leftovers(target) == []


def test_an_unavailable_host_hands_over_to_the_mirror(host: Host, tmp_path: Path) -> None:
    host.replies["/origin"] = fail(503)
    host.replies["/mirror"] = lambda handler, offset: send(handler, offset)
    target = tmp_path / "model.gguf"
    messages = fetch(host, target)
    assert target.read_bytes() == FILE
    assert host.requests == [("/origin", None), ("/mirror", None)]
    assert messages[0] == "Subtitle matching model download trying another source."


def test_a_mirror_without_the_file_leaves_the_host_to_recover(host: Host, tmp_path: Path) -> None:
    def origin(handler: Handler, offset: int) -> None:
        if host.requests.count(("/origin", None)) < 3:
            fail(503)(handler, offset)
        else:
            send(handler, offset)

    host.replies = {"/origin": origin, "/mirror": fail(404)}
    target = tmp_path / "model.gguf"
    fetch(host, target)
    assert target.read_bytes() == FILE
    assert host.requests.count(("/mirror", None)) == 1


def test_a_damaged_file_is_never_kept(host: Host, tmp_path: Path) -> None:
    damaged = bytes(len(FILE))
    host.replies = {
        "/origin": lambda handler, offset: send(handler, offset, body=damaged),
        "/mirror": fail(404),
    }
    target = tmp_path / "model.gguf"
    with pytest.raises(install.EngineInstallError, match="integrity check"):
        fetch(host, target)
    assert not target.exists()
    assert leftovers(target) == []

    host.replies["/mirror"] = lambda handler, offset: send(handler, offset)
    fetch(host, target)
    assert target.read_bytes() == FILE


@pytest.mark.parametrize("extra", [b"", b"more"])
def test_a_reply_that_does_not_continue_the_file_starts_over(
    host: Host, tmp_path: Path, extra: bytes
) -> None:
    other = FILE + b"other" + extra
    host.replies["/origin"] = lambda handler, offset: (
        send(handler, offset, body=other) if offset else send(handler, offset)
    )
    target = tmp_path / "model.gguf"
    (tmp_path / "model.gguf.part").write_bytes(FILE[:HALF])
    fetch(host, target, mirror=False)
    assert target.read_bytes() == FILE
    assert host.requests == [("/origin", HALF), ("/origin", None)]


def test_a_host_without_ranges_that_keeps_dropping_gives_up(host: Host, tmp_path: Path) -> None:
    host.replies["/origin"] = lambda handler, _: send(handler, 0, until=HALF)
    with pytest.raises(install.EngineInstallError, match="Downloading the subtitle matching model"):
        fetch(host, tmp_path / "model.gguf", mirror=False)
    assert len(host.requests) <= 1 + 2 * download.ATTEMPTS


def test_every_shipped_file_has_a_copy_on_the_mirror() -> None:
    manifest = load_manifest()
    for artifact in (
        manifest.embedding.artifact,
        *(runtime.archive for runtime in manifest.runtimes),
    ):
        assert (
            artifact.mirror_url == f"https://dl.shanxin.dev/meowcal-sub-2/engine/"
            f"{artifact.url.rsplit('/', 1)[1]}"
        )
