"""Shows the update progress bar in the running desktop app without any download.

The app must have been started with --remote-debugging-port=9333. Only the page's
own calls to the shell are replaced, so nothing is downloaded or installed; closing
the app undoes it. Usage: python progress-bar-check.py OUTPUT_FOLDER
"""
import base64
import json
import os
import socket
import struct
import sys
import time
import urllib.request
from pathlib import Path

PORT = 9333
UPDATE = {
    "enabled": True, "currentVersion": "0.5.0", "availableVersion": "0.5.1",
    "storeUpdateAvailable": False, "portableUpdateVersion": None, "reason": None,
}
STUB = """(() => {
  const shell = window.__TAURI__;
  const invoke = (command, args) => {
    if (command === "check_app_update") return Promise.resolve(args.automatic ? null : UPDATE);
    if (command === "install_app_update")
      return new Promise((_, reject) => { window.failInstall = reject; });
    return shell.core.invoke(command, args);
  };
  const listen = async (event, handler) => {
    if (event !== "update-progress") return shell.event.listen(event, handler);
    window.progress = (payload) => handler({ payload });
    return () => {};
  };
  window.__TAURI__ = { ...shell, core: { ...shell.core, invoke }, event: { ...shell.event, listen } };
  return window.__TAURI__.core.invoke === invoke && window.__TAURI__.event.listen === listen;
})()""".replace("UPDATE", json.dumps(UPDATE))


class Page:
    def __init__(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=5) as answer:
            pages = json.load(answer)
        self.next = 0
        for page in pages:
            if page["type"] != "page":
                continue
            self.connect(page["webSocketDebuggerUrl"])
            if self.run("!!document.querySelector('input[data-palette=\"true\"]')"):
                return
            self.link.close()
        raise SystemExit("FAIL the main window is not open")

    def connect(self, url):
        path = url.split(f":{PORT}", 1)[1]
        self.link = socket.create_connection(("127.0.0.1", PORT), timeout=20)
        key = base64.b64encode(os.urandom(16)).decode()
        self.link.sendall(
            f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode()
        )
        self.reader = self.link.makefile("rb")
        while self.reader.readline().strip():
            pass

    def call(self, method, **params):
        self.next += 1
        body = json.dumps({"id": self.next, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        size = len(body)
        head = b"\x81" + (bytes([0x80 | size]) if size < 126 else b"\xfe" + struct.pack(">H", size))
        self.link.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
        while True:
            text = b""
            while True:
                first, size = self.reader.read(2)
                if size == 126:
                    size = struct.unpack(">H", self.reader.read(2))[0]
                elif size == 127:
                    size = struct.unpack(">Q", self.reader.read(8))[0]
                text += self.reader.read(size)
                if first & 0x80:
                    break
            if first & 0x0F != 1 and first & 0x0F != 0:
                continue
            answer = json.loads(text)
            if answer.get("id") == self.next:
                return answer["result"]

    def run(self, script):
        answer = self.call("Runtime.evaluate", expression=script, awaitPromise=True, returnByValue=True)
        return answer["result"].get("value")

    def press(self, *names):
        script = """((names) => {
          const all = [...document.querySelectorAll("button")].filter((b) => b.offsetParent && !b.disabled);
          const hit = all.reverse().find((b) => names.includes(b.getAttribute("aria-label")) || names.includes(b.textContent.trim()));
          hit?.click();
          return !!hit;
        })""" + f"({json.dumps(names)})"
        for _ in range(20):
            if self.run(script):
                time.sleep(0.5)
                return
            time.sleep(0.5)
        raise SystemExit(f"FAIL no button {names}")

    def picture(self, name):
        time.sleep(0.4)
        data = self.call("Page.captureScreenshot", format="png")["data"]
        (OUT / name).write_bytes(base64.b64decode(data))


failed = []


def check(name, ok, detail=""):
    print("PASS" if ok else "FAIL", name, detail, flush=True)
    if not ok:
        failed.append(name)


BAR = """(() => { const b = document.querySelector("progress"); return b && {
  label: b.getAttribute("aria-label"), value: b.value, wide: b.offsetWidth, high: b.offsetHeight,
  text: b.parentElement.textContent }; })()"""
INSTALL = ("安装更新", "Install update")

OUT = Path(sys.argv[1])
page = Page()
check("the page can be driven without a download", page.run(STUB))
if failed:  # never press Install against the real updater
    raise SystemExit(1)
page.press("打开设置", "Open settings")
page.press("更新", "Updates")
page.press("检查更新", "Check for updates")
page.press(*INSTALL)
page.run("window.progress(43)")
bar = page.run(BAR)
check("settings show the bar at 43% in place of the buttons", bool(bar) and bar["value"] == 43 and "43%" in bar["text"] and bar["wide"] > 100, bar)
page.picture("bar-settings.png")
page.press("关闭设置", "Close settings")
bar = page.run(BAR)
check("the prompt keeps showing it after settings close", bool(bar) and bar["value"] == 43, bar)
page.picture("bar-prompt.png")
page.run("window.progress(100)")
bar = page.run(BAR)
check("a full bar says it is installing", bool(bar) and bar["label"] in ("正在安装…", "Installing…"), bar)
page.picture("bar-installing.png")
page.run("window.failInstall('Could not download the update. Check your connection, then try again to continue.')")
time.sleep(0.5)
check("a failure brings the buttons back", page.run("!document.querySelector('progress')"))
page.picture("bar-failed.png")
page.press("稍后", "Later")
raise SystemExit(bool(failed))
