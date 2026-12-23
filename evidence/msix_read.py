import ctypes, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import probe_lib_min as L
from meocosub2 import windows_media as W
n = ctypes.c_uint32(256); b = ctypes.create_unicode_buffer(256)
rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(n), b)
with open(sys.argv[1], "w", encoding="utf-8") as f:
    print("package", rc, b.value, file=f)
    import time
    from contextlib import ExitStack
    rt = W._runtime(); rt.RoInitialize(1)
    for limit in (.2, 5, .2, .2):
        W.READ_DEADLINE_S = limit; t = time.perf_counter()
        try: r = W._read_sessions(rt)
        except OSError as e: r = repr(e)
        print(limit, round((time.perf_counter() - t) * 1000), "ms", r, file=f)
