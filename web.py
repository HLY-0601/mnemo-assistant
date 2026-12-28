"""网页外壳：左侧 bot 名册（头像色块）+ 右侧聊天 + 审批弹窗 + 提醒到期提示。
标准库零依赖，ThreadingHTTPServer：聊天请求阻塞等审批时轮询接口照常响应。
另提供 OpenAI 兼容接口（/v1/models、/v1/chat/completions），供 Sable 等
聊天前端把三个 bot 当模型直连，见 docs/sable-fusion.md。
运行：python web.py  打开 http://127.0.0.1:8765
"""
import json, threading, time, urllib.parse, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from assistant import (Assistant, BOTS, due_reminders, load_history, get_status,
                       list_delegate_jobs, get_delegate_job, data_dir,
                       _atomic_json, _read_json)

bots, pending, _seq = {}, {}, [0]
APPROVAL_TIMEOUT = 120   # 秒；测试可注入短超时
HEARTBEAT_INTERVAL = 5   # 秒；流式 SSE 注释行心跳，防中间层掐长连接
APPROVAL_NOTICE = "此操作需要审批，请到 mnemo 网页确认"
APPROVAL_TIMEOUT_NOTE = "审批超时，操作已取消"
approval_timeouts = []   # 每次审批超时记一条，网关据此给最终回复拼可读文本

def _pending_path():
    import os; return os.path.join(data_dir(), "pending-approvals.json")
def _persist_pending():
    """待审批落盘：进程崩溃后能恢复标记，不会无声消失（工具默认不执行）。"""
    _atomic_json(_pending_path(), [
        {"id": pid, "tool": v["tool"], "args": v["args"],
         "created_at": v["created_at"], "deadline": v["deadline"]}
        for pid, v in pending.items()])
def recover_pending_approvals(now=None):
    """启动恢复：落盘的待审批其等待线程已随旧进程消失，统一标超时/中断，
    工具不执行（安全默认）；返回恢复清单并清盘。"""
    now = time.time() if now is None else now
    items = _read_json(_pending_path(), []); recovered = []
    for it in items:
        it = dict(it)
        it["recovered"] = "timeout" if it.get("deadline", 0) <= now else "interrupted"
        recovered.append(it)
        approval_timeouts.append({"tool": it.get("tool"), "ts": now,
                                  "recovered": it["recovered"]})
    if items:
        _atomic_json(_pending_path(), [])
    return recovered
def approve_fn(tool, args, timeout=None):
    """危险工具执行前挂起，等页面弹窗点批准/拒绝（默认 120 秒超时自动拒绝）。"""
    _seq[0] += 1; pid = _seq[0]
    wait_s = APPROVAL_TIMEOUT if timeout is None else timeout
    ev = threading.Event()
    pending[pid] = {"tool": tool, "args": args, "ev": ev, "ok": False,
                    "created_at": time.time(), "deadline": time.time() + wait_s}
    _persist_pending()
    decided = ev.wait(wait_s)
    ok = pending.pop(pid)["ok"]; _persist_pending()
    if not decided:
        approval_timeouts.append({"tool": tool, "ts": time.time()})
        return False
    return ok

def with_approval_timeout_note(reply, timed_out):
    """审批超时后给最终回复拼可读文本，避免前端只看到连接结束。"""
    if timed_out and APPROVAL_TIMEOUT_NOTE not in reply:
        return (reply.rstrip() + "\n\n" + APPROVAL_TIMEOUT_NOTE + "。").lstrip()
    return reply

def chat_with_timeout_note(bot_id, text):
    before = len(approval_timeouts)
    reply = get_bot(bot_id).chat(text)
    return with_approval_timeout_note(reply, len(approval_timeouts) > before)

def get_bot(bid):
    if bid not in bots:
        bots[bid] = Assistant(bid, approve_fn=approve_fn)
    return bots[bid]

# ---- OpenAI 兼容接口：model 字段选 bot，供 Sable 自定义服务直连 ----
def openai_models():
    return {"object": "list", "data": [
        {"id": bid, "object": "model", "created": 0, "owned_by": "mnemo",
         "name": cfg["name"]} for bid, cfg in BOTS.items()]}

