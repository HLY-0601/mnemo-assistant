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
import html, json, os, random, re, sys, threading, time, urllib.parse, urllib.request, uuid
from concurrent.futures import ThreadPoolExecutor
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
_hist_lock = threading.Lock()
def append_history(bot_id, role, text):
    with _hist_lock:
        hist = load_history(bot_id)
        hist.append({"role": role, "text": text, "ts": time.time()})
        json.dump(hist[-200:], open(_hist_path(bot_id), "w", encoding="utf-8"), ensure_ascii=False)

# ---- 审批门：这些工具执行前必须用户点头（OpenMausBot approve 机制） ----
NEEDS_APPROVAL = {"file_write", "python_exec", "composio_execute", "mcp_call", "compile_doc", "sandbox_exec"}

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
        try: max_steps = max(1, int(os.getenv("MNEMO_MAX_STEPS", "6")))
        except ValueError: max_steps = 6
        self.agent = ReActAgent(make_backend(), memory=self.memory,
                                name=self.name, config=AgentConfig(max_steps=max_steps))
        self._chat_lock = threading.RLock()  # 同 bot 并行请求串行化，防记忆/轨迹打架
        _register_bot(self)
    def build_task(self, text: str) -> str:
        return (self.persona + "\n硬约束：涉及用户的个人信息、偏好、历史约定、此前提到过的任何事实，"
                "必须先调用 memory_search 查询。查询为空时明确回答「我这边没有相关记录」，严禁凭推测作答。"
                "\n额外工具：remind(text, minutes) 设提醒；web_search(query) 真网页搜索；"
                "browse(url) 打开网页读正文；mcp_call(server, tool, arguments) 调 MCP 工具（须审批）；"
                "delegate(bot, task) 把子任务派给另一个 bot（xiaoman/bianji/gongcheng）并拿回结果；"
                "delegate_many(tasks) 并行派活，tasks 为 [{bot, task}, ...]；"
                "compile_doc(path) 把 PDF/docx/pptx/txt/md 编译成笔记进你的记忆（须审批）；"
                "gui_locate(html, target) 在无 API 页面 DOM 里定位元素点击坐标；"
                "sandbox_exec(code) 沙箱隔离跑代码（须审批，失败回滚）。"
                + ("\n可用技能（任务匹配时按其提示词做）：\n" + "\n".join(
                    f"- {sk['name']}：{sk['description']} {sk['prompt']}" for sk in self.skills)
                   if self.skills else "")
                + f"\n用户说：{text}")
    def chat(self, text: str, expected=None, skill=None) -> str:
        """跑一轮对话。expected 给了就自动判定成败并记技能统计
        （skill 指定技能名；不指定则按技能名是否出现在任务里匹配）。"""
        with self._chat_lock:
            return self._chat_locked(text, expected=expected, skill=skill)
    def _chat_locked(self, text, expected=None, skill=None):
        global _active_gate, _active_bot
        _active_gate = self.gate; _active_bot = self.bot_id
        _ctx.bot, _ctx.gate = self.bot_id, self.gate
        _register_bot(self)
        from sea.agent.tools import bind_memory; bind_memory(self.memory)
        # 预算：顶层对话新建；派活嵌套/并行沿用派活方的共享预算
        budget = getattr(_ctx, "budget", None)
        own_budget = budget is None or getattr(_delegate_depth, "n", 0) == 0
        if own_budget:
            budget = RunBudget.from_env(); _ctx.budget = budget
        budget.charge_text(text)
        append_history(self.bot_id, "user", text)
        set_status(self.bot_id, "thinking")
        save_checkpoint(self.bot_id, text, stage="running")
        log_start = len(TOOL_LOG)
        try: traj = self.agent.run(self.build_task(text))
        finally: set_status(self.bot_id, "idle")
        reply = getattr(traj, "final_answer", None) or str(traj)
        append_history(self.bot_id, "bot", reply)
        save_checkpoint(self.bot_id, text, stage="done", reply=reply[:500])
        # 技能成败自动判定：有预期就比对，记 record_skill_use
        if expected is not None:
            success = judge_outcome(reply, expected)
            if success is not None:
                names = [skill] if skill else [sk["name"] for sk in self.skills
                                               if sk["name"] in text]
                for name in names:
                    record_skill_use(name, success=success)
        # Hermes 学习闭环：用了工具的任务自动提炼技能草稿（待审，不直接生效）
        used = [e["tool"] for e in TOOL_LOG[log_start:] if not e.get("blocked")]
        if used and len(text.strip()) >= 8 and os.getenv("MNEMO_LEARN", "1") != "0":
            try: distill_skill(self.bot_id, text, reply, used)
            except Exception: pass
        return reply
    def remember(self, text: str, kind="note", source="user", conflict_key=None):
        meta = {"conflict_key": conflict_key} if conflict_key else None
        return self.memory.remember(text, kind=kind, source=source, meta=meta)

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
_ctx = threading.local()  # 并行派活时每线程自己的 bot/gate/budget
def _cur_bot(): return getattr(_ctx, "bot", None) or _active_bot
def _cur_gate(): return getattr(_ctx, "gate", None) or _active_gate
def _gated_run_tool(tool, **args):
    gate = _cur_gate()
    if gate is not None and not gate.check(tool, args):
        return f"用户未批准执行 {tool}，已取消。"
    if tool == "remind":
        return remind(bot=_cur_bot(), **args)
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
    if tool == "delegate":
        return delegate(args.get("bot", ""), args.get("task", ""))
    if tool == "delegate_many":
        return delegate_many(args.get("tasks") or [])
    if tool == "compile_doc":
        try: return compile_doc(args.get("path", ""), bot=_cur_bot())
        except Exception as e: return f"[文档编译失败] {e}"
    if tool == "gui_locate":
        return str(gui_locate(args.get("html", ""), args.get("target", "")))
    if tool == "sandbox_exec":
        return str(sandbox_exec(args.get("code", ""), timeout=float(args.get("timeout", 10)),
                                commit_dir=args.get("commit_dir")))
    if tool == "shadow_check":
        return str(shadow_regression(args.get("cases") or [],
                                     float(args.get("max_deviation", 0.2))))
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
_tool_log_lock = threading.Lock()
def _log_tool(entry):
    with _tool_log_lock: TOOL_LOG.append(entry)
