"""个人助理 Demo：mnemo-sonnet-agent 内核 + OpenMausBot 式外壳。

融合点（OpenMausBot 的产品形态）：
- 侧边栏多个 bot，每个 bot 有自己的人格、模型、记忆空间，像联系人一样聊天
- 危险动作先审批（approve what matters）
- 本地优先：记忆和数据都在本机目录

内核（mnemo）：
- sea.agent.react.ReActAgent 负责思考-行动-观察循环
- sea.memory.MemoryEngine 四层记忆，每个 bot 一个独立 root
- sea.model.api.APIBackend 走 OpenAI 兼容接口；没 key 时用 MockBackend 离线演示
"""
from __future__ import annotations
import json, os, sys
sys.path.insert(0, os.path.expanduser("~/workspace/mnemo-sonnet-agent"))

from sea.agent.react import ReActAgent, AgentConfig
from sea.memory.memory_engine import MemoryEngine

# ---- Bot 名册：人格 + 模型 + 记忆空间（OpenMausBot 式） ----
BOTS = {
    "xiaoman": {"name": "小满", "role": "日常助理，管提醒、记事、查资料",
                "persona": "你是小满，用户的个人助理。说话简洁，先给结论。"},
    "bianji":  {"name": "编辑", "role": "写作助理，管大纲、改稿、存稿",
                "persona": "你是编辑，用户的写作助理。盯结构和钩子，改稿先说问题再给改法。"},
    "gongcheng": {"name": "工程师", "role": "代码助理，管仓库、测试、发布",
                "persona": "你是工程师，用户的代码助理。先验证再汇报，报确切数字。"},
}

# ---- 审批门：这些工具执行前必须用户点头（OpenMausBot approve 机制） ----
NEEDS_APPROVAL = {"file_write", "python_exec", "composio_execute"}

class ApprovalGate:
    """包一层工具执行：危险工具先问，批准才放行。demo 里用回调模拟 UI 弹窗。"""
    def __init__(self, approve_fn):
        self.approve_fn = approve_fn
        self.log = []
    def check(self, tool: str, args: dict) -> bool:
        if tool not in NEEDS_APPROVAL:
            return True
        ok = self.approve_fn(tool, args)
        self.log.append({"tool": tool, "approved": ok})
        return ok

def make_backend():
    """有 SEA_API_KEY 走真模型；没有走 Mock，离线也能演示流程。"""
    if os.getenv("USE_SHIRONE", "1") == "1":
        return ShironeBackend()
    if os.getenv("SEA_API_KEY") or os.getenv("OPENAI_API_KEY"):
        from sea.model.api import APIBackend
        return APIBackend(model=os.getenv("SEA_MODEL", "deepseek-chat"))
    from sea.model.mock import MockBackend
    return MockBackend()

class Assistant:
    def __init__(self, bot_id="xiaoman", approve_fn=lambda t, a: True):
        cfg = BOTS[bot_id]
        self.bot_id, self.name, self.persona = bot_id, cfg["name"], cfg["persona"]
        # 每个 bot 独立记忆目录，互不串话
        self.memory = MemoryEngine(root=f"data/memory-{bot_id}")
        self.gate = ApprovalGate(approve_fn)
        self.agent = ReActAgent(make_backend(), memory=self.memory,
                                name=self.name, config=AgentConfig(max_steps=6))
    def chat(self, text: str) -> str:
        # 人格注入任务前缀；记忆由 mnemo 自动召回注入
        global _active_gate; _active_gate = self.gate
        task = (self.persona + "\n硬约束：涉及用户的个人信息、偏好、历史约定、此前提到过的任何事实，"
                "必须先调用 memory_search 查询。查询为空时明确回答「我这边没有相关记录」，严禁凭推测作答。"
                f"\n用户说：{text}")
        traj = self.agent.run(task)
        return getattr(traj, "final_answer", None) or str(traj)
    def remember(self, text: str):
        return self.memory.remember(text)

if __name__ == "__main__":
    bot = Assistant(sys.argv[1] if len(sys.argv) > 1 else "xiaoman",
                    approve_fn=lambda t, a: input(f"[审批] {t} {a} 批准吗？y/n ") == "y")
    print(f"{bot.name}（{BOTS[bot.bot_id]['role']}）上线，输入 quit 退出")
    while True:
        text = input("你：").strip()
        if text in ("quit", "exit"):
            break
        if text:
            print(f"{bot.name}：{bot.chat(text)}")

# ---- 中转站后端：key 在 Secure Vault，经 surrogate 注入，不落文件 ----
class ShironeBackend:
    name = "shirone"; version = "deepseek-v4.1-flash"
    def generate(self, messages, config=None):
        sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
        sys.path.insert(0, os.path.expanduser("~/workspace/custom-connectors/custom.shirone/bin"))
        from chat import call
        import time
        for attempt in range(3):
            try:
                out = call("/chat/completions", {"model": self.version,
                    "messages": messages, "temperature": 0.2, "max_tokens": 1024})
                break
            except Exception as e:
                if attempt == 2 or not any(c in str(e) for c in ("503", "502", "429")):
                    raise
                import random; time.sleep((2 ** attempt) + random.uniform(0, 1))
        return out["choices"][0]["message"]["content"]

# ---- 审批门接线：包装 mnemo 的 run_tool，危险工具未批准不执行 ----
import sea.agent.react as _react
_orig_run_tool = _react.run_tool
_active_gate = None
def _gated_run_tool(tool, **args):
    if _active_gate is not None and not _active_gate.check(tool, args):
        return f"用户未批准执行 {tool}，已取消。"
    return _orig_run_tool(tool, **args)
_react.run_tool = _gated_run_tool

# ---- Composio 工具：key 从环境变量 COMPOSIO_API_KEY 读，不落文件 ----
def composio_execute(tool_slug, arguments=None):
    import json as _json, urllib.request as _u
    key = os.getenv("COMPOSIO_API_KEY")
    if not key:
        return "未设置 COMPOSIO_API_KEY"
    req = _u.Request(f"https://backend.composio.dev/api/v3.1/tools/execute/{tool_slug}",
        data=_json.dumps({"arguments": arguments or {}, "user_id": "default"}).encode(),
        headers={"Content-Type": "application/json", "x-api-key": key})
    with _u.urlopen(req, timeout=60) as r:
        return _json.load(r)
