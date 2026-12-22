"""Install the real model through Sub 2's engine module with a short time limit."""

import asyncio
import sys
import time

from meocosub2 import engine
from meocosub2.engine import progress

limit = float(sys.argv[1])
engine.INSTALL_TIMEOUT_S = limit
seen = []
start = time.monotonic()
report = progress.InstallJob.report


def recorded(self, message):
    report(self, message)
    seen.append((time.monotonic() - start, message, self.percent))


progress.InstallJob.report = recorded
print("module", engine.__file__, "limit", limit)
print("first status:", engine.status().phase)
start = time.monotonic()
engine.install_engine()
engine._install_job.thread.join()
took = time.monotonic() - start
raw = [m for _, m, _ in seen if m.startswith("CORE_INSTALL_BYTES")]
for at, message, percent in [r for r in seen if not r[1].startswith("CORE_INSTALL_BYTES")]:
    print(f"  {at:6.1f}s {percent:3d}% {message}")
print(f"took {took:.1f}s, raw byte reports shown to the studio: {len(raw)} {raw[:2]}")
print("error:", engine._install_job.error or "none")
status = engine.status()
print("status:", status.phase, status.message)
PROMPT = (
    "Translate the following segment into Simplified Chinese, without additional explanation."
    "\n\nThe train leaves at seven."
)


async def use():
    await engine.ensure_ready()
    answer = await engine.complete(
        {
            "messages": [{"role": "user", "content": PROMPT}],
            "temperature": 0,
            "max_tokens": 64,
        },
        60,
    )
    print("translation:", answer["choices"][0]["message"]["content"])
    with engine.setup_progress("Checking local files...", "op") as job:
        rows = await engine.check_repair(True, False, job)
    print("repair:", rows)
    assert rows["translation"]["state"] == "healthy", rows


if "use" in sys.argv:
    assert status.phase in {"idle", "ready"}, status
    assert took > limit, "the download finished inside the limit; this run proves nothing"
    assert not raw
    asyncio.run(use())
engine.shutdown()