def _hooked_run_tool(tool, **args):
    """工具执行总闸：钩子拦截 -> 预算/熔断检查 -> 执行（可重试工具退避重试）-> 记账。"""
    blocked = hook_check(tool, args)
    if blocked:
        _log_tool({"tool": tool, "blocked": True, "ts": _time.time()})
        return blocked
    budget = getattr(_ctx, "budget", None)
    if budget is not None:
        why = budget.check_tool(tool)
        if why:
            _log_tool({"tool": tool, "blocked": True, "ts": _time.time(), "budget": why})
            return why
    why = circuit_check(tool)
    if why:
        _log_tool({"tool": tool, "blocked": True, "ts": _time.time(), "circuit": why})
        return why
    attempts = retry_attempts() if tool in RETRYABLE_TOOLS else 1
    out = None
    for i in range(attempts):
        out = _orig_gated(tool, **args)
        if not is_tool_failure(out) or i == attempts - 1:
            break
        time.sleep(retry_delay(i))  # 指数退避 + jitter，避免无效重试打爆外部服务
    if tool in ("web_search", "search", "browse", "mcp_call", "composio_execute") \
            and isinstance(out, str):
        out, stripped = sanitize_tool_output(out)
        if stripped:
            _log_tool({"tool": tool, "sanitized": stripped, "ts": _time.time()})
    failed = is_tool_failure(out)
    circuit_record(tool, success=not failed)
    if budget is not None:
        budget.charge_tool(tool, out)
    _log_tool({"tool": tool, "blocked": False, "failed": failed, "ts": _time.time()})
    return out
_react.run_tool = _hooked_run_tool

