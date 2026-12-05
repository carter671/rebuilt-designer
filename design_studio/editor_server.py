"""Local live editor: edit the model, every view re-derives from it.

    .venv/bin/python -m design_studio.editor_server   ->  http://127.0.0.1:8765
Binds to 127.0.0.1 only. No accounts, no network calls (AI notes off unless DS_* keys are set).
"""
import base64, json, os, subprocess, tempfile, glob
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .derive import derive, drawing_pdf, sheet_list
from .quotes_pdf import client_text
from .model import ModelError

ROOT = os.path.join(os.path.dirname(__file__), "..")
BOOK = json.load(open(os.path.join(ROOT, "samples", "pricebook.example.json"), encoding="utf-8"))
BRAND = json.load(open(os.path.join(ROOT, "samples", "contractor.sample.json"), encoding="utf-8"))

PAGE = """<!doctype html><meta charset=utf-8><title>Rebuilt Designer - live editor</title>
<style>body{font:13px system-ui;margin:0;display:grid;grid-template-columns:380px 1fr 380px;height:100vh}
textarea{width:100%;height:78vh;font:12px monospace}#l,#r{padding:10px;overflow:auto;background:#f4f2ee}#m{overflow:auto;padding:10px}
img{width:100%;border:1px solid #ccc}table{border-collapse:collapse;width:100%}td{border-bottom:1px solid #ddd;padding:2px 4px}
.fail{color:#b4432f}.flag{color:#8a5a00}h3{margin:10px 0 4px}</style>
<div id=l><select id=s>%OPTS%</select> <select id=pg></select><textarea id=t></textarea><div id=err class=fail></div></div>
<div id=m><img id=img></div><div id=r></div>
<script>
const $=id=>document.getElementById(id);let timer;
async function load(){const r=await fetch('/sample/'+$('s').value);$('t').value=await r.text();go()}
async function go(){const r=await fetch('/derive?page='+($('pg').value||2),{method:'POST',body:$('t').value});const j=await r.json();
 if(j.error){$('err').textContent=j.error;return}$('err').textContent='';$('img').src='data:image/png;base64,'+j.png;
 if($('pg').options.length!=j.sheets.length){$('pg').innerHTML=j.sheets.map((s,i)=>`<option value=${i+1} ${i==1?'selected':''}>${s}</option>`).join('')}
 $('r').innerHTML=`<h3>Checks</h3>`+j.checks.map(c=>`<div class=${c.level}>${c.level.toUpperCase()}: ${c.text}</div>`).join('')+
 `<h3>Takeoff</h3><table>`+j.takeoff.map(t=>`<tr><td>${t.desc}<td>${t.qty}<td>${t.unit}`).join('')+`</table>`+
 `<h3>Internal (never sent)</h3>cost $${j.cost.toLocaleString()} · price $${j.price.toLocaleString()} · margin ${(j.margin*100).toFixed(1)}%`+
 `<h3>Client quote: ${j.status}</h3><pre style="white-space:pre-wrap">${j.client.join('\\n')}</pre><small>${j.ms.toFixed(0)} ms derive</small>`}
$('s').onchange=load;$('pg').onchange=go;$('t').oninput=()=>{clearTimeout(timer);timer=setTimeout(go,400)};load();
</script>"""

class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == "/":
            opts = "".join(f"<option>{os.path.basename(p)}</option>" for p in sorted(glob.glob(os.path.join(ROOT, "samples", "*.json"))) if "pricebook" not in p)
            return self._send(200, PAGE.replace("%OPTS%", opts), "text/html")
        if self.path.startswith("/sample/"):
            name = os.path.basename(self.path[8:])
            p = os.path.join(ROOT, "samples", name)
            if os.path.exists(p): return self._send(200, open(p, encoding="utf-8").read(), "application/json")
        self._send(404, "not found", "text/plain")
    def do_POST(self):
        try:
            page = int(self.path.split("page=")[-1]) if "page=" in self.path else 2
            d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            r = derive(d, BOOK, brand=BRAND)
            with tempfile.TemporaryDirectory() as td:
                pdf = os.path.join(td, "d.pdf"); drawing_pdf(r, pdf)
                n = min(page, len(sheet_list(r)))
                subprocess.run(["pdftoppm", "-png", "-r", "100", "-f", str(n), "-l", str(n), "-singlefile", pdf, os.path.join(td, "p")], check=True)
                png = base64.b64encode(open(os.path.join(td, "p.png"), "rb").read()).decode()
            out = {"png": png, "sheets": [f"{a} {b}" for a, b in sheet_list(r)], "checks": r["checks"], "takeoff": [t for t in r["takeoff"] if t["qty"] > 0],
                   "cost": r["iq"]["cost"], "price": r["iq"]["price"], "margin": r["iq"]["margin"], "status": r["cq"].status, "client": client_text(r), "ms": r["ms"]}
            self._send(200, json.dumps(out), "application/json")
        except (ModelError, ValueError, KeyError, TypeError) as e:
            self._send(200, json.dumps({"error": f"{type(e).__name__}: {e}"}), "application/json")
    def log_message(self, *a): pass

if __name__ == "__main__":
    os.environ.setdefault("DS_AI_OFF", "1")
    port = int(os.environ.get("DS_PORT", "8765"))
    print(f"live editor on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
