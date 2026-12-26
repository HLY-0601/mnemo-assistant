"""网页外壳：左侧 bot 名册（头像色块）+ 右侧聊天 + 审批弹窗 + 提醒到期提示。
标准库零依赖，ThreadingHTTPServer：聊天请求阻塞等审批时轮询接口照常响应。
运行：python web.py  打开 http://127.0.0.1:8765
"""
import json, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from assistant import Assistant, BOTS, due_reminders, load_history

bots, pending, _seq = {}, {}, [0]

def approve_fn(tool, args):
    """危险工具执行前挂起，等页面弹窗点批准/拒绝（120 秒超时自动拒绝）。"""
    _seq[0] += 1; pid = _seq[0]
    ev = threading.Event(); pending[pid] = {"tool": tool, "args": args, "ev": ev, "ok": False}
    ev.wait(120); ok = pending.pop(pid)["ok"]; return ok

def get_bot(bid):
    if bid not in bots:
        bots[bid] = Assistant(bid, approve_fn=approve_fn)
    return bots[bid]

HTML = """<!doctype html><meta charset=utf-8><title>Mnemo 助理</title>
<style>body{font-family:sans-serif;display:flex;margin:0;height:100vh}
#side{width:210px;background:#1f2430;color:#fff;padding:16px}
.bot{padding:10px;border-radius:8px;cursor:pointer;display:flex;gap:10px;align-items:center}
.bot.on{background:#39415a}.ava{width:36px;height:36px;border-radius:50%;color:#fff;
display:flex;align-items:center;justify-content:center;font-weight:bold;flex:none}
#main{flex:1;display:flex;flex-direction:column}#log{flex:1;overflow:auto;padding:16px}
.me{text-align:right;color:#2456a6}input{flex:1;padding:10px}
#modal{position:fixed;inset:0;background:rgba(0,0,0,.45);display:none;
align-items:center;justify-content:center}#card{background:#fff;padding:20px;border-radius:10px;max-width:480px}
#toast{position:fixed;top:16px;right:16px;background:#e8833a;color:#fff;padding:12px 16px;
border-radius:8px;display:none;max-width:320px}</style>
<div id=side><h3>我的 Bots</h3><div id=list></div></div>
<div id=main><div id=log></div><div style="display:flex"><input id=in placeholder="说点什么…">
<button onclick=send()>发送</button></div></div>
<div id=modal><div id=card><h3>审批请求</h3><pre id=mtext style="white-space:pre-wrap"></pre>
<button onclick=decide(true)>批准</button> <button onclick=decide(false)>拒绝</button></div></div>
<div id=toast></div>
<script>
let cur='xiaoman',pid=null;
const esc=s=>s.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function showHist(){let h=await fetch('/history?bot='+cur).then(r=>r.json());
log.innerHTML=h.map(m=>`<p class="${m.role=='user'?'me':''}">${esc(m.text)}</p>`).join('');log.scrollTop=1e9}
fetch('/bots').then(r=>r.json()).then(bs=>{list.innerHTML=Object.entries(bs).map(([k,v])=>
`<div class="bot ${k==cur?'on':''}" data-k="${k}"><div class=ava style="background:${v.color}">${v.name[0]}</div>
<div><b>${v.name}</b><br><small>${v.role}</small></div></div>`).join('');
document.querySelectorAll('.bot').forEach(e=>e.onclick=()=>{cur=e.dataset.k;
document.querySelectorAll('.bot').forEach(x=>x.classList.toggle('on',x==e));showHist()});showHist()});
async function send(){let t=in.value;if(!t)return;in.value='';
log.innerHTML+=`<p class=me>${esc(t)}</p>`;
let r=await fetch('/chat',{method:'POST',body:JSON.stringify({bot:cur,text:t})}).then(r=>r.json());
log.innerHTML+=`<p>${esc(r.reply)}</p>`;log.scrollTop=1e9}
in.onkeydown=e=>{if(e.key=='Enter')send()};
setInterval(async()=>{let p=await fetch('/pending').then(r=>r.json());
if(p.length&&pid===null){pid=p[0].id;mtext.textContent=p[0].tool+' '+JSON.stringify(p[0].args,null,1);
modal.style.display='flex'}},1000);
async function decide(ok){await fetch('/approve',{method:'POST',body:JSON.stringify({id:pid,ok})});
pid=null;modal.style.display='none'}
setInterval(async()=>{let d=await fetch('/reminders/due').then(r=>r.json());
if(d.length){toast.textContent='⏰ '+d.map(x=>x.text).join('；');toast.style.display='block';
setTimeout(()=>toast.style.display='none',8000)}},5000);
</script>"""

class H(BaseHTTPRequestHandler):
    def _json(self, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        if u.path == "/":
            self.send_response(200); self.end_headers(); self.wfile.write(HTML.encode())
        elif u.path == "/bots": self._json(BOTS)
        elif u.path == "/history": self._json(load_history(q.get("bot", ["xiaoman"])[0]))
        elif u.path == "/pending":
            self._json([{"id": k, "tool": v["tool"], "args": v["args"]} for k, v in pending.items()])
        elif u.path == "/reminders/due": self._json(due_reminders())
        else: self.send_response(404); self.end_headers()
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/chat": self._json({"reply": get_bot(d["bot"]).chat(d["text"])})
        elif self.path == "/approve":
            p = pending.get(d["id"])
            if p: p["ok"] = bool(d["ok"]); p["ev"].set()
            self._json({"ok": True})
        else: self.send_response(404); self.end_headers()
    def log_message(self, *a): pass

if __name__ == "__main__":
    print("http://127.0.0.1:8765")
    ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
