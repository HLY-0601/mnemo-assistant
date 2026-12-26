"""个人助理 Demo：mnemo-sonnet-agent 内核 + OpenMausBot 式外壳。

融合点（OpenMausBot 的产品形态）：
- 侧边栏多个 bot，每个 bot 有自己的人格、模型、记忆空间，像联系人一样聊天
- 危险动作先审批（approve what matters）
- 本地优先：记忆和数据都在本机目录

内核（mnemo）：
- sea.agent.react.ReActAgent 负责思考-行动-观察循环
- sea.memory.MemoryEngine 四层记忆，每个 bot 一个独立 root
- sea.model.api.APIBackend 走 OpenAI 兼容接口；没 key 时用 MockBackend 离线演示

sea/ 为 vendored 内核，来源 HLY-0601/mnemo-sonnet-agent main @ c89ffc2
（本地 clone 实际版本），见 sea/VENDOR.md。clone 下来装好 numpy 即可跑。
"""
from __future__ import annotations
import html, json, os, re, sys, threading, time, urllib.parse, urllib.request
# 优先用仓库内 vendored 的 sea/；没有才回退作者本地 mnemo 仓库
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE if os.path.isdir(os.path.join(_HERE, "sea"))
                else os.path.expanduser("~/workspace/mnemo-sonnet-agent"))

from sea.agent.react import ReActAgent, AgentConfig
from sea.memory.memory_engine import MemoryEngine

# ---- Bot 名册：人格 + 模型 + 记忆空间（OpenMausBot 式） ----
BOTS = {
    "xiaoman": {"name": "小满", "role": "日常助理，管提醒、记事、查资料",
                "color": "#e8833a", "persona": "你是小满，用户的个人助理。说话简洁，先给结论。"},
    "bianji":  {"name": "编辑", "role": "写作助理，管大纲、改稿、存稿",
                "color": "#4a7dd4", "persona": "你是编辑，用户的写作助理。盯结构和钩子，改稿先说问题再给改法。"},
    "gongcheng": {"name": "工程师", "role": "代码助理，管仓库、测试、发布",
                "color": "#3aa655", "persona": "你是工程师，用户的代码助理。先验证再汇报，报确切数字。"},
}


# ---- 数据目录：提醒/历史落这里（MNEMO_DATA_DIR 可覆盖，测试用临时目录） ----
def data_dir():
    d = os.getenv("MNEMO_DATA_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(d, exist_ok=True); return d

# ---- Skills：skills/*.md，每技能一文件（# 名称 / 说明： / 提示词：）----
def load_skills(skills_dir=None):
    d = skills_dir or os.path.join(_HERE, "skills"); out = []
    if not os.path.isdir(d): return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".md"): continue
        text = open(os.path.join(d, fn), encoding="utf-8").read()
        name = desc = prompt = ""
        for line in text.splitlines():
            if line.startswith("# ") and not name: name = line[2:].strip()
            elif line.startswith("说明："): desc = line[3:].strip()
            elif line.startswith("提示词："): prompt = line[4:].strip()
        if name: out.append({"name": name, "description": desc, "prompt": prompt, "file": fn})
    return out
SKILLS = load_skills()

# ---- 内置浏览器：抓网页正文，去标签（限 http/https、超时、大小上限）----
from html.parser import HTMLParser
class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts = []; self.skip = 0; self.title = ""; self._in_title = False
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"): self.skip += 1
        if tag == "title": self._in_title = True
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self.skip: self.skip -= 1
        if tag == "title": self._in_title = False
    def handle_data(self, data):
        t = data.strip()
        if not t or self.skip: return
        if self._in_title: self.title += t
        else: self.parts.append(t)
def parse_html(page):
    """HTML -> (标题, 正文纯文本)。"""
    p = _TextParser(); p.feed(page)
    return p.title.strip(), "\n".join(p.parts)
def browse(url, timeout=20, max_bytes=512 * 1024, max_chars=8000):
    """browse 工具：打开一个网址，返回标题+正文（截断）。"""
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        return "只支持 http/https 网址"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=timeout).read(max_bytes)
    title, text = parse_html(raw.decode("utf-8", "ignore"))
    return (f"标题：{title}\n{text}")[:max_chars]

# ---- Bot 状态（Alma 式：哪个 agent 需要你一眼可见）----
BOT_STATUS = {k: "idle" for k in BOTS}  # idle 空闲 / thinking 思考中 / waiting 等审批
def set_status(bot_id, status): BOT_STATUS[bot_id] = status
def get_status(): return dict(BOT_STATUS)