def last_user_text(messages):
    """取最后一条 user 消息的文本；content 可为字符串或 OpenAI 分段数组。"""
    for m in reversed(messages or []):
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str):
            return c
        if isinstance(c, list):
            return "".join(p.get("text", "") for p in c
                           if isinstance(p, dict) and p.get("type") in ("text", "input_text"))
    return ""

def openai_completion(bot_id, reply):
    return {"id": "chatcmpl-" + uuid.uuid4().hex, "object": "chat.completion",
            "created": int(time.time()), "model": bot_id,
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": reply}}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}

def sse_chunk(cid, created, bot_id, delta, finish=None):
    return {"id": cid, "object": "chat.completion.chunk", "created": created,
            "model": bot_id,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}

def openai_chunks(bot_id, reply):
    """流式 chunk 序列（Sable 固定 stream:true 并按 SSE 解析）。"""
    cid, created = "chatcmpl-" + uuid.uuid4().hex, int(time.time())
    yield sse_chunk(cid, created, bot_id, {"role": "assistant", "content": ""})
    if reply:
        yield sse_chunk(cid, created, bot_id, {"content": reply})
    yield sse_chunk(cid, created, bot_id, {}, finish="stop")

HTML = """<!doctype html><html lang=zh><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Mnemo 助理</title>
<style>
:root{--bg:#fff;--side:#f7f7f5;--ink:#1a1a1a;--muted:#6b6b6b;--faint:#9a9a9a;
--line:#e6e6e3;--hover:#efefed;--on:#ececea;--primary:#5e6ad2;--primary-h:#4f5ac4;
--danger:#d64545;--ok:#2f9e6e;--warn:#d9930d}
*{box-sizing:border-box}
body{font-family:Inter,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
display:flex;margin:0;height:100dvh;color:var(--ink);background:var(--bg);
font-size:14px;-webkit-font-smoothing:antialiased}
#side{width:240px;flex:none;background:var(--side);border-right:1px solid var(--line);
padding:20px 12px;display:flex;flex-direction:column}
#side h3{margin:0 10px;font-size:14px;font-weight:600;letter-spacing:.01em}
#side .sub{margin:4px 10px 20px;font-size:12px;color:var(--faint)}
.bot{padding:9px 10px;border-radius:8px;cursor:pointer;display:flex;gap:10px;
align-items:center;min-height:48px;transition:background .12s}
.bot:hover{background:var(--hover)}.bot.on{background:var(--on)}
.bot:focus-visible,#send:focus-visible,#in:focus-visible,button:focus-visible{
outline:2px solid var(--primary);outline-offset:2px}
.ava{width:32px;height:32px;border-radius:8px;color:#fff;display:flex;align-items:center;
justify-content:center;font-weight:600;font-size:14px;flex:none}
.st{width:7px;height:7px;border-radius:50%;background:#c9c9c6;display:inline-block;margin-left:7px;vertical-align:2px}
.st.thinking{background:var(--warn)}.st.waiting{background:var(--danger);animation:blink 1s infinite}
@keyframes blink{50%{opacity:.3}}
.bot b{font-size:14px;font-weight:500}.bot small{color:var(--muted);font-size:12px}
#main{flex:1;display:flex;flex-direction:column;min-width:0;background:var(--bg)}
#head{padding:14px 28px;font-weight:600;font-size:15px;display:flex;gap:9px;align-items:center;
border-bottom:1px solid var(--line)}
#head .dot{width:8px;height:8px;border-radius:50%;background:var(--ok)}
#log{flex:1;overflow:auto;padding:32px 28px;display:flex;flex-direction:column;gap:20px}
.row{display:flex;gap:12px;align-items:flex-start;max-width:720px;width:100%;margin:0 auto}
.row.me{flex-direction:row-reverse}
.bub{padding:2px 0;line-height:1.7;font-size:15px;white-space:pre-wrap;word-break:break-word}
.row.me .bub{background:var(--side);border:1px solid var(--line);
padding:9px 14px;border-radius:12px;max-width:78%}
.mini{width:28px;height:28px;border-radius:8px;color:#fff;display:flex;align-items:center;
justify-content:center;font-size:13px;font-weight:600;flex:none;margin-top:1px}
#bar{display:flex;gap:10px;padding:16px 28px 24px;max-width:776px;width:100%;margin:0 auto}
#in{flex:1;height:44px;padding:0 16px;border:1px solid var(--line);border-radius:10px;
background:#fff;color:var(--ink);font-size:15px;outline:none;transition:border-color .12s}
#in:focus{border-color:var(--primary)}
#in::placeholder{color:var(--faint)}
#send{height:44px;padding:0 20px;border:none;border-radius:10px;background:var(--primary);
color:#fff;font-size:14px;font-weight:500;cursor:pointer;min-width:76px}
#send:hover{background:var(--primary-h)}
#modal{position:fixed;inset:0;background:rgba(26,26,26,.4);display:none;align-items:center;
justify-content:center;z-index:9}
#card{background:#fff;border:1px solid var(--line);padding:24px;border-radius:14px;
width:min(460px,92vw);box-shadow:0 16px 48px rgba(0,0,0,.14)}
#card h3{margin:0 0 6px;font-size:16px}
#card .warn{color:var(--muted);font-size:13px;margin:0 0 14px;line-height:1.6}
#mtext{background:var(--side);border:1px solid var(--line);border-radius:8px;padding:12px;
white-space:pre-wrap;word-break:break-all;font-size:13px;max-height:220px;overflow:auto;
font-family:ui-monospace,Menlo,Consolas,monospace}
#card .btns{display:flex;gap:10px;margin-top:18px}
#card button{flex:1;height:42px;border-radius:10px;font-size:14px;font-weight:500;cursor:pointer}
#ok{background:var(--primary);color:#fff;border:none}#ok:hover{background:var(--primary-h)}
#no{background:#fff;color:var(--ink);border:1px solid var(--line)}#no:hover{background:var(--hover)}
#toast{position:fixed;top:20px;right:20px;background:#fff;border:1px solid var(--line);
color:var(--ink);padding:12px 16px;border-radius:10px;display:none;max-width:330px;z-index:10;
font-size:14px;box-shadow:0 8px 28px rgba(0,0,0,.1)}
@media(max-width:640px){#side{width:68px;padding:16px 8px}
#side h3,#side .sub,.bot div:last-child{display:none}.bot{justify-content:center;padding:9px 4px}
#log{padding:20px 16px}#bar{padding:12px 16px 18px}#head{padding:14px 16px}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style>
<div id=side><h3>Mnemo 助理</h3><p class=sub>mnemo 内核 · 本地记忆</p><div id=list></div></div>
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
async function send(){let inp=document.getElementById('in');let t=inp.value.trim();if(!t)return;inp.value='';
log.innerHTML+=bubble('user',t);log.scrollTop=1e9;
let r=await fetch('/chat',{method:'POST',body:JSON.stringify({bot:cur,text:t})}).then(r=>r.json());
log.innerHTML+=bubble('bot',r.reply);log.scrollTop=1e9}
document.getElementById('in').onkeydown=e=>{if(e.key=='Enter')send()};
const STL={idle:'',thinking:'思考中',waiting:'等审批'};
setInterval(async()=>{let s=await fetch('/status').then(r=>r.json());
for(let k in s){let d=document.getElementById('st-'+k),l=document.getElementById('stl-'+k);
if(d)d.className='st '+s[k];if(l)l.textContent=STL[s[k]]||''}},1000);
setInterval(async()=>{let p=await fetch('/pending').then(r=>r.json());
if(p.length&&pid===null){pid=p[0].id;
mtext.textContent=p[0].tool+'\n'+JSON.stringify(p[0].args,null,1);
modal.style.display='flex'}},1000);
async function decide(ok){await fetch('/approve',{method:'POST',body:JSON.stringify({id:pid,ok})});
pid=null;modal.style.display='none'}
setInterval(async()=>{let d=await fetch('/reminders/due').then(r=>r.json());
if(d.length){toast.textContent='⏰ '+d.map(x=>x.text).join('；');toast.style.display='block';
setTimeout(()=>toast.style.display='none',8000)}},5000);
</script></html>"""

class H(BaseHTTPRequestHandler):
    def _cors(self):
        # Sable 是另一个源的静态页，跨域直连本机接口需要 CORS。
        # 服务只绑 127.0.0.1；危险工具仍走审批门。
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status); self.send_header("Content-Type", "application/json")
        self._cors(); self.end_headers(); self.wfile.write(body)
    def _error(self, status, message, code):
        self._json({"error": {"message": message, "type": "invalid_request_error",
                              "param": None, "code": code}}, status)
    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.end_headers()
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        if u.path == "/":
            self.send_response(200); self._cors(); self.end_headers()
            self.wfile.write(HTML.encode())
        elif u.path == "/bots": self._json(BOTS)
        elif u.path == "/v1/models": self._json(openai_models())
        elif u.path == "/status": self._json(get_status())
        elif u.path == "/history": self._json(load_history(q.get("bot", ["xiaoman"])[0]))
        elif u.path == "/pending":
            self._json([{"id": k, "tool": v["tool"], "args": v["args"]} for k, v in pending.items()])
        elif u.path == "/reminders/due": self._json(due_reminders())
        elif u.path == "/delegate/jobs":
            job_id = q.get("id", [None])[0]
            self._json(get_delegate_job(job_id) if job_id else list_delegate_jobs())
        else: self.send_response(404); self._cors(); self.end_headers()
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if path == "/chat": self._json({"reply": chat_with_timeout_note(d["bot"], d["text"])})
        elif path == "/v1/chat/completions": self._completions(d)
        elif path == "/approve":
            p = pending.get(d["id"])
            if p: p["ok"] = bool(d["ok"]); p["ev"].set()
            self._json({"ok": True})
        else: self.send_response(404); self._cors(); self.end_headers()
    def _completions(self, d):
        bot_id = d.get("model", "")
        if bot_id not in BOTS:
            return self._error(404, f"未知 model：{bot_id}，可用 {sorted(BOTS)}",
                               "model_not_found")
        text = last_user_text(d.get("messages")).strip()
        if not text:
            return self._error(400, "messages 里没有 user 文本", "empty_messages")
        if not d.get("stream"):
            return self._json(openai_completion(bot_id, chat_with_timeout_note(bot_id, text)))
        # Sable 固定 stream:true。Assistant.chat 在线程跑，主线程发心跳保连接：
        # ReAct 多步或等审批可能几十秒，中间层见不到字节会判定空闲掐连接。
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache"); self._cors(); self.end_headers()
        cid, created = "chatcmpl-" + uuid.uuid4().hex, int(time.time())
        def send_chunk(delta, finish=None):
            c = sse_chunk(cid, created, bot_id, delta, finish)
            self.wfile.write(f"data: {json.dumps(c, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()
        send_chunk({"role": "assistant", "content": ""})
        before_timeouts = len(approval_timeouts)
        known_pending = set(pending)
        result = {}
        def run():
            try: result["reply"] = get_bot(bot_id).chat(text)
            except Exception as e: result["reply"] = f"[出错] {e}"
        worker = threading.Thread(target=run, daemon=True); worker.start()
        notified, last_ping = set(), time.monotonic()
        while worker.is_alive():
            worker.join(0.1)
            for pid in set(pending) - known_pending - notified:
                notified.add(pid)
                send_chunk({"content": f"\n{APPROVAL_NOTICE}。\n"})
            if time.monotonic() - last_ping >= HEARTBEAT_INTERVAL:
                self.wfile.write(b": ping\n\n"); self.wfile.flush()
                last_ping = time.monotonic()
        reply = with_approval_timeout_note(
            result.get("reply", ""), len(approval_timeouts) > before_timeouts)
        if reply:
            send_chunk({"content": reply})
        send_chunk({}, finish="stop")
        self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()
    def log_message(self, *a): pass

if __name__ == "__main__":
    from assistant import recover_state
    print("恢复报告：", recover_state())
    print("待审批恢复：", recover_pending_approvals())
    print("http://127.0.0.1:8765")
    ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
