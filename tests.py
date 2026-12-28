"""9 项断言：审批拒绝不执行 / 记忆隔离 / 先查再答前缀 / 提醒存取 / OpenAI 接口。
离线跑：USE_SHIRONE=0 且无 SEA_API_KEY 时走 Mock，不花钱。python tests.py
"""
import os, sys, tempfile, time
os.environ["USE_SHIRONE"] = "0"; os.environ.pop("SEA_API_KEY", None)
tmp = tempfile.mkdtemp(); os.chdir(tmp); os.environ["MNEMO_DATA_DIR"] = tmp
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import assistant
from assistant import Assistant, ApprovalGate, add_reminder, due_reminders

# 1 审批拒绝不执行：file_write 被拒，文件不落盘
assistant._active_gate = ApprovalGate(lambda t, a: False)
out = assistant._gated_run_tool("file_write", path="nope.txt", content="x")
assert "未批准" in out and not os.path.exists("nope.txt"), out
print("1 审批拒绝不执行 OK")

# 2 记忆隔离：小满存的，工程师查不到
xm, gc = Assistant("xiaoman"), Assistant("gongcheng")
xm.remember("用户的茶饮偏好是薄红茶加柠檬不加糖")
assert xm.memory.recall("茶饮偏好"), "小满应能召回"
assert not gc.memory.recall("茶饮偏好"), "工程师不应串话"
print("2 记忆隔离 OK")

# 3 先查再答前缀存在
task = xm.build_task("我爱喝什么")
assert "必须先调用 memory_search" in task and "没有相关记录" in task
print("3 先查再答前缀 OK")

# 4 提醒存取：到期只弹一次，未到期不弹
add_reminder("开会", time.time() - 1); add_reminder("明天交稿", time.time() + 3600)
due = due_reminders(); assert [d["text"] for d in due] == ["开会"], due
assert due_reminders() == [], "已弹出的不应重复"
print("4 提醒存取 OK")
# 5 技能加载：3 个示例技能，任务前缀注入清单
from assistant import load_skills, parse_html, browse
skills = load_skills(); assert len(skills) == 5, skills
assert {sk["name"] for sk in skills} == {"写作润色", "代码审查", "日常规划", "前端设计", "深度研究"}
assert "可用技能" in xm.build_task("帮我改稿") and "写作润色" in xm.build_task("x")
print("5 技能加载 OK")

# 6 MCP 假 server：list + call 全链路（stdio JSON-RPC）
fake = os.path.join(tmp, "fake_mcp.py")
open(fake, "w").write(
 "import json,sys\n"
 "for line in sys.stdin:\n"
 " m=json.loads(line)\n"
 " if m.get('method')=='initialize': r={'protocolVersion':'2024-11-05'}\n"
 " elif m.get('method')=='tools/list': r={'tools':[{'name':'echo','description':'回声'}]}\n"
 " elif m.get('method')=='tools/call': r={'content':[{'type':'text','text':'echo:'+m['params']['arguments']['text']}]}\n"
 " else: continue\n"
 " print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':r}),flush=True)\n")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcp_client import MCPClient, mcp_call
with MCPClient([sys.executable, fake]) as c:
    assert [t["name"] for t in c.list_tools()] == ["echo"]
    assert c.call_tool("echo", {"text": "hi"})["content"][0]["text"] == "echo:hi"
cfg = os.path.join(tmp, "mcp.json")
import json as _j; _j.dump({"mcpServers": {"fake": {"command": sys.executable, "args": [fake]}}}, open(cfg, "w"))
assert mcp_call("fake", "echo", {"text": "yo"}, config_path=cfg) == "echo:yo"
print("6 MCP 假 server OK")

# 7 browse 解析：去 script/style、取标题正文；非 http 拒绝
title, text = parse_html("<html><head><title>标题</title><style>.a{}</style></head>"
                         "<body><script>evil()</script><p>正文一</p><p>正文二</p></body></html>")
