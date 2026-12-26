"""Does a request fail when it goes out just as the backend closes an idle connection?"""

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

app = Path(sys.argv[1]) / "meowcal-sub-2-shell.exe"
until = time.time() + 60 * float(sys.argv[2])
subprocess.Popen([str(app)])
LOOP = """async ([idle]) => {
  const head = {'Content-Type': 'application/json', 'X-Meowcal-Token': window.__MEOWCAL__?.token || ''};
  await Promise.all([...Array(6)].map(() => fetch('/api/config', {headers: head}).then(r => r.text())));
  const from = performance.now();
  await new Promise(r => setTimeout(r, idle - 12));
  while (performance.now() - from < idle);
  return Promise.all([...Array(6)].map((_, i) => {
    const at = performance.now();
    return fetch('/api/overlay/style-preview', {method: 'POST', headers: head, body: JSON.stringify({overlay: {}, sample: false})})
      .then(r => [r.status, 0], e => [String(e), Math.round(performance.now() - at)]);
  }));
}"""
with sync_playwright() as pw:
    page = browser = None
    while page is None:
        try:
            urls = [t["url"] for t in json.load(urllib.request.urlopen("http://127.0.0.1:9333/json/list", timeout=5))]
            if any("desktopLaunch" in u for u in urls):
                browser = browser or pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
                for p in [p for c in browser.contexts for p in c.pages]:
                    p.wait_for_timeout(50)
                    if "desktopLaunch" in p.url and p.locator('input[data-palette="true"]').count():
                        page = p
        except OSError:
            pass
        time.sleep(0.5)
    tries, failed, n = {}, {}, 0
    while time.time() < until:
        idle = 5000 + (n % 21) - 8  # the backend closes a connection idle for 5 s
        n += 1
        for status, ms in page.evaluate(LOOP, [idle]):
            tries[idle] = tries.get(idle, 0) + 1
            if status != 200:
                failed[idle] = failed.get(idle, 0) + 1
                print("idle", idle, status, ms, "ms", flush=True)
    print("SUMMARY race", sum(tries.values()), "requests", sum(failed.values()), "failed", dict(sorted(failed.items())))
