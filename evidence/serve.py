"""Local pages that play a clip and obey commands, with their DOM state as the truth."""
import json, queue, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

CLIP = (Path(__file__).parent / "clip.webm").read_bytes()
commands, truth, release = {}, {}, threading.Event()
PAGE = """<!doctype html><meta charset=utf-8><title>%(title)s</title>
<style>body{margin:0;background:#fff}video{width:800px;height:450px;display:block}</style>
%(body)s
<script>
const id=%(id)s, v=document.querySelector('video');
async function loop(){for(;;){try{const r=await fetch('/cmd?id='+id);const c=await r.text();
 if(c){let e='';try{await eval('(async()=>{'+c+'})()')}catch(x){e=String(x)};if(e)await fetch('/err?id='+id,{method:'POST',body:e})}}
 catch(x){await new Promise(r=>setTimeout(r,300))}}}
loop();
if(v)setInterval(()=>fetch('/truth?id='+id,{method:'POST',body:JSON.stringify({t:v.currentTime,paused:v.paused,ready:v.readyState,muted:v.muted,x:window.mozInnerScreenX??screenX+(outerWidth-innerWidth)/2,y:window.mozInnerScreenY??screenY+outerHeight-innerHeight,dpr:devicePixelRatio})}),100);
</script>"""

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def send(self, body, kind="text/html; charset=utf-8", code=200, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body)))
        for k, v in extra: self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if u.path == "/truth": truth[q["id"][0]] = json.loads(body) | {"at": time.monotonic()}
        else: print("PAGE ERROR", q["id"][0], body.decode(), flush=True)
        self.send(b"")
    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/page":
                src = q.get("src", "/clip.webm")
                body = (f'<iframe src="http://127.0.0.1:8099/page?id={q["id"]}-in&title=InnerFrame" allow="autoplay" width=1280 height=720 frameborder=0></iframe>'
                        if "frame" in q else f'<video src="{src}" preload=auto></video>')
                self.send((PAGE % dict(title=q["title"], id=json.dumps(q["id"]), body=body)).encode())
            elif u.path == "/cmd":
                try: c = commands.setdefault(q["id"], queue.Queue()).get(timeout=2)
                except queue.Empty: c = ""
                self.send(c.encode(), "text/plain")
            elif u.path in ("/clip.webm", "/stall.webm"):
                start, end = 0, len(CLIP) - 1
                r = self.headers.get("Range")
                if r:
                    a, b = r.split("=")[1].split("-"); start = int(a); end = int(b) if b else end
                self.send_response(206 if r else 200)
                self.send_header("Content-Type", "video/webm"); self.send_header("Accept-Ranges", "bytes")
                if r: self.send_header("Content-Range", f"bytes {start}-{end}/{len(CLIP)}")
                self.send_header("Content-Length", str(end - start + 1)); self.end_headers()
                stall = 700_000
                if u.path == "/stall.webm" and start < 3_000_000 and end >= stall:
                    if start < stall: self.wfile.write(CLIP[start:stall]); self.wfile.flush()
                    release.wait(60); start = max(start, stall)
                self.wfile.write(CLIP[start:end + 1])
            else: self.send(b"", code=404)
        except (ConnectionError, OSError): pass

def start():
    ThreadingHTTPServer.handle_error = lambda *a: None
    s = ThreadingHTTPServer(("0.0.0.0", 8099), H); s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()

def do(page, code): commands.setdefault(page, queue.Queue()).put(code)
def wait_truth(page, test, limit=12):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if page in truth and test(truth[page]): return truth[page]
        time.sleep(.1)
    print("TIMEOUT waiting on", page, truth.get(page), flush=True); return truth.get(page)
