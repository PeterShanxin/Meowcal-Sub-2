"""Continue half-finished downloads from the real hosts, then a blocked host."""
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
from meocosub2.engine import download, install
from meocosub2.engine.manifest import load_manifest
from meocosub2.engine.paths import own_paths

manifest = load_manifest()
runtime = manifest.runtime_for_host()
paths = own_paths(manifest, runtime)
real = download.httpx.stream


def stream(method, url, **options):
    print("request", url.split("/")[2], options["headers"].get("Range"), flush=True)
    return real(method, url, **options)


download.httpx.stream = stream
for artifact, target in ((runtime.archive, paths.runtime_archive), (manifest.embedding.artifact, paths.embedding_model)):
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["curl", "-sSL", "-r", "0-5999999", "-o", f"{target}.part", artifact.url], check=True)
    print("left behind", Path(f"{target}.part").stat().st_size)
print("installed", install.install_embedding(paths, manifest, runtime, lambda text, _: None))
print("complete", paths.embedding_is_complete(manifest, runtime), [p.name for p in paths.root.rglob("*part*")])

blocked = replace(manifest.embedding.artifact, url="https://10.255.255.1/model.gguf")
began = time.time()
messages = []
try:
    install._download(blocked, Path(tempfile.mkdtemp()) / "model.gguf", "subtitle matching model", lambda text, _: messages.append(text), 0, 100)
except install.EngineInstallError as error:
    print(f"blocked host, no mirror copy yet: {error} after {time.time() - began:.0f} s; {messages[:2]}")
sys.exit(not paths.embedding_is_complete(manifest, runtime))