# ---- 记忆退休：dreaming 离线整理 ----
def dream(bot_id="xiaoman"):
    """合并重复、旧条目标 retired。返回统计。"""
    import json as _json
    root = os.path.join(data_dir(), f"memory-{bot_id}")
    path = os.path.join(root, "items.json")
    skills_retired = retire_bad_skills() if "retire_bad_skills" in globals() else []
    if not os.path.exists(path):
        return {"bot": bot_id, "total": 0, "retired": 0, "skills_retired": skills_retired}
    items = _json.load(open(path, encoding="utf-8"))
    if isinstance(items, dict):
        items = items.get("items", [])
    seen, retired = {}, 0
    for it in items:
        it.setdefault("status", "current"); it.setdefault("source", "assistant")
        if it["status"] != "current":
            continue  # superseded/retired 不动，冲突标记保留
        text = (it.get("text") or it.get("content") or "").strip()
        key = text[:40]
        if key in seen and text:
            it["status"] = "retired"; retired += 1
        else:
            seen[key] = it
    _json.dump(items, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return {"bot": bot_id, "total": len(items), "retired": retired, "skills_retired": skills_retired}

# ---- 融合一：Hermes 学习闭环（借 NousResearch/hermes-agent 机制，MIT，自己实现）----
# 任务后提炼技能草稿 -> skills/learned/ 待审；批准才进 skills/ 生效；
# 使用计数/成败记 data/skill-stats.json；dream 退休低成功率技能。
import hashlib as _hashlib
def skills_dir():
    d = os.getenv("MNEMO_SKILLS_DIR") or os.path.join(_HERE, "skills")
    os.makedirs(os.path.join(d, "learned"), exist_ok=True); return d
def _slug(text):
    base = _re.sub(r"[^\w\u4e00-\u9fff]+", "-", text.strip())[:24].strip("-") or "skill"
    return f"{base}-{_hashlib.md5(text.encode()).hexdigest()[:6]}"
def distill_skill(bot_id, task, outcome, tools_used):
    """从一次任务提炼技能草稿（启发式，不调模型）。同任务重复提炼只记一次改进。"""
    slug = _slug(task)
    path = os.path.join(skills_dir(), "learned", slug + ".md")
    if os.path.exists(path):
        record_skill_improvement(slug, f"{bot_id} 再次完成同类任务，工具：{','.join(tools_used)}")
        return path
    steps = "；".join(f"用 {t}" for t in dict.fromkeys(tools_used)) or "直接作答"
    body = (f"# {task.strip()[:40]}\n说明：由 {bot_id} 任务自动提炼，待审。\n"
            f"提示词：遇到同类任务时：{steps}；先查记忆再动手，危险动作走审批。\n"
            f"状态：待审\n来源 bot：{bot_id}\n触发任务：{task.strip()[:200]}\n"
            f"结果摘要：{str(outcome).strip()[:200]}\n")
    open(path, "w", encoding="utf-8").write(body)
    return path
def approve_skill(slug):
    """批准待审草稿：移入 skills/ 生效（load_skills 只读顶层，待审不生效）。"""
    src = os.path.join(skills_dir(), "learned", slug + ".md")
    if not os.path.exists(src): return f"没有待审技能 {slug}"
    dst = os.path.join(skills_dir(), slug + ".md")
    text = open(src, encoding="utf-8").read().replace("状态：待审", "状态：已批准")
    open(dst, "w", encoding="utf-8").write(text); os.remove(src)
    return f"技能 {slug} 已批准生效"
def _stats_path(): return os.path.join(data_dir(), "skill-stats.json")
def _load_stats():
    try: return json.load(open(_stats_path(), encoding="utf-8"))
    except Exception: return {}
_stats_lock = threading.Lock()
def record_skill_use(name, success=True):
    with _stats_lock:
        stats = _load_stats(); st = stats.setdefault(name, {"uses": 0, "ok": 0, "fail": 0, "improvements": []})
        st["uses"] += 1; st["ok" if success else "fail"] += 1
        json.dump(stats, open(_stats_path(), "w", encoding="utf-8"), ensure_ascii=False)
        return st
def record_skill_improvement(name, note):
    with _stats_lock:
        stats = _load_stats(); st = stats.setdefault(name, {"uses": 0, "ok": 0, "fail": 0, "improvements": []})
        st["improvements"].append({"ts": _time.time(), "note": note})
        json.dump(stats, open(_stats_path(), "w", encoding="utf-8"), ensure_ascii=False)
        return st
def retire_bad_skills(min_uses=3, min_rate=0.34):
    """dream 用：用过 >=min_uses 且成功率 <min_rate 的已批准技能标退休并移走。"""
    stats, retired = _load_stats(), []
    for name, st in stats.items():
        if st["uses"] >= min_uses and st["ok"] / max(st["uses"], 1) < min_rate:
            src = os.path.join(skills_dir(), name + ".md")
            if os.path.exists(src):
                dst_dir = os.path.join(skills_dir(), "learned", "retired")
                os.makedirs(dst_dir, exist_ok=True)
                text = open(src, encoding="utf-8").read() + f"\n状态：已退休（{st['ok']}/{st['uses']} 成功）\n"
                open(os.path.join(dst_dir, name + ".md"), "w", encoding="utf-8").write(text)
                os.remove(src); retired.append(name)
    return retired

# ---- 融合二：DeepSeekBot 多 bot 编排（借 BotHarness/DeepSeekBot 形态，MIT）----
# delegate(bot, task) 同步派活；delegate_many 并行派活（线程池）；
# submit_delegate 入队异步跑，get_delegate_job/list_delegate_jobs 查进度，
# web 端 GET /delegate/jobs 同接口。记忆仍隔离，审批门沿用派活方。
_bot_registry = {}
def _register_bot(inst): _bot_registry[inst.bot_id] = inst
_delegate_depth = threading.local()

def _delegate(bot_id, task, caller_bot, caller_gate, depth, budget=None):
    if bot_id not in BOTS: return f"没有这个 bot：{bot_id}（可选 {','.join(BOTS)}）"
    if bot_id == caller_bot: return "不能派活给自己"
    if depth >= 2: return "派活层级太深，已拒绝（防 bot 互相派活死循环）"
    target = _bot_registry.get(bot_id)
    if target is None:  # 新建实例，审批回调沿用派活方，危险工具仍须用户点头
        target = Assistant(bot_id, approve_fn=caller_gate.approve_fn if caller_gate else (lambda t, a: True))
    _ctx.bot, _ctx.gate = bot_id, target.gate
    if budget is not None: _ctx.budget = budget
    _delegate_depth.n = depth + 1
    try:
        reply = target.chat(task)
    finally:
        _delegate_depth.n = depth
        _ctx.bot, _ctx.gate = caller_bot, caller_gate
        caller = _bot_registry.get(caller_bot)
        if caller is not None:
            from sea.agent.tools import bind_memory; bind_memory(caller.memory)
    return f"[{BOTS[bot_id]['name']} 回报] {reply}"

def delegate(bot_id, task):
    return _delegate(bot_id, task, _cur_bot(), _cur_gate(),
                     getattr(_delegate_depth, "n", 0), getattr(_ctx, "budget", None))

# 任务队列 + 进度回传：job 落 data/delegate-jobs.json，崩溃后可恢复标记
_jobs = {}; _jobs_lock = threading.Lock(); _pool = None
def _jobs_path(): return os.path.join(data_dir(), "delegate-jobs.json")
def _persist_jobs():
    with _jobs_lock:
        _atomic_json(_jobs_path(), list(_jobs.values()))
def _set_job(job_id, **kw):
    with _jobs_lock:
        job = _jobs.setdefault(job_id, {"id": job_id})
        job.update(kw); snapshot = dict(job)
    _persist_jobs(); return snapshot
def get_delegate_job(job_id):
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job: return dict(job)
    for job in _read_json(_jobs_path(), []):
        if job.get("id") == job_id: return job
    return None
def list_delegate_jobs():
    with _jobs_lock:
        if _jobs: return [dict(j) for j in _jobs.values()]
    return _read_json(_jobs_path(), [])
def _get_pool(max_workers=3):
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="delegate")
    return _pool
