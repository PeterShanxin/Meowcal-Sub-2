"""A textured picture that pans until the file named by PAUSE exists."""
import ctypes, os, sys, time, tkinter as tk
ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
from PIL import Image, ImageFilter, ImageTk
root = tk.Tk(); W, H = root.winfo_screenwidth(), root.winfo_screenheight(); root.title("Player"); root.overrideredirect(True); root.geometry(f"{W}x{H}+0+0")
c = tk.Canvas(root, width=W, height=H, bg="#22384f", highlightthickness=0); c.pack()
noise = Image.effect_noise((W // 30, H // 60), 80).resize((W * 2, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(4))
photo = ImageTk.PhotoImage(Image.merge("RGB", (noise.point(lambda v: v * .5 + 20), noise.point(lambda v: v * .6 + 30), noise.point(lambda v: v * .8 + 40))))
item = c.create_image(0, 0, image=photo, anchor="nw"); y = int(sys.argv[1])
c.create_text(W // 2, y, text="I waited for you at the old station all night.", font=("Arial", 24, "bold"), fill="white")
moved, last = 0.0, time.time()
def tick():
    global moved, last
    now = time.time()
    if not os.path.exists(os.environ["PAUSE"]): moved += now - last
    last = now; c.coords(item, -int(moved * 70) % W - W, 0); root.after(33, tick)
tick(); root.focus_force(); root.mainloop()
