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
:root{--bg:#0b1326;--on:#dae2fd;--var:#c4c7c8;--glass:rgba(255,255,255,.1);
--glass2:rgba(255,255,255,.2);--edge:rgba(255,255,255,.2)}
*{box-sizing:border-box}
body{font-family:Inter,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
display:flex;margin:0;height:100dvh;color:#fff;gap:16px;padding:24px;
background:radial-gradient(60% 80% at 15% 10%,#DB2777 0,transparent 60%),
radial-gradient(70% 90% at 85% 15%,#7E22CE 0,transparent 60%),
linear-gradient(135deg,#1E3A8A,#0b1326 70%)}
.glass{background:var(--glass);backdrop-filter:blur(20px);-webkit-backdrop-filter:blur(20px);
border:1px solid var(--edge);border-radius:1rem;box-shadow:0 8px 32px rgba(0,0,0,.1)}
#side{width:260px;padding:20px 12px;display:flex;flex-direction:column;gap:4px;flex:none}
#side h3{margin:2px 12px 4px;font-size:17px;font-weight:600}
#side .sub{margin:0 12px 16px;font-size:12px;color:var(--on)}
.bot{padding:12px;border-radius:.75rem;cursor:pointer;display:flex;gap:12px;align-items:center;
min-height:56px;transition:background .15s}
.bot:hover{background:var(--glass)}.bot.on{background:var(--glass2)}
.bot:focus-visible,#send:focus-visible,#in:focus-visible,button:focus-visible{
outline:2px solid #fff;outline-offset:2px}
.ava{width:44px;height:44px;border-radius:50%;color:#fff;display:flex;align-items:center;
justify-content:center;font-weight:700;font-size:18px;flex:none}
.st{width:9px;height:9px;border-radius:50%;background:#8e9192;display:inline-block;margin-left:6px}
.st.thinking{background:#ffd166}.st.waiting{background:#ffb4ab;animation:blink 1s infinite}
@keyframes blink{50%{opacity:.3}}
.bot b{font-size:15px}.bot small{color:var(--on);font-size:12px}
#main{flex:1;display:flex;flex-direction:column;min-width:0}
#head{padding:16px 24px;font-weight:600;font-size:16px;display:flex;gap:10px;align-items:center;
border-bottom:1px solid var(--edge)}
#head .dot{width:9px;height:9px;border-radius:50%;background:#7ee2a8}
#log{flex:1;overflow:auto;padding:24px;display:flex;flex-direction:column;gap:12px}
.row{display:flex;gap:10px;align-items:flex-end;max-width:78%}
.row.me{align-self:flex-end;flex-direction:row-reverse}
.bub{padding:12px 16px;border-radius:1rem;line-height:1.6;font-size:15px;font-weight:500;
white-space:pre-wrap;word-break:break-word;background:var(--glass);
backdrop-filter:blur(20px);border:1px solid var(--edge);border-bottom-left-radius:6px}
.row.me .bub{background:#fff;color:#2f3131;border-bottom-left-radius:1rem;border-bottom-right-radius:6px}
.mini{width:32px;height:32px;border-radius:50%;color:#fff;display:flex;align-items:center;
justify-content:center;font-size:14px;font-weight:700;flex:none}
#bar{display:flex;gap:12px;padding:16px 24px;border-top:1px solid var(--edge)}
#in{flex:1;height:48px;padding:0 20px;border:1px solid var(--edge);border-radius:1.5rem;
background:var(--glass);color:#fff;font-size:16px;outline:none}
#in::placeholder{color:var(--on)}
#send{height:48px;padding:0 24px;border:none;border-radius:1.5rem;background:#fff;color:#2f3131;
font-size:14px;font-weight:600;cursor:pointer;min-width:88px}
#send:hover{background:#c6c6c7}
#modal{position:fixed;inset:0;background:rgba(6,14,32,.5);display:none;align-items:center;
justify-content:center;z-index:9;backdrop-filter:blur(8px)}
#card{background:var(--glass2);backdrop-filter:blur(40px);border:1px solid var(--edge);
padding:24px;border-radius:1.5rem;width:min(480px,92vw);box-shadow:0 8px 32px rgba(0,0,0,.25)}
#card h3{margin:0 0 6px}#card .warn{color:#ffd8e7;font-size:13px;margin:0 0 12px;line-height:1.5}
#mtext{background:rgba(0,0,0,.25);border:1px solid var(--edge);border-radius:.75rem;padding:12px;
white-space:pre-wrap;word-break:break-all;font-size:13px;max-height:220px;overflow:auto;color:#fff}
#card .btns{display:flex;gap:12px;margin-top:16px}
#card button{flex:1;height:48px;border:none;border-radius:1.5rem;font-size:15px;font-weight:600;cursor:pointer}
#ok{background:#fff;color:#2f3131}#no{background:rgba(255,255,255,.08);color:#fff;border:1px solid var(--edge)}
#toast{position:fixed;top:24px;right:24px;background:var(--glass2);backdrop-filter:blur(40px);
border:1px solid var(--edge);color:#fff;padding:14px 18px;border-radius:1rem;display:none;
max-width:330px;z-index:10;font-size:14px}
@media(max-width:640px){body{padding:12px;gap:10px}#side{width:80px;padding:16px 8px}
#side h3,#side .sub,.bot div:last-child{display:none}.bot{justify-content:center}
.row{max-width:94%}#log{padding:16px}#bar{padding:12px}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style>
<div id=side class=glass><h3>我的 Bots</h3><p class=sub>mnemo 内核 · 本地记忆</p><div id=list></div></div>
<div id=main class=glass><div id=head><span class=dot></span><span id=hname>小满</span></div>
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
