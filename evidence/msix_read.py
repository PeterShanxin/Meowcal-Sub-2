import ctypes, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import probe_lib_min as L
from meocosub2 import windows_media as W
n = ctypes.c_uint32(256); b = ctypes.create_unicode_buffer(256)
rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(n), b)
with open(sys.argv[1], "w", encoding="utf-8") as f:
    print("package", rc, b.value, file=f)
    for h in L.windows(): print(W.read_media(h), file=f)
    try:
        from contextlib import ExitStack
        rt = W._runtime(); rt.RoInitialize(1)
        print("sessions", W._read_sessions(rt), file=f)
    except OSError as e: print("ERROR", e, file=f)
