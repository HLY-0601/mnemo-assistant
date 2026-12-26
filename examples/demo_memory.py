"""示例：记忆隔离 + 先查再答。离线 Mock 跑，不花钱。
运行：python examples/demo_memory.py
"""
import os, sys, tempfile
os.environ["USE_SHIRONE"] = "0"; os.environ.pop("SEA_API_KEY", None)
os.environ["MNEMO_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from assistant import Assistant

xm, gc = Assistant("xiaoman"), Assistant("gongcheng")
xm.remember("用户的茶饮偏好是薄红茶加柠檬不加糖")
print("小满召回:", xm.memory.recall("茶饮偏好"))
print("工程师召回（应为空，物理隔离）:", gc.memory.recall("茶饮偏好"))
print("任务前缀含先查再答:", "必须先调用 memory_search" in xm.build_task("我爱喝什么"))
