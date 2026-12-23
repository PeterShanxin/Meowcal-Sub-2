"""Play burned-in lines from a JSON list over a moving picture, printing when each goes up."""
import json, sys, time, tkinter as tk
import ctypes; ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
lines = json.load(open(sys.argv[1], encoding="utf-8")); y = int(sys.argv[2]); ON, GAP = 2.2, 0.4
root = tk.Tk(); W, H = root.winfo_screenwidth(), root.winfo_screenheight(); root.title("Player"); root.overrideredirect(True); root.geometry(f"{W}x{H}+0+0")
c = tk.Canvas(root, width=W, height=H, bg="#22384f", highlightthickness=0); c.pack()
hills = [c.create_oval(0, 0, 1, 1, fill=f, outline="") for f in ("#35597f", "#3f6d5a", "#6b5a3c")]
text = [c.create_text(W // 2 + dx, y + dy, font=("Arial", 26, "bold"), fill="black") for dx, dy in ((-2, -2), (2, 2), (-2, 2), (2, -2))] + [c.create_text(W // 2, y, font=("Arial", 26, "bold"), fill="white")]
began, last = time.time() + 1.5, None
def tick():
    global last
    now = time.time()
    for i, h in enumerate(hills):
        x = (now * (90 + 65 * i) + 400 * i) % (W + 500) - 500; c.coords(h, x, 120 + 150 * i, x + 480, 340 + 150 * i)
    n, into = divmod(now - began, ON + GAP); n = int(n)
    line = lines[n] if now >= began and n < len(lines) and into < ON else ""
    if line != last:
        last = line
        for t in text: c.itemconfigure(t, text=line)
        if line: print(f"  {now - began:5.1f}s on screen: {line}", flush=True)
    root.after(33, tick)
tick(); root.focus_force(); root.mainloop()