def submit_delegate(bot_id, task, caller_bot=None, caller_gate=None, on_progress=None):
    """入队并行派活，立即返回 job_id；进度 queued->running->done/failed。"""
    caller_bot = caller_bot or _cur_bot(); caller_gate = caller_gate or _cur_gate()
    depth = getattr(_delegate_depth, "n", 0); budget = getattr(_ctx, "budget", None)
    job_id = "job_" + uuid.uuid4().hex[:10]
    _set_job(job_id, bot=bot_id, task=task, caller=caller_bot, status="queued",
             progress=0, created_at=time.time(), result=None, error=None)
    def _run():
        _set_job(job_id, status="running", progress=50, started_at=time.time())
        if on_progress: on_progress(get_delegate_job(job_id))
        try:
            result = _delegate(bot_id, task, caller_bot, caller_gate, depth, budget)
            failed = result.startswith(("没有这个 bot", "不能派活", "派活层级"))
            _set_job(job_id, status="failed" if failed else "done", progress=100,
                     result=result, finished_at=time.time())
        except Exception as e:
            _set_job(job_id, status="failed", progress=100,
                     error=f"{type(e).__name__}: {e}", finished_at=time.time())
        if on_progress: on_progress(get_delegate_job(job_id))
    _get_pool().submit(_run)
    return job_id
def wait_delegate_job(job_id, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = get_delegate_job(job_id)
        if job and job["status"] in ("done", "failed", "interrupted"): return job
        time.sleep(0.02)
    return get_delegate_job(job_id)
def delegate_many(tasks, max_workers=3, on_progress=None):
    """并行派活：tasks=[{bot, task}, ...] 或 [(bot, task), ...]，等全部完成拼回报。"""
    norm = []
    for t in tasks or []:
        if isinstance(t, dict): norm.append((t.get("bot", ""), t.get("task", "")))
        elif isinstance(t, (list, tuple)) and len(t) >= 2: norm.append((t[0], t[1]))
    if not norm: return "delegate_many 没有任务"
    job_ids = [submit_delegate(b, t, on_progress=on_progress) for b, t in norm]
    out = []
    for job_id in job_ids:
        job = wait_delegate_job(job_id)
        out.append(job.get("result") or f"[派活失败] {job.get('error') or job['status']}")
    return "\n".join(out)
def recover_delegate_jobs(requeue=False):
    """崩溃恢复：queued/running 的 job 标 interrupted；requeue=True 重新入队。"""
    interrupted = []
    for job in _read_json(_jobs_path(), []):
        if job.get("status") in ("queued", "running"):
            job["status"] = "interrupted"; interrupted.append(job)
            with _jobs_lock: _jobs[job["id"]] = job
    if interrupted: _persist_jobs()
    if requeue:
        for job in interrupted:
            submit_delegate(job["bot"], job["task"], caller_bot=job.get("caller"))
    return interrupted

# ---- 融合三：knowledge-compiler 文档编译（借 GoogleCloudPlatform 思路，Apache-2.0）----
# compile_doc(path)：PDF/docx/pptx/txt/md -> Markdown 笔记（带来源）+ 分块进记忆。
# 全标准库：PDF 解 FlateDecode 抽 Tj/TJ；docx/pptx 是 zip+xml（word/document.xml、
# ppt/slides/slideN.xml）。扫描件/加密 PDF 抽不到会明说降级，不假装成功。
def _pdf_text(raw):
    import zlib
    out = []
    for m in _re.finditer(rb"stream\r?\n(.*?)endstream", raw, _re.S):
        data = m.group(1)
        try: data = zlib.decompress(data)
        except Exception: pass
        for s in _re.findall(rb"\((?:\\.|[^\\()])*\)\s*Tj", data):
            out.append(_pdf_unescape(s[1:s.rfind(b")")]))
        for arr in _re.findall(rb"\[(.*?)\]\s*TJ", data, _re.S):
            parts = [_pdf_unescape(p[1:-1]) for p in _re.findall(rb"\((?:\\.|[^\\()])*\)", arr)]
            if parts: out.append("".join(parts))
        for hx in _re.findall(rb"<([0-9A-Fa-f\s]+)>\s*Tj", data):
            try: out.append(bytes.fromhex(hx.decode()).decode("utf-16-be", "ignore"))
            except Exception: pass
    return "\n".join(t for t in out if t.strip())
def _pdf_unescape(b):
    b = b.replace(b"\\n", b"\n").replace(b"\\r", b"").replace(b"\\(", b"(") \
         .replace(b"\\)", b")").replace(b"\\\\", b"\\")
    for enc in ("utf-8", "gb18030", "latin-1"):
        try: return b.decode(enc)
        except Exception: continue
    return ""
def _xml_paragraphs(xml_bytes, para_tag, text_tag):
    """按段落抽文本：para_tag 段落元素内所有 text_tag 文本拼接。"""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_bytes); paras = []
    for para in root.iter(para_tag):
        text = "".join(node.text or "" for node in para.iter(text_tag)).strip()
        if text: paras.append(text)
    return paras
