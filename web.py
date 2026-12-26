"""极简网页外壳：左侧 bot 列表 + 右侧聊天（OpenMausBot 布局）。标准库实现，零依赖。
运行：python web.py  打开 http://127.0.0.1:8765
"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from assistant import Assistant, BOTS

bots = {}
def get_bot(bid):
    if bid not in bots:
        bots[bid] = Assistant(bid)
    return bots[bid]

HTML = """<!doctype html><meta charset=utf-8><title>Mnemo 助理</title>
<style>body{font-family:sans-serif;display:flex;margin:0;height:100vh}
#side{width:200px;background:#1f2430;color:#fff;padding:16px}
.bot{padding:10px;border-radius:8px;cursor:pointer}.bot.on{background:#39415a}
#main{flex:1;display:flex;flex-direction:column}#log{flex:1;overflow:auto;padding:16px}
.me{text-align:right;color:#2456a6}input{flex:1;padding:10px}</style>
<div id=side><h3>我的 Bots</h3><div id=list></div></div>
<div id=main><div id=log></div><div style="display:flex"><input id=in placeholder="说点什么…"><button onclick=send()>发送</button></div></div>
<script>
let cur='xiaoman';
fetch('/bots').then(r=>r.json()).then(bs=>{list.innerHTML=Object.entries(bs).map(([k,v])=>
`<div class="bot ${k==cur?'on':''}" onclick="cur='${k}';document.querySelectorAll('.bot').forEach(e=>e.classList.remove('on'));this.classList.add('on')"><b>${v.name}</b><br><small>${v.role}</small></div>`).join('')});
async function send(){let t=in.value;if(!t)return;in.value='';log.innerHTML+=`<p class=me>${t}</p>`;
let r=await fetch('/chat',{method:'POST',body:JSON.stringify({bot:cur,text:t})}).then(r=>r.json());
log.innerHTML+=`<p>${r.reply}</p>`;log.scrollTop=1e9}
in.onkeydown=e=>{if(e.key=='Enter')send()}
</script>"""

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = HTML.encode() if self.path == "/" else json.dumps(BOTS, ensure_ascii=False).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        reply = get_bot(d["bot"]).chat(d["text"])
        self.send_response(200); self.end_headers()
        self.wfile.write(json.dumps({"reply": reply}, ensure_ascii=False).encode())
    def log_message(self, *a): pass

HTTPServer(("127.0.0.1", 8765), H).serve_forever()
