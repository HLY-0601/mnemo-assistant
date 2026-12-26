"""网页外壳：左侧 bot 名册（头像色块）+ 右侧聊天 + 审批弹窗 + 提醒到期提示。
标准库零依赖，ThreadingHTTPServer：聊天请求阻塞等审批时轮询接口照常响应。
运行：python web.py  打开 http://127.0.0.1:8765
"""
import json, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from assistant import Assistant, BOTS, due_reminders, load_history, get_status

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

HTML = """<!doctype html><html lang=zh><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Mnemo 助理</title>
<style>
*{box-sizing:border-box}body{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
display:flex;margin:0;height:100vh;background:#f4f5f7;color:#1c1e26}
#side{width:240px;background:linear-gradient(180deg,#171b26,#1f2434);color:#e8eaf2;
padding:18px 12px;display:flex;flex-direction:column;gap:4px;flex:none}
#side h3{margin:2px 8px 4px;font-size:15px;letter-spacing:.04em}
#side .sub{margin:0 8px 14px;font-size:12px;color:#8b93a9}
.bot{padding:10px;border-radius:12px;cursor:pointer;display:flex;gap:11px;align-items:center;
transition:background .15s}.bot:hover{background:#262d42}.bot.on{background:#2f3852;
box-shadow:inset 0 0 0 1px #414d70}
.ava{width:40px;height:40px;border-radius:50%;color:#fff;display:flex;align-items:center;
justify-content:center;font-weight:700;font-size:17px;flex:none;
box-shadow:0 2px 8px rgba(0,0,0,.35)}
.st{width:9px;height:9px;border-radius:50%;background:#5a6378;display:inline-block;margin-left:6px;vertical-align:middle}.st.thinking{background:#e8b13a}.st.waiting{background:#e84a3a;animation:blink 1s infinite}@keyframes blink{50%{opacity:.3}}.bot b{font-size:14px}.bot small{color:#9aa3ba;font-size:12px}
#main{flex:1;display:flex;flex-direction:column;min-width:0}
#head{padding:14px 20px;background:#fff;border-bottom:1px solid #e3e6ee;
font-weight:600;font-size:15px;display:flex;gap:10px;align-items:center}
#head .dot{width:9px;height:9px;border-radius:50%;background:#3aa655}
#log{flex:1;overflow:auto;padding:20px;display:flex;flex-direction:column;gap:10px}
.row{display:flex;gap:9px;align-items:flex-end;max-width:78%}
.row.me{align-self:flex-end;flex-direction:row-reverse}
.bub{padding:10px 14px;border-radius:16px;line-height:1.55;font-size:14.5px;
white-space:pre-wrap;word-break:break-word;background:#fff;
border:1px solid #e3e6ee;border-bottom-left-radius:5px}
.row.me .bub{background:#2f5fd0;color:#fff;border:none;border-bottom-left-radius:16px;
border-bottom-right-radius:5px}
.mini{width:28px;height:28px;border-radius:50%;color:#fff;display:flex;align-items:center;
justify-content:center;font-size:13px;font-weight:700;flex:none}
#bar{display:flex;gap:10px;padding:14px 18px;background:#fff;border-top:1px solid #e3e6ee}
#in{flex:1;padding:11px 15px;border:1px solid #d4d9e6;border-radius:12px;font-size:14.5px;outline:none}
#in:focus{border-color:#2f5fd0;box-shadow:0 0 0 3px rgba(47,95,208,.15)}
#send{padding:0 22px;border:none;border-radius:12px;background:#2f5fd0;color:#fff;
font-size:14.5px;cursor:pointer}#send:hover{background:#27519f}
#modal{position:fixed;inset:0;background:rgba(12,14,22,.55);display:none;
align-items:center;justify-content:center;z-index:9;backdrop-filter:blur(2px)}
#card{background:#fff;padding:22px;border-radius:16px;width:min(480px,92vw);
box-shadow:0 18px 50px rgba(0,0,0,.35)}
#card h3{margin:0 0 6px}#card .warn{color:#b25b12;font-size:13px;margin:0 0 12px}
#mtext{background:#f4f5f7;border:1px solid #e3e6ee;border-radius:10px;padding:12px;
white-space:pre-wrap;word-break:break-all;font-size:13px;max-height:220px;overflow:auto}
#card .btns{display:flex;gap:10px;margin-top:16px}
#card button{flex:1;padding:11px;border:none;border-radius:11px;font-size:14.5px;cursor:pointer}
#ok{background:#2f5fd0;color:#fff}#no{background:#eceef4;color:#333}
#toast{position:fixed;top:18px;right:18px;background:#e8833a;color:#fff;padding:13px 17px;
border-radius:12px;display:none;max-width:330px;z-index:10;box-shadow:0 10px 28px rgba(0,0,0,.25);
font-size:14px}
@media(max-width:640px){#side{width:76px}#side h3,#side .sub,.bot div:last-child{display:none}
.bot{justify-content:center}.row{max-width:92%}}
</style>
<div id=side><h3>我的 Bots</h3><p class=sub>mnemo 内核 · 本地记忆</p><div id=list></div></div>
<div id=main><div id=head><span class=dot></span><span id=hname>小满</span></div>
<div id=log></div>
<div id=bar><input id=in placeholder="说点什么…（Enter 发送）">
<button id=send onclick=send()>发送</button></div></div>
<div id=modal><div id=card><h3>审批请求</h3>
<p class=warn>危险工具执行前需你批准。批准 python_exec 即信任这段代码，内部操作不再二次审批。</p>
<pre id=mtext></pre><div class=btns>
<button id=no onclick=decide(false)>拒绝</button>
<button id=ok onclick=decide(true)>批准执行</button></div></div></div>
<div id=toast></div>
<script>
let cur='xiaoman',pid=null,BOTS={};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function bubble(role,text){let b=BOTS[cur]||{name:'?',color:'#888'};
let ava=role=='user'?'':`<div class=mini style="background:${b.color}">${esc(b.name[0])}</div>`;
return `<div class="row ${role=='user'?'me':''}">${ava}<div class=bub>${esc(text)}</div></div>`}
async function showHist(){let h=await fetch('/history?bot='+cur).then(r=>r.json());
log.innerHTML=h.map(m=>bubble(m.role,m.text)).join('');log.scrollTop=1e9}
fetch('/bots').then(r=>r.json()).then(bs=>{BOTS=bs;
list.innerHTML=Object.entries(bs).map(([k,v])=>
`<div class="bot ${k==cur?'on':''}" data-k="${k}"><div class=ava style="background:${v.color}">${esc(v.name[0])}</div>
<div><b>${esc(v.name)}</b><span class=st id="st-${k}"></span><br><small>${esc(v.role)}</small> <small id="stl-${k}"></small></div></div>`).join('');
document.querySelectorAll('.bot').forEach(e=>e.onclick=()=>{cur=e.dataset.k;
hname.textContent=BOTS[cur].name;
document.querySelectorAll('.bot').forEach(x=>x.classList.toggle('on',x==e));showHist()});showHist()});
async function send(){let t=in.value.trim();if(!t)return;in.value='';
log.innerHTML+=bubble('user',t);log.scrollTop=1e9;
let r=await fetch('/chat',{method:'POST',body:JSON.stringify({bot:cur,text:t})}).then(r=>r.json());
log.innerHTML+=bubble('bot',r.reply);log.scrollTop=1e9}
in.onkeydown=e=>{if(e.key=='Enter')send()};
const STL={idle:'',thinking:'思考中',waiting:'等审批'};
setInterval(async()=>{let s=await fetch('/status').then(r=>r.json());
for(let k in s){let d=document.getElementById('st-'+k),l=document.getElementById('stl-'+k);
if(d)d.className='st '+s[k];if(l)l.textContent=STL[s[k]]||''}},1000);
setInterval(async()=>{let p=await fetch('/pending').then(r=>r.json());
if(p.length&&pid===null){pid=p[0].id;
mtext.textContent=p[0].tool+'
'+JSON.stringify(p[0].args,null,1);
modal.style.display='flex'}},1000);
async function decide(ok){await fetch('/approve',{method:'POST',body:JSON.stringify({id:pid,ok})});
pid=null;modal.style.display='none'}
setInterval(async()=>{let d=await fetch('/reminders/due').then(r=>r.json());
if(d.length){toast.textContent='⏰ '+d.map(x=>x.text).join('；');toast.style.display='block';
setTimeout(()=>toast.style.display='none',8000)}},5000);
</script></html>"""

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
        elif u.path == "/status": self._json(get_status())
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
