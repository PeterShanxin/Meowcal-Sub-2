"""A stand-in video player: moving picture, white outlined captions on a schedule."""

import json
import sys
import time
import tkinter as tk
from pathlib import Path

work = Path(sys.argv[1])
root = tk.Tk()
W, H = root.winfo_screenwidth(), root.winfo_screenheight()
root.overrideredirect(True)
root.geometry(f"{W}x{H}+0+0")
canvas = tk.Canvas(root, width=W, height=H, bg="#27405c", highlightthickness=0)
canvas.pack()
hills = [canvas.create_oval(0, 0, 1, 1, fill=c, outline="") for c in ("#35597f", "#3f6d5a", "#6b5a3c")]
# (start, end, text): the second and third captions appear in two steps.
CUES = [
    (2.0, 5.5, "The train leaves at seven."),
    (7.0, 7.6, "I waited for you"),
    (7.6, 11.5, "I waited for you at the old station."),
    (13.0, 14.6, "She opened the door"),
    (14.6, 18.5, "She opened the door and said nothing."),
    (20.0, 23.5, "Are you coming with us tonight?"),
    (25.0, 28.5, "Then we should go now."),
]
items = []
started = None
shown = object()
log = (work / "player.jsonl").open("a", encoding="utf-8")


def draw(text):
    global items
    for item in items:
        canvas.delete(item)
    items = []
    if not text:
        return
    font = ("Arial", 28, "bold")
    x, y = W // 2, H - 150
    for dx in (-2, 0, 2):
        for dy in (-2, 0, 2):
            if dx or dy:
                items.append(canvas.create_text(x + dx, y + dy, text=text, font=font, fill="black"))
    items.append(canvas.create_text(x, y, text=text, font=font, fill="white"))


def tick():
    global started, shown
    now = time.time()
    for i, hill in enumerate(hills):
        x = (now * (30 + 25 * i) + 400 * i) % (W + 500) - 500
        canvas.coords(hill, x, 80 + 130 * i, x + 480, 300 + 130 * i)
    if started is None and (work / "play").exists():
        started = now
    if (work / "quit").exists():
        root.destroy()
        return
    text = ""
    if started is not None:
        at = now - started
        text = next((t for a, b, t in CUES if a <= at < b), "")
        if at > CUES[-1][1] + 3:
            (work / "finished").touch()
    if text != shown:
        shown = text
        draw(text)
        for item in items:
            canvas.tag_raise(item)
        log.write(json.dumps({"t": time.time(), "caption": text}) + "\n")
        log.flush()
    root.after(33, tick)


tick()
root.mainloop()