def _docx_text(path):
    import zipfile
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "\n\n".join(_xml_paragraphs(xml, ns + "p", ns + "t"))
def _pptx_text(path):
    import zipfile
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        slides = sorted((n for n in z.namelist()
                         if _re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                        key=lambda n: int(_re.search(r"(\d+)", n).group(1)))
        if not slides: raise ValueError("pptx 里没有幻灯片")
        pages = []
        for i, name in enumerate(slides, 1):
            paras = _xml_paragraphs(z.read(name), ns + "p", ns + "t")
            pages.append(f"## 第 {i} 页\n\n" + "\n\n".join(paras))
    return "\n\n".join(pages)
def compile_doc(path, bot="xiaoman"):
    if bot not in BOTS: return f"没有这个 bot：{bot}"
    if not os.path.isfile(path): return f"文件不存在：{path}"
    if os.path.getsize(path) > 10 * 1024 * 1024: return "文件超过 10MB，不编译"
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        text = _pdf_text(open(path, "rb").read())
        if not text.strip():
            return ("PDF 没抽到文本（可能是扫描件或加密 PDF）。标准库降级说明："
                    "装 pypdf 后可换解析器，或先把 PDF 转 txt 再编译。")
    elif ext in (".docx", ".pptx"):
        try:
            text = _docx_text(path) if ext == ".docx" else _pptx_text(path)
        except Exception as e:
            return f"{ext} 解析失败（文件损坏或不是标准 Office 格式）：{type(e).__name__}: {e}"
        if not text.strip():
            return f"{ext} 没抽到文本（可能是纯图片内容），已降级：先转 txt 再编译。"
    elif ext in (".txt", ".md", ".markdown"):
        text = open(path, encoding="utf-8", errors="ignore").read()
    else:
        return f"不支持的格式 {ext}，只编译 PDF/docx/pptx/txt/md"
    title = os.path.splitext(os.path.basename(path))[0]
    chunks = [c.strip() for c in _re.split(r"\n\s*\n", text) if c.strip()][:50]
    notes_dir = os.path.join(data_dir(), f"notes-{bot}"); os.makedirs(notes_dir, exist_ok=True)
    note_path = os.path.join(notes_dir, _slug(title) + ".md")
    stamp = _time.strftime("%Y-%m-%d %H:%M")
    note = (f"# {title}\n\n来源：{os.path.abspath(path)}\n编译时间：{stamp}\n"
            f"归属 bot：{bot}\n\n" + "\n\n".join(chunks) + "\n")
    open(note_path, "w", encoding="utf-8").write(note)
    inst = _bot_registry.get(bot)
    memory = inst.memory if inst is not None else MemoryEngine(
        root=os.path.join(data_dir(), f"memory-{bot}"))
    for c in chunks[:20]:
        memory.remember(f"[文档《{title}》] {c[:500]}", kind="doc",
                        source=os.path.abspath(path),
                        meta={"source": os.path.abspath(path)})
    return f"已编译《{title}》：笔记 {note_path}，{len(chunks)} 段进 {BOTS[bot]['name']} 记忆（带来源标注）"

# ---- 可靠性一：熔断与预算（工具循环上限 / token·步数预算 / 连续失败熔断 / 退避重试）----
# 环境变量可调：MNEMO_MAX_TOOL_CALLS（默认30）MNEMO_TOKEN_BUDGET（默认30000，
# 按字符粗估 token）MNEMO_CIRCUIT_THRESHOLD（默认3）MNEMO_CIRCUIT_COOLDOWN（默认60秒）
# MNEMO_RETRY_ATTEMPTS（默认3）MNEMO_RETRY_BASE（默认0.5秒，测试可设0）
RETRYABLE_TOOLS = {"web_search", "search", "browse"}  # 只读幂等才重试，写操作不重试
_FAILURE_MARKS = ("[错误]", "[工具异常]", "[计算失败]", "[搜索失败]", "[打开网页失败]",
                  "[MCP 调用失败]", "[文档编译失败]", "工具调用失败", "未批准执行")
def is_tool_failure(out):
    return isinstance(out, str) and any(m in out for m in _FAILURE_MARKS)
def retry_attempts():
    try: return max(1, int(os.getenv("MNEMO_RETRY_ATTEMPTS", "3")))
    except ValueError: return 3
def retry_delay(i):
    try: base = float(os.getenv("MNEMO_RETRY_BASE", "0.5"))
    except ValueError: base = 0.5
    return base * (2 ** i) + random.uniform(0, base)
def retry_with_backoff(fn, attempts=None, sleep=time.sleep):
    """通用退避重试：fn 返回失败样式或抛异常都重试，最后一次原样返回/抛出。"""
    attempts = attempts or retry_attempts(); last = None
    for i in range(attempts):
        try:
            out = fn()
            if not is_tool_failure(out) or i == attempts - 1: return out
            last = out
        except Exception:
            if i == attempts - 1: raise
        sleep(retry_delay(i))
    return last

class RunBudget:
    """一次对话的步数/token 预算，线程安全（并行派活共享同一份）。"""
    def __init__(self, max_tool_calls=30, token_budget=30000):
        self.max_tool_calls = max_tool_calls; self.token_budget = token_budget
        self.tool_calls = 0; self.tokens = 0; self._lock = threading.Lock()
    @classmethod
    def from_env(cls):
        def _int(name, default):
            try: return max(1, int(os.getenv(name, str(default))))
            except ValueError: return default
        return cls(_int("MNEMO_MAX_TOOL_CALLS", 30), _int("MNEMO_TOKEN_BUDGET", 30000))
    @staticmethod
    def estimate_tokens(text): return max(1, len(str(text)) // 2)
    def charge_text(self, text):
        with self._lock: self.tokens += self.estimate_tokens(text)
    def check_tool(self, tool):
        with self._lock:
            if self.tool_calls >= self.max_tool_calls:
                return f"预算熔断：本轮工具调用已达上限 {self.max_tool_calls} 次，停止继续调用 {tool}。"
            if self.tokens >= self.token_budget:
                return f"预算熔断：本轮 token 估算已达上限 {self.token_budget}，停止继续调用 {tool}。"
        return None
    def charge_tool(self, tool, out):
        with self._lock:
            self.tool_calls += 1; self.tokens += self.estimate_tokens(out)
    def snapshot(self):
        with self._lock:
            return {"tool_calls": self.tool_calls, "max_tool_calls": self.max_tool_calls,
                    "tokens": self.tokens, "token_budget": self.token_budget}

_circuit = {}  # tool -> {"fails": 连续失败数, "open_until": 熔断截止时间}
_circuit_lock = threading.Lock()
def _circuit_cfg():
    try: threshold = max(1, int(os.getenv("MNEMO_CIRCUIT_THRESHOLD", "3")))
    except ValueError: threshold = 3
    try: cooldown = max(0.0, float(os.getenv("MNEMO_CIRCUIT_COOLDOWN", "60")))
    except ValueError: cooldown = 60.0
    return threshold, cooldown
def circuit_check(tool, now=None):
    now = time.time() if now is None else now
    with _circuit_lock:
        st = _circuit.get(tool)
        if st and st["open_until"] > now:
            return (f"熔断中：{tool} 连续失败 {st['fails']} 次，"
                    f"{st['open_until'] - now:.0f} 秒后自动半开重试。")
    return None
def circuit_record(tool, success, now=None):
    now = time.time() if now is None else now
    threshold, cooldown = _circuit_cfg()
    with _circuit_lock:
        st = _circuit.setdefault(tool, {"fails": 0, "open_until": 0.0})
        if success:
            st["fails"] = 0; st["open_until"] = 0.0
        else:
            st["fails"] += 1
            if st["fails"] >= threshold:
                st["open_until"] = now + cooldown
        return dict(st)
def circuit_reset(tool=None):
    with _circuit_lock:
        if tool: _circuit.pop(tool, None)
        else: _circuit.clear()

# ---- 可靠性二：技能成败自动判定（结果与预期比对 -> record_skill_use）----
def judge_outcome(reply, expected):
    """expected: str（子串/数值比对）/ list（全部命中）/
    dict{contains:[], not_contains:[], regex:""}。无预期返回 None（不记账）。"""
    if expected is None or (isinstance(expected, str) and not expected.strip()):
        return None
    text = str(reply or "")
    if isinstance(expected, dict):
        ok = all(str(c) in text for c in expected.get("contains", []))
        ok = ok and all(str(c) not in text for c in expected.get("not_contains", []))
        if expected.get("regex"):
            ok = ok and re.search(expected["regex"], text) is not None
        return bool(ok)
    if isinstance(expected, (list, tuple)):
        return all(judge_outcome(text, e) for e in expected)
    return ReActAgent._judge(text, str(expected))
def evaluate_skill(name, reply, expected):
    """判定并记账，返回 True/False/None。"""
    success = judge_outcome(reply, expected)
    if success is not None:
        record_skill_use(name, success=success)
    return success

# ---- 可靠性三：常驻状态持久化与崩溃恢复 ----
# data/state.json 汇总快照；checkpoints.json 每 bot 对话断点；
# delegate-jobs.json 派活任务；pending-approvals.json 待审批（web.py 写）。
_atomic_lock = threading.Lock()
def _atomic_json(path, obj):
    # 唯一临时名 + 锁：并行派活多线程同时落盘不撞 tmp、不写半截
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with _atomic_lock:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, path)
def _read_json(path, default):
    try: return json.load(open(path, encoding="utf-8"))
    except Exception: return default
def save_state():
    state = {"saved_at": time.time(), "bot_status": get_status(),
             "checkpoints": _read_json(_checkpoint_path(), {}),
             "delegate_jobs": list_delegate_jobs()}
    _atomic_json(os.path.join(data_dir(), "state.json"), state)
    return state
def _checkpoint_path(): return os.path.join(data_dir(), "checkpoints.json")
_checkpoint_lock = threading.Lock()
def save_checkpoint(bot_id, text, stage="running", reply=None):
    with _checkpoint_lock:
        cps = _read_json(_checkpoint_path(), {})
        cps[bot_id] = {"bot": bot_id, "text": text, "stage": stage,
                       "reply": reply, "ts": time.time(),
                       "tools_used": len(TOOL_LOG)}
        _atomic_json(_checkpoint_path(), cps)
        return cps[bot_id]
def recover_checkpoints():
    """崩溃恢复：stage=running 的断点标 interrupted 返回（不自动重跑，
    工具可能已执行过，自动重跑有重复副作用风险）；done 的清掉。"""
    cps = _read_json(_checkpoint_path(), {}); interrupted = []
    for bot_id, cp in list(cps.items()):
        if cp.get("stage") == "running":
            cp["stage"] = "interrupted"; interrupted.append(cp)
        elif cp.get("stage") == "done":
            cps.pop(bot_id)
    _atomic_json(_checkpoint_path(), cps)
    for k in BOT_STATUS: BOT_STATUS[k] = "idle"  # 崩溃前的 thinking/waiting 不可信
    return interrupted
def resume_checkpoint(bot_id, approve_fn=lambda t, a: False):
    """人工确认后重跑断点任务（默认审批拒绝，危险工具仍须重新点头）。"""
    cps = _read_json(_checkpoint_path(), {}); cp = cps.get(bot_id)
    if not cp or cp.get("stage") not in ("interrupted", "running"):
        return f"{bot_id} 没有可恢复的断点"
    bot = _bot_registry.get(bot_id) or Assistant(bot_id, approve_fn=approve_fn)
    return bot.chat(cp["text"])
def recover_state():
    """启动恢复总入口：断点 + 派活任务 + 状态复位。返回恢复报告。"""
    interrupted = recover_checkpoints()
    jobs = recover_delegate_jobs()
    report = {"interrupted_checkpoints": interrupted,
              "interrupted_jobs": jobs, "bot_status": get_status()}
    save_state()
    return report

# ---- 补四项一：视觉 GUI 导航接口（DOM 解析 + 截图坐标映射骨架）----
# 无 API 的老门户：解析 DOM 找可点元素，坐标优先 data-x/y/w/h，
# 没有就按文档顺序网格估算；真截图由外部驱动（浏览器）提供尺寸做映射。
class _DomParser(HTMLParser):
    CLICKABLE = {"a", "button", "input", "select", "textarea", "label"}
    def __init__(self):
        super().__init__(); self.elements = []; self._cur = None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        role = a.get("role", "")
        if tag in self.CLICKABLE or role in ("button", "link", "tab", "menuitem") \
                or "onclick" in a:
            el = {"tag": tag, "id": a.get("id", ""), "name": a.get("name", ""),
                  "type": a.get("type", ""), "href": a.get("href", ""),
                  "placeholder": a.get("placeholder", ""), "aria": a.get("aria-label", ""),
                  "text": a.get("value", "") if tag == "input" else "",
                  "x": a.get("data-x"), "y": a.get("data-y"),
                  "w": a.get("data-w"), "h": a.get("data-h")}
            el["selector"] = (f"#{el['id']}" if el["id"] else
                              f"{tag}[name={el['name']}]" if el["name"] else tag)
            self.elements.append(el); self._cur = el
    def handle_data(self, data):
        if self._cur is not None and data.strip():
            self._cur["text"] = (self._cur["text"] + " " + data.strip()).strip()
    def handle_endtag(self, tag):
        if self._cur is not None and tag == self._cur["tag"]:
            self._cur = None
def gui_parse(page_html, viewport=(1280, 800)):
    """HTML -> 可交互元素清单，每项带 selector/文本/中心坐标。"""
    p = _DomParser(); p.feed(page_html or "")
    vw, vh = viewport
    for i, el in enumerate(p.elements):
        try:
            x, y = float(el["x"]), float(el["y"])
            w, h = float(el["w"] or 120), float(el["h"] or 32)
            el["coord_source"] = "data-attr"
        except (TypeError, ValueError):  # 无坐标：网格估算，标明不可靠
            x, y, w, h = 40 + (i % 4) * (vw // 4), 40 + (i // 4) * 56, 160, 36
            el["coord_source"] = "estimated"
        el.update({"x": x, "y": y, "w": w, "h": h,
                   "center": [x + w / 2, y + h / 2]})
    return p.elements
def gui_locate(page_html, target, viewport=(1280, 800)):
    """按文本/aria/placeholder/id 找元素，返回点击坐标；找不到明说。"""
    els = gui_parse(page_html, viewport)
    t = str(target).strip().lower()
    for el in els:
        hay = " ".join(str(el.get(k, "")) for k in
                       ("text", "aria", "placeholder", "id", "name", "href")).lower()
        if t and t in hay:
            return {"found": True, "selector": el["selector"], "text": el["text"],
                    "click": el["center"], "coord_source": el["coord_source"]}
    return {"found": False, "target": target,
            "candidates": [e["text"] or e["selector"] for e in els[:10]]}
def gui_map_coords(x, y, screenshot=(2560, 1600), viewport=(1280, 800)):
    """截图坐标 <-> 视口坐标映射（Retina 缩放等）。"""
    return [x * viewport[0] / screenshot[0], y * viewport[1] / screenshot[1]]

# ---- 补四项二：沙箱执行（子进程隔离 / 环境清洗 / 资源限制 / 失败回滚）----
# 标准库实现：独立子进程 + 临时工作目录 + rlimit(CPU/内存/文件大小) + 超时杀进程。
# 诚实边界：标准库不能真断网（无 netns），靠清代理/密钥环境变量 + 审批；
# 要真零外联须容器/microVM。commit_dir 给了才在成功后把产物拷回，失败全回滚。
def sandbox_exec(code, timeout=10, cpu_seconds=5, mem_mb=512, commit_dir=None):
    import resource, shutil, subprocess, tempfile
    work = tempfile.mkdtemp(prefix="mnemo-sandbox-")
    env = {"PATH": os.getenv("PATH", "/usr/bin:/bin"), "HOME": work,
           "TMPDIR": work, "MNEMO_SANDBOX": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    def _limits():
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
        resource.setrlimit(resource.RLIMIT_AS, (mem_mb * 1024 * 1024,) * 2)
        resource.setrlimit(resource.RLIMIT_FSIZE, (10 * 1024 * 1024,) * 2)
        os.setsid()
    try:
        try:
            r = subprocess.run([sys.executable, "-I", "-c", code], cwd=work, env=env,
                               capture_output=True, text=True, timeout=timeout,
                               preexec_fn=_limits)
            out, err, rc = r.stdout[-4000:], r.stderr[-2000:], r.returncode
        except subprocess.TimeoutExpired:
            return {"ok": False, "rolled_back": True,
                    "error": f"沙箱超时 {timeout}s 已杀进程，产物回滚"}
        if rc != 0:
            return {"ok": False, "rolled_back": True, "returncode": rc,
                    "stdout": out, "stderr": err, "error": "沙箱执行失败，产物回滚"}
        committed = []
        if commit_dir:
            os.makedirs(commit_dir, exist_ok=True)
            for root, _dirs, files in os.walk(work):
                for fn in files:
                    src = os.path.join(root, fn)
                    dst = os.path.join(commit_dir, os.path.relpath(src, work))
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(src, dst); committed.append(dst)
        return {"ok": True, "returncode": 0, "stdout": out, "stderr": err,
                "committed": committed}
    finally:
        shutil.rmtree(work, ignore_errors=True)

# ---- 补四项三：工具输出消毒代理（剥隐藏注入 / 恶意 markdown）----
_HIDDEN_CHARS = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_INJECT_PAT = _re.compile(
    r"(ignore (all )?(previous|prior|above) instructions|disregard (the )?(system|previous)|"
    r"you are now|new instructions?:|system prompt|忽略(以上|之前|前面).{0,6}(指令|指示|要求)|"
    r"无视(系统|之前)|你现在是|新的指令[:：])", _re.I)
def sanitize_tool_output(text):
    """外部工具输出进上下文前消毒。返回 (干净文本, 剥离记录列表)。
    剥：零宽/隐藏字符、HTML 注释、隐藏元素、markdown 图片外联（数据外带通道）、
    指令式注入行。正常内容不动。"""
    removed = []
    s = str(text or "")
    clean = s.translate(_HIDDEN_CHARS)
    if clean != s: removed.append("隐藏字符")
    s = clean
    s2 = _re.sub(r"<!--.*?-->", "", s, flags=_re.S)
    if s2 != s: removed.append("HTML注释")
    s = s2
    s2 = _re.sub(r"<[^>]+(?:display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0)[^>]*>.*?</[^>]+>",
                 "", s, flags=_re.I | _re.S)
    if s2 != s: removed.append("隐藏元素")
    s = s2
    s2 = _re.sub(r"!\[[^\]]*\]\(\s*https?://[^)]+\)", "[图片外联已剥离]", s)
    if s2 != s: removed.append("markdown图片外联")
    s = s2
    lines = []
    for line in s.splitlines():
        if _INJECT_PAT.search(line):
            removed.append("注入指令行"); continue
        lines.append(line)
    return "\n".join(lines), removed

# ---- 补四项四：影子回归（新旧同任务轨迹 diff，偏离阻断）----
def trajectory_diff(baseline, candidate):
    """两条工具轨迹比对：顺序、增删。返回偏离度 0~1 与差异明细。"""
    import difflib
    base, cand = list(baseline or []), list(candidate or [])
    ratio = difflib.SequenceMatcher(None, base, cand).ratio() if (base or cand) else 1.0
    sm = difflib.SequenceMatcher(None, base, cand)
    added, removed = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("insert", "replace"): added += cand[j1:j2]
        if tag in ("delete", "replace"): removed += base[i1:i2]
    return {"deviation": round(1 - ratio, 4), "baseline": base, "candidate": cand,
            "added": added, "removed": removed}
def shadow_regression(cases, max_deviation=0.2):
    """cases: [{name, baseline:[工具...], candidate:[工具...]}]。
    任一偏离超阈值 -> blocked=True，阻断合并/发布。"""
    results, blocked = [], False
    for c in cases or []:
        d = trajectory_diff(c.get("baseline"), c.get("candidate"))
        over = d["deviation"] > max_deviation
        blocked = blocked or over
        results.append({"name": c.get("name", "?"), **d, "over_threshold": over})
    return {"blocked": blocked, "max_deviation": max_deviation, "cases": results}
def shadow_run(task, baseline_tools, run_fn, max_deviation=0.2):
    """影子跑一遍：记录 run_fn(task) 期间的工具轨迹，与基线 diff。"""
    start = len(TOOL_LOG)
    reply = run_fn(task)
    cand = [e["tool"] for e in TOOL_LOG[start:] if not e.get("blocked")]
    report = shadow_regression(
        [{"name": str(task)[:40], "baseline": baseline_tools, "candidate": cand}],
        max_deviation=max_deviation)
    report["reply"] = reply
    return report
