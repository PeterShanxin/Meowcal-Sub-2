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
CUES = [(2.0, 5.5, "The train leaves at seven.")]
PAIRS = [
    ("I waited for you", "I waited for you at the old station.", 0.4),
    ("She opened the door", "She opened the door and said nothing.", 0.6),
    ("We could have gone", "We could have gone home before the rain.", 0.7),
    ("My brother told me", "My brother told me about your plan.", 0.8),
    ("The old man sold", "The old man sold his boat last winter.", 0.5),
    ("Nobody knows", "Nobody knows where the key is.", 0.6),
    ("He never forgot", "He never forgot the smell of the sea.", 0.7),
    ("Please tell them", "Please tell them that dinner is ready.", 0.8),
    ("I will find", "I will find a better way tomorrow.", 0.9),
]
at = 7.0
for half, full, gap in PAIRS:
    CUES += [(at, at + gap, half), (at + gap, at + gap + 3.2, full)]
    at += gap + 4.4
CUES.append((at, at + 3.5, "Then we should go now."))
if "hold" in sys.argv:  # one caption that stays
    CUES = [(0.5, 300.0, "I waited for you at the old station.")]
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