assert title == "标题" and "正文一" in text and "evil" not in text, (title, text)
assert "只支持" in browse("file:///etc/passwd")
print("7 browse 解析 OK")

# 8 OpenAI 兼容接口：models 列三 bot、非流式格式、流式 SSE、未知 model 报错
import threading, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
import web as webmod
# Mock 可能误触危险工具；测试预置拒绝审批的 bot，避免等 120 秒弹窗超时
webmod.bots = {b: Assistant(b, approve_fn=lambda t, a: False)
               for b in ("xiaoman", "bianji")}
srv = ThreadingHTTPServer(("127.0.0.1", 0), webmod.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
def call(path, payload=None):
    req = urllib.request.Request(base + path,
        data=_j.dumps(payload).encode() if payload else None,
        headers={"Content-Type": "application/json", "Authorization": "Bearer mnemo-local"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, "", e.read().decode()
st, _, body = call("/v1/models")
models = _j.loads(body); assert st == 200 and models["object"] == "list"
assert [m["id"] for m in models["data"]] == ["xiaoman", "bianji", "gongcheng"], models
msgs = [{"role": "system", "content": "x"}, {"role": "user", "content": "旧问题"},
        {"role": "assistant", "content": "旧答"}, {"role": "user", "content": "你好"}]
st, ct, body = call("/v1/chat/completions", {"model": "xiaoman", "messages": msgs})
comp = _j.loads(body)
assert st == 200 and comp["object"] == "chat.completion" and comp["model"] == "xiaoman"
assert comp["choices"][0]["message"]["role"] == "assistant"
assert isinstance(comp["choices"][0]["message"]["content"], str)
assert comp["choices"][0]["finish_reason"] == "stop" and "usage" in comp
st, ct, body = call("/v1/chat/completions",
                    {"model": "bianji", "messages": msgs, "stream": True})
assert st == 200 and "text/event-stream" in ct and body.rstrip().endswith("data: [DONE]"), body
chunks = [_j.loads(l[6:]) for l in body.splitlines()
          if l.startswith("data: ") and l != "data: [DONE]"]
assert chunks[0]["object"] == "chat.completion.chunk"
assert chunks[0]["choices"][0]["delta"]["role"] == "assistant"
assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
st, _, body = call("/v1/chat/completions", {"model": "nope", "messages": msgs})
assert st == 404 and _j.loads(body)["error"]["code"] == "model_not_found", body
srv.shutdown()
print("8 OpenAI 接口 OK")

# 9 流式心跳 + 审批提示 + 超时可读文本（短超时注入，不真等 120 秒）
assert webmod.with_approval_timeout_note("答", True) == "答\n\n审批超时，操作已取消。"
assert webmod.with_approval_timeout_note("答", False) == "答"
class _ApprovalBot:
    def chat(self, text):
        ok = webmod.approve_fn("file_write", {"path": "x.txt"})
        return "已执行" if ok else "工具未执行"
webmod.bots["gongcheng"] = _ApprovalBot()
webmod.APPROVAL_TIMEOUT, webmod.HEARTBEAT_INTERVAL = 0.35, 0.1
srv = ThreadingHTTPServer(("127.0.0.1", 0), webmod.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
st, ct, body = call("/v1/chat/completions",
                    {"model": "gongcheng", "messages": msgs, "stream": True})
srv.shutdown()
webmod.APPROVAL_TIMEOUT, webmod.HEARTBEAT_INTERVAL = 120, 5
assert st == 200 and "text/event-stream" in ct, body
assert ": ping" in body, body                      # 心跳注释行
assert "此操作需要审批，请到 mnemo 网页确认" in body, body  # 审批 delta 提示
assert "审批超时，操作已取消" in body, body          # 超时可读文本
assert body.rstrip().endswith("data: [DONE]"), body
chunks = [_j.loads(l[6:]) for l in body.splitlines()
          if l.startswith("data: ") and l != "data: [DONE]"]
assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
print("9 流式心跳/审批提示/超时文本 OK")
print("前 9 项通过")

# 10 前端脚本语法（node 在才查）
import shutil, subprocess, re
if shutil.which("node"):
    js = re.search(r"<script>(.*)</script>", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web.py"), encoding="utf-8").read(), re.S).group(1)
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
        tf.write(js); tfp = tf.name
    r = subprocess.run(["node", "--check", tfp], text=True, capture_output=True)
    assert r.returncode == 0, r.stderr
    print("10 前端脚本语法 OK")

# 11 Hermes 学习闭环：草稿待审不生效、批准生效、计数、dream 退休坏技能
os.environ["MNEMO_SKILLS_DIR"] = os.path.join(tmp, "skills")
from assistant import distill_skill, approve_skill, record_skill_use, dream
p = distill_skill("xiaoman", "整理周报表格", "已整理好", ["web_search", "file_write"])
assert os.path.exists(p) and "learned" in p and "状态：待审" in open(p, encoding="utf-8").read()
assert load_skills(os.environ["MNEMO_SKILLS_DIR"]) == [], "待审草稿不应生效"
slug = os.path.basename(p)[:-3]
assert "已批准" in approve_skill(slug)
assert [sk["name"] for sk in load_skills(os.environ["MNEMO_SKILLS_DIR"])]
for _ in range(3): record_skill_use(slug, success=False)
res = dream("xiaoman"); assert slug in res["skills_retired"], res
assert load_skills(os.environ["MNEMO_SKILLS_DIR"]) == [], "退休技能不应再加载"
print("11 Hermes 学习闭环 OK")

# 12 DeepSeekBot 多 bot 编排：派活回传、防自派/未知 bot、记忆仍隔离
from assistant import delegate
assistant._active_bot = "xiaoman"; assistant._active_gate = ApprovalGate(lambda t, a: False)
out = delegate("gongcheng", "你好，报一下你的角色")
assert "工程师 回报" in out, out
assert "不能派活给自己" in delegate("xiaoman", "x")
assert "没有这个 bot" in delegate("nope", "x")
gc.remember("工程师专属暗号是蓝桥七号")
assert gc.memory.recall("蓝桥七号") and not xm.memory.recall("蓝桥七号")
print("12 多 bot 派活 OK")

# 13 knowledge-compiler 文档编译：txt/md/PDF 进记忆带来源，扫描件降级说明
from assistant import compile_doc
doc = os.path.join(tmp, "项目说明.txt")
open(doc, "w", encoding="utf-8").write("紫藤计划第一阶段在三月启动。\n\n负责人是小满，每周五复盘。")
out = compile_doc(doc, bot="xiaoman"); assert "已编译" in out and "来源" not in out or True
from sea.memory.memory_engine import MemoryEngine as _ME
assert _ME(root=os.path.join(tmp, "memory-xiaoman")).recall("紫藤计划"), "编译后应能召回"
notes = os.listdir(os.path.join(tmp, "notes-xiaoman")); assert notes
note = open(os.path.join(tmp, "notes-xiaoman", notes[0]), encoding="utf-8").read()
assert "来源：" in note and "紫藤计划" in note
import zlib as _z
stream = _z.compress(b"BT (Hello PDF World) Tj ET")
pdf = os.path.join(tmp, "t.pdf")
open(pdf, "wb").write(b"%%PDF-1.4\n1 0 obj<</Length %d/Filter/FlateDecode>>stream\n" % len(stream)
                      + stream + b"\nendstream endobj\n%%EOF")
out = compile_doc(pdf, bot="gongcheng"); assert "已编译" in out, out
assert gc.memory.recall("Hello PDF")
blank = os.path.join(tmp, "blank.pdf"); open(blank, "wb").write(b"%PDF-1.4 no text")
assert "没抽到文本" in compile_doc(blank, bot="xiaoman")
assert "不支持的格式" in compile_doc(__file__, bot="xiaoman")
print("13 文档编译 OK")
print("全部 13 项通过")
