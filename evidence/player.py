import sys, time, tkinter as tk
import ctypes; ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
root = tk.Tk(); W, H = root.winfo_screenwidth(), root.winfo_screenheight(); root.title("Player")
import os; root.attributes("-topmost", bool(os.environ.get("TOPMOST"))); root.overrideredirect(True); root.geometry(f"{W}x{H}+0+0")
c = tk.Canvas(root, width=W, height=H, bg="#22384f", highlightthickness=0); c.pack()
c.create_rectangle(0, H * .55, W, H, fill="#2f4a3f", outline="")
hills = [c.create_oval(0, 0, 1, 1, fill=f, outline="") for f in ("#35597f", "#3f6d5a", "#6b5a3c")]
y = int(sys.argv[1])
for dx in (-2, 0, 2):
    for dy in (-2, 0, 2): c.create_text(W // 2 + dx, y + dy, text="I waited for you at the old station all night.", font=("Arial", 24, "bold"), fill="black")
c.create_text(W // 2, y, text="I waited for you at the old station all night.", font=("Arial", 24, "bold"), fill="white")
def tick():
    now = time.time()
    for i, h in enumerate(hills):
        if os.environ.get("STILL"): break
        x = (now * (30 + 25 * i) + 400 * i) % (W + 500) - 500; c.coords(h, x, 120 + 150 * i, x + 480, 340 + 150 * i)
    root.after(33, tick)
clicks = open(os.environ.get("CLICKS", os.devnull), "a", buffering=1)
c.bind("<Button-1>", lambda e: print(e.x_root, e.y_root, file=clicks)); c.bind("<MouseWheel>", lambda e: print("wheel", file=clicks))
tick(); root.focus_force(); root.mainloop()
