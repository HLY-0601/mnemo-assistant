"""最小 MCP 客户端：标准库 stdio JSON-RPC，零依赖。

连一个 MCP server 子进程：initialize 握手 -> tools/list -> tools/call。
配置格式见 mcp.example.json（mcpServers: 名称 -> command/args/env）。
每次 mcp_call 起一个新进程、用完即关，简单可靠，不做长连接池。
"""
from __future__ import annotations
import json, os, subprocess

class MCPClient:
    def __init__(self, command, env=None, timeout=30):
        self.timeout = timeout
        e = dict(os.environ); e.update(env or {})
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=e)
        self._id = 0
    def _send(self, obj):
        self.proc.stdin.write(json.dumps(obj) + "\n"); self.proc.stdin.flush()
    def _rpc(self, method, params=None):
        self._id += 1; rid = self._id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError(f"MCP server 退出，未回复 {method}")
            msg = json.loads(line)
            if msg.get("id") == rid:
                if "error" in msg:
                    raise RuntimeError(f"MCP {method} 失败: {msg['error']}")
                return msg.get("result", {})
    def initialize(self):
        r = self._rpc("initialize", {"protocolVersion": "2024-11-05",
            "capabilities": {}, "clientInfo": {"name": "mnemo-assistant", "version": "0.1"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return r
    def list_tools(self):
        return self._rpc("tools/list").get("tools", [])
    def call_tool(self, name, arguments=None):
        return self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
    def close(self):
        try:
            self.proc.stdin.close(); self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()
    def __enter__(self): self.initialize(); return self
    def __exit__(self, *a): self.close()

def load_mcp_config(path=None):
    path = path or os.getenv("MCP_CONFIG") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "mcp.json")
    try:
        return json.load(open(path, encoding="utf-8")).get("mcpServers", {})
    except Exception:
        return {}

def mcp_call(server, tool, arguments=None, config_path=None):
    """mcp_call 工具入口：按配置起 server，调用一个工具，返回文本结果。"""
    cfg = load_mcp_config(config_path).get(server)
    if not cfg:
        return f"未配置 MCP server: {server}（见 mcp.example.json）"
    cmd = [cfg["command"]] + list(cfg.get("args", []))
    with MCPClient(cmd, env=cfg.get("env")) as c:
        r = c.call_tool(tool, arguments)
    parts = [p.get("text", "") for p in r.get("content", []) if p.get("type") == "text"]
    return "\n".join(parts) or json.dumps(r, ensure_ascii=False)
