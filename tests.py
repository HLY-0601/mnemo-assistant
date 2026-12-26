"""4 项断言：审批拒绝不执行 / 记忆隔离 / 先查再答前缀 / 提醒存取。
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
print("全部 4 项通过")