# ---- 提醒/定时：存 data/reminders.json，web 端轮询到期弹出 ----
_rem_lock = threading.Lock()
def _rem_path(): return os.path.join(data_dir(), "reminders.json")
def _load_reminders():
    try: return json.load(open(_rem_path(), encoding="utf-8"))
    except Exception: return []
def add_reminder(text, due_ts, bot="xiaoman"):
    with _rem_lock:
        items = _load_reminders()
        item = {"id": int(time.time()*1000), "text": text, "due": float(due_ts),
                "bot": bot, "fired": False}
        items.append(item)
        json.dump(items, open(_rem_path(), "w", encoding="utf-8"), ensure_ascii=False)
        return item
def due_reminders(now=None):
    """返回已到期未弹出的提醒并标记 fired（只弹一次）。"""
    now = time.time() if now is None else now
    with _rem_lock:
        items = _load_reminders(); due = []
        for it in items:
            if not it["fired"] and it["due"] <= now:
                it["fired"] = True; due.append(it)
        if due:
            json.dump(items, open(_rem_path(), "w", encoding="utf-8"), ensure_ascii=False)
        return due
def remind(text, minutes=0, at=None, bot="xiaoman"):
    """remind 工具：minutes 分钟后，或 at='YYYY-MM-DD HH:MM' 时提醒。"""
    if at:
        due = time.mktime(time.strptime(at, "%Y-%m-%d %H:%M"))
    else:
        due = time.time() + float(minutes) * 60
    add_reminder(text, due, bot)
    return f"已设提醒：{time.strftime('%Y-%m-%d %H:%M', time.localtime(due))} {text}"

# ---- 真网页搜索：DuckDuckGo html 端点，零 key 零依赖 ----
def web_search(query, limit=5):
    # html 端点常被验证码拦，lite 端点稳；解析 result-link + result-snippet
    url = "https://lite.duckduckgo.com/lite/?q=" + urllib.parse.quote(query)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    page = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
    hits = re.findall(r'href="([^"]+)" class=.result-link.>(.*?)</a>.*?'
                      r"class='result-snippet'[^>]*>(.*?)</td>", page, re.S)
    if not hits:  # 兜底 html 端点格式
        hits = re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?'
                          r'class="result__snippet"[^>]*>(.*?)</a>', page, re.S)
    out = []
    for href, title, snip in hits[:limit]:
        clean = lambda t: html.unescape(re.sub(r"<[^>]+>", "", t)).strip()
        real = urllib.parse.parse_qs(urllib.parse.urlparse(html.unescape(href)).query).get("uddg", [href])[0]
        out.append(f"- {clean(title)}\n  {clean(snip)}\n  {real}")
    return "\n".join(out) or "没有搜到结果"

# ---- 对话历史持久化：每 bot 一个 json，重启不丢 ----
def _hist_path(bot_id): return os.path.join(data_dir(), f"history-{bot_id}.json")
def load_history(bot_id):
    try: return json.load(open(_hist_path(bot_id), encoding="utf-8"))
    except Exception: return []
def append_history(bot_id, role, text):
    hist = load_history(bot_id)
    hist.append({"role": role, "text": text, "ts": time.time()})
    json.dump(hist[-200:], open(_hist_path(bot_id), "w", encoding="utf-8"), ensure_ascii=False)

# ---- 审批门：这些工具执行前必须用户点头（OpenMausBot approve 机制） ----
NEEDS_APPROVAL = {"file_write", "python_exec", "composio_execute", "mcp_call"}

class ApprovalGate:
    """包一层工具执行：危险工具先问，批准才放行。demo 里用回调模拟 UI 弹窗。"""
    def __init__(self, approve_fn):
        self.approve_fn = approve_fn
        self.log = []
    def check(self, tool: str, args: dict) -> bool:
        if tool not in NEEDS_APPROVAL:
            return True
        set_status(getattr(self, "bot_id", _active_bot), "waiting")
        try: ok = self.approve_fn(tool, args)
        finally: set_status(getattr(self, "bot_id", _active_bot), "thinking")
        self.log.append({"tool": tool, "approved": ok})
        return ok

