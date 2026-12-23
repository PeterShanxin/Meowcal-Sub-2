import subprocess, sys, time
import serve, probe_lib_min as L
exe = L.find("edge"); serve.start(); base, _ = L.launcher("edge", exe)
subprocess.Popen(base + [L.url("a", "Harbour Lights")]); serve.wait_truth("a", lambda t: t["ready"] >= 3, 40)
serve.do("a", "await v.play()"); time.sleep(2)
r = subprocess.run(["pwsh", "-NoProfile", "-File", "evidence/msix.ps1"], capture_output=True, text=True); print(r.stdout, r.stderr)
L.kill(exe)
