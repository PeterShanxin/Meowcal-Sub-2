"""Show captions on a moving picture, one after another, and log when each appeared."""
import json, sys, time, tkinter as tk
from pathlib import Path
work, lines, lang = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), sys.argv[3]
SHOW, GAP = 2.4, 0.5
root = tk.Tk(); W, H = 1000, 400
root.overrideredirect(True); root.attributes("-topmost", True); root.geometry(f"{W}x{H}+0+0")
c = tk.Canvas(root, width=W, height=H, bg="#27405c", highlightthickness=0); c.pack()
hill = c.create_oval(0, 0, 1, 1, fill="#35597f", outline="")
font = ("Microsoft YaHei" if lang == "zh" else "Arial", 26, "bold")
start = time.time() + 3; shown = None; items = []
log = (work / "player.jsonl").open("w", encoding="utf-8")
def tick():
    global shown, items
    now = time.time(); x = (now * 40) % (W + 300) - 300; c.coords(hill, x, 40, x + 300, 200)
    i, r = divmod(now - start, SHOW + GAP); i = int(i)
    if i >= len(lines): (work / "finished").touch(); root.destroy(); return
    text = lines[i] if now >= start and r < SHOW else ""
    if text != shown:
        shown = text; [c.delete(k) for k in items]; items = []
        if text:
            for dx, dy, col in [(-2, 0, "black"), (2, 0, "black"), (0, -2, "black"), (0, 2, "black"), (0, 0, "white")]:
                items.append(c.create_text(W // 2 + dx, H - 70 + dy, text=text, font=font, fill=col))
            log.write(json.dumps({"t": now, "i": i, "text": text}, ensure_ascii=False) + "\n"); log.flush()
    root.after(33, tick)
tick(); root.mainloop()