def make_backend():
    """有 SEA_API_KEY 走真模型；没有走 Mock，离线也能演示流程。"""
    if os.getenv("USE_SHIRONE") == "1":  # 作者自用中转，默认关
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
        self.memory = MemoryEngine(root=os.path.join(data_dir(), f"memory-{bot_id}"))
        self.gate = ApprovalGate(approve_fn); self.gate.bot_id = bot_id
        self.skills = SKILLS
        self.agent = ReActAgent(make_backend(), memory=self.memory,
                                name=self.name, config=AgentConfig(max_steps=6))
    def build_task(self, text: str) -> str:
        return (self.persona + "\n硬约束：涉及用户的个人信息、偏好、历史约定、此前提到过的任何事实，"
                "必须先调用 memory_search 查询。查询为空时明确回答「我这边没有相关记录」，严禁凭推测作答。"
                "\n额外工具：remind(text, minutes) 设提醒；web_search(query) 真网页搜索；"
                "browse(url) 打开网页读正文；mcp_call(server, tool, arguments) 调 MCP 工具（须审批）。"
                + ("\n可用技能（任务匹配时按其提示词做）：\n" + "\n".join(
                    f"- {sk['name']}：{sk['description']} {sk['prompt']}" for sk in self.skills)
                   if self.skills else "")
                + f"\n用户说：{text}")
    def chat(self, text: str) -> str:
        global _active_gate, _active_bot; _active_gate = self.gate; _active_bot = self.bot_id
        append_history(self.bot_id, "user", text)
        set_status(self.bot_id, "thinking")
        try: traj = self.agent.run(self.build_task(text))
        finally: set_status(self.bot_id, "idle")
        reply = getattr(traj, "final_answer", None) or str(traj)
        append_history(self.bot_id, "bot", reply)
        return reply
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
_active_gate = None; _active_bot = "xiaoman"
def _gated_run_tool(tool, **args):
    if _active_gate is not None and not _active_gate.check(tool, args):
        return f"用户未批准执行 {tool}，已取消。"
    if tool == "remind":
        return remind(bot=_active_bot, **args)
    if tool in ("web_search", "search"):  # search 接真网页搜索，不再是占位
        try: return web_search(args.get("query", ""))
        except Exception as e: return f"[搜索失败] {e}"
    if tool == "browse":
        try: return browse(args.get("url", ""))
        except Exception as e: return f"[打开网页失败] {e}"
    if tool == "mcp_call":
        try:
            from mcp_client import mcp_call
            return mcp_call(args.get("server", ""), args.get("tool", ""), args.get("arguments"))
        except Exception as e: return f"[MCP 调用失败] {e}"
    if tool == "composio_execute":
        return str(composio_execute(args.get("tool_slug", ""), args.get("arguments")))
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

# ---- Harness 钩子：执行前拦密钥/受保护路径，执行后记日志 ----
import re as _re, time as _time
_SECRET_PAT = _re.compile(r"(sk-[A-Za-z0-9]{16,}|Bearer\s+[A-Za-z0-9._-]{16,}|password\s*=\s*\S+)", _re.I)
_PROTECTED = (".env", ".ssh", "id_rsa", "credentials")
TOOL_LOG = []
def hook_check(tool, args):
    s = str(args)
    if tool in ("file_write", "python_exec") and _SECRET_PAT.search(s):
        return "钩子拦截：参数含密钥样式，拒绝执行。"
    if tool == "file_write" and any(p in str(args.get("path", "")) for p in _PROTECTED):
        return "钩子拦截：受保护路径，拒绝写入。"
    return None

_orig_gated = _gated_run_tool
def _hooked_run_tool(tool, **args):
    blocked = hook_check(tool, args)
    if blocked:
        TOOL_LOG.append({"tool": tool, "blocked": True, "ts": _time.time()})
        return blocked
    out = _orig_gated(tool, **args)
    TOOL_LOG.append({"tool": tool, "blocked": False, "ts": _time.time()})
    return out
_react.run_tool = _hooked_run_tool

# ---- 记忆退休：dreaming 离线整理 ----
def dream(bot_id="xiaoman"):
    """合并重复、旧条目标 retired。返回统计。"""
    import json as _json
    root = os.path.join(data_dir(), f"memory-{bot_id}")
    path = os.path.join(root, "items.json")
    if not os.path.exists(path):
        return {"bot": bot_id, "total": 0, "retired": 0}
    items = _json.load(open(path, encoding="utf-8"))
    if isinstance(items, dict):
        items = items.get("items", [])
    seen, retired = {}, 0
    for it in items:
        text = (it.get("text") or it.get("content") or "").strip()
        key = text[:40]
        if key in seen and text:
            it["status"] = "retired"; retired += 1
        else:
            seen[key] = it; it.setdefault("status", "current")
    _json.dump(items, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return {"bot": bot_id, "total": len(items), "retired": retired}
