"""Interrupted, slow, damaged and missing downloads, against a loopback server."""

from __future__ import annotations

import asyncio
import hashlib
import io
import re
import threading
import time
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from meocosub2 import engine
from meocosub2.core_client import CoreClientError
from meocosub2.engine import download, install, repair
from meocosub2.engine.manifest import Artifact, Executable, load_manifest
from meocosub2.engine.paths import InstallPaths, own_paths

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


@pytest.mark.parametrize("delivered", [1000, HALF])
def test_the_remaining_time_counts_only_the_source_in_use(
    host: Host, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, delivered: int
) -> None:
    now = 0.0
    monkeypatch.setattr(install, "monotonic", lambda: now)

    def origin(handler: Handler, offset: int) -> None:
        if offset:
            return fail(503)(handler, offset)
        handler.send_response(200)
        handler.send_header("Content-Length", str(len(FILE)))
        handler.end_headers()
        handler.wfile.write(FILE[:500])
        time.sleep(0.05)
        handler.wfile.write(FILE[500:delivered])

    def mirror(handler: Handler, offset: int) -> None:
        nonlocal now
        now = 180.0  # The first source stalled until here.
        handler.send_response(200)
        handler.send_header("Content-Length", str(len(FILE)))
        handler.end_headers()
        for start in range(0, len(FILE), len(FILE) // 8):
            handler.wfile.write(FILE[start : start + len(FILE) // 8])
            time.sleep(0.05)
            now += 1.0

    host.replies = {"/origin": origin, "/mirror": mirror}
    messages = fetch(host, tmp_path / "model.gguf")
    remaining = [int(found[1]) for text in messages if (found := re.search(r"ETA: (\d+)s", text))]
    assert remaining and max(remaining) < 60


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


@pytest.fixture
def matcher(host: Host, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> InstallPaths:
    """A matcher whose runtime is on disk and whose model still has to be downloaded."""
    server = b"server"
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("server.exe", server)

    def pinned(name: str, data: bytes) -> Artifact:
        return Artifact(name, host.url(f"/{name}"), len(data), hashlib.sha256(data).hexdigest())

    manifest = load_manifest()
    runtime = replace(
        manifest.runtime_for_host(),
        archive=pinned("runtime.zip", packed.getvalue()),
        executable=Executable("server.exe", len(server), hashlib.sha256(server).hexdigest()),
        libraries=(),
    )
    embedding = replace(manifest.embedding, artifact=pinned("model.gguf", FILE))
    manifest = replace(manifest, runtimes=(runtime,), embedding=embedding)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(engine, "load_manifest", lambda: manifest)
    monkeypatch.setattr(repair, "load_manifest", lambda: manifest)
    monkeypatch.setattr(engine, "_embedding_install_lock", asyncio.Lock())
    monkeypatch.setattr(engine.embedding_runtime, "ensure_embedding_ready", AsyncMock())
    paths = own_paths(manifest, runtime)
    paths.runtime_archive.parent.mkdir(parents=True)
    paths.runtime_archive.write_bytes(packed.getvalue())
    return paths


async def session_mid_download(host: Host) -> asyncio.Task[str]:
    """A session whose model download has half the file and gets the rest over two seconds."""
    halfway = threading.Event()

    def reply(handler: Handler, offset: int) -> None:
        if offset:
            return send(handler, offset, pace_s=0.1)
        handler.send_response(200)
        handler.send_header("Content-Length", str(len(FILE)))
        handler.end_headers()
        handler.wfile.write(FILE[:HALF])
        halfway.set()
        try:
            for start in range(HALF, len(FILE), HALF // 100):
                time.sleep(0.02)
                handler.wfile.write(FILE[start : start + HALF // 100])
        except OSError:
            pass  # The app has closed the connection.

    host.replies["/model.gguf"] = reply
    session = asyncio.create_task(engine.ensure_embedding_ready())
    assert await asyncio.to_thread(halfway.wait, 5)
    await asyncio.sleep(0.1)
    return session


@pytest.mark.parametrize("next_user", ["repair", "session"])
async def test_the_next_user_continues_the_download_of_a_stopped_session(
    host: Host, matcher: InstallPaths, next_user: str
) -> None:
    session = await session_mid_download(host)
    session.cancel()
    with pytest.raises(asyncio.CancelledError):
        await session
    if next_user == "repair":
        core = Mock(side_effect=CoreClientError("Not part of this test"))
        rows = await repair.check_components(
            core, engine._embedding_install_lock, False, True, engine._InstallJob()
        )
        assert rows["matching"] == {"state": "restored"}
    else:
        await engine.ensure_embedding_ready()
    assert matcher.embedding_model.read_bytes() == FILE
    (_, start), (_, resumed) = host.requests
    assert start is None and resumed is not None and resumed >= HALF


def test_quitting_stops_the_download_and_keeps_its_partial_file(
    host: Host, matcher: InstallPaths
) -> None:
    asyncio.run(session_mid_download(host))
    assert not matcher.embedding_model.exists()
    partial = matcher.embedding_model.with_name("model.gguf.part").read_bytes()
    assert len(partial) >= HALF and FILE.startswith(partial)
