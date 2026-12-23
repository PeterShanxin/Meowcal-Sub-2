"""Stands in for GitHub (/origin) and the mirror (/mirror), with faults on request."""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

package = Path(sys.argv[1]).read_bytes()
signature = Path(sys.argv[1] + ".sig").read_text().strip()
log = open(sys.argv[2], "a", buffering=1)
SIZE = len(package)
SLOW_S = int(sys.argv[3])
state = {"mode": "healthy", "dropped": False}
entry = {"signature": signature, "url": "http://127.0.0.1:8099/origin/v9.9.9/setup.exe"}
manifest = json.dumps(
    {"version": "9.9.9", "platforms": {"windows-x86_64": entry, "windows-aarch64": entry}}
).encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def say(self, status):
        log.write(
            f"{time.strftime('%H:%M:%S')} [{state['mode']}] {self.path} "
            f"range={self.headers.get('Range')} -> {status}\n"
        )

    def plain(self, status, body=b"", kind="text/plain"):
        self.say(status)
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        state["mode"] = self.path.strip("/")
        state["dropped"] = False
        self.plain(200)

    def file(self, body, etag, until, rate=None):
        header = self.headers.get("Range")
        offset = int(header[6:-1]) if header and self.headers.get("If-Range", etag) == etag else 0
        self.say(206 if offset else 200)
        self.send_response(206 if offset else 200)
        self.send_header("ETag", etag)
        self.send_header("Content-Length", str(len(body) - offset))
        if offset:
            self.send_header("Content-Range", f"bytes {offset}-{len(body) - 1}/{len(body)}")
        self.end_headers()
        step = 1 << 16
        for start in range(offset, until, step):
            chunk = body[start : min(start + step, until)]
            self.wfile.write(chunk)
            if rate:
                time.sleep(len(chunk) / rate)
        log.write(f"         sent {offset}..{max(until, offset)} of {len(body)}\n")

    def do_GET(self):
        mode, side = state["mode"], self.path.split("/")[1]
        try:
            if self.path.endswith("latest.json"):
                if mode == "mirror":
                    return self.plain(200, manifest) if side == "mirror" else self.plain(503)
                return self.plain(200, manifest) if side == "origin" else self.plain(404)
            if side == "mirror":
                if mode != "mirror":
                    return self.plain(404)
                until = SIZE if state["dropped"] else SIZE * 3 // 10
                state["dropped"] = True
                return self.file(package, '"m"', until, SIZE / SLOW_S)
            if mode == "corrupt":
                return self.file(bytes(SIZE), '"bad"', SIZE)
            if mode == "cut":
                if self.headers.get("Range"):
                    return self.plain(503)
                return self.file(package, '"p"', SIZE * 4 // 10)
            if mode == "mirror":
                return self.plain(503)
            return self.file(package, '"p"', SIZE)
        except OSError as error:
            log.write(f"         client left: {error}\n")


ThreadingHTTPServer(("127.0.0.1", 8099), Handler).serve_forever()
