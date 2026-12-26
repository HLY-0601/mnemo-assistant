"""示例：审批门拒绝时危险工具不执行。离线跑，不花钱。
运行：python examples/demo_approval.py
"""
import os, sys, tempfile
os.environ["USE_SHIRONE"] = "0"; os.environ.pop("SEA_API_KEY", None)
os.environ["MNEMO_DATA_DIR"] = tempfile.mkdtemp(); os.chdir(tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import assistant
from assistant import ApprovalGate

assistant._active_gate = ApprovalGate(lambda t, a: False)  # 全部拒绝
print(assistant._gated_run_tool("file_write", path="nope.txt", content="x"))
print("文件落盘了吗（应 False）:", os.path.exists("nope.txt"))

assistant._active_gate = ApprovalGate(lambda t, a: True)   # 全部批准
print(assistant._gated_run_tool("calculator", expression="(128+72)*3/5"))
