"""7 项断言：审批拒绝不执行 / 记忆隔离 / 先查再答前缀 / 提醒存取。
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
skills = load_skills(); assert len(skills) == 4, skills
assert {sk["name"] for sk in skills} == {"写作润色", "代码审查", "日常规划", "前端设计"}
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
print("全部 7 项通过")
