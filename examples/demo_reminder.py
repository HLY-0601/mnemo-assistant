"""示例：提醒存取，到期只弹一次。离线跑，不花钱。
运行：python examples/demo_reminder.py
"""
import os, sys, tempfile, time
os.environ["MNEMO_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from assistant import remind, due_reminders

print(remind("开会", minutes=0))          # 立即到期
print(remind("交稿", at="2099-01-01 09:00"))
print("到期:", [d["text"] for d in due_reminders()])
print("再查（应为空，只弹一次）:", due_reminders())
