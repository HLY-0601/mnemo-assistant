# 架构

自己的 agent 内核，装进 OpenMausBot 的产品形态。一句话：**拿壳装脑**。

```
┌─────────────────────────── 外壳（本仓库） ───────────────────────────┐
│  web.py          侧边栏 bot 名册 + 聊天 + 审批弹窗 + 提醒 toast     │
│  assistant.py    bot 名册 / 人格 / 审批门 / 提醒 / 搜索 / 历史      │
│                  ShironeBackend / Composio 工具                     │
└──────────────────────────────┬───────────────────────────────────────┘
                               │ chat(text)
┌──────────────────────────────▼───────────────────────────────────────┐
│  sea/（vendored mnemo 内核，见 sea/VENDOR.md）                        │
│  agent/react.py    ReAct 循环：想一步 → 调工具 → 看结果，最多 6 步  │
│  agent/tools.py    calculator / python_exec / file_write /          │
│                    file_read / search / memory_search /             │
│                    memory_remember / finish                          │
│  memory/           四层记忆引擎，每 bot 独立目录（物理隔离）          │
│  model/            API / Mock / numpy / HF 后端，可换零件             │
└──────────────────────────────────────────────────────────────────────┘
                               │
              模型：中转站 / 任意 OpenAI 兼容接口 / Mock 离线
```

## 为什么这样分

- OpenMausBot 强在产品形态（多 bot、审批、本地优先），底下跑的是别人的
  agent（Claude/Codex）；mnemo 有自己的内核和记忆，没有外壳。
- 融合 = 借形态、装自己的脑。记忆、审批、工具执行都在自己进程里，
  没有双写记忆，没有沙箱冲突。
- 代价：放弃云电脑面板（每 bot 一台真虚拟机）。本机无嵌套虚拟化跑不了，
  demo 阶段用本地文件/日志面板代替，容器版是后续选项。
- Composio 连接可选接入：多一层第三方明文 + 收费，换现成应用连接器。

## 一次对话的路径

1. `web.py` 收到消息 → `Assistant.chat()` 拼人格前缀 + 先查再答硬约束。
2. `ReActAgent.run()` 循环：模型输出工具调用 JSON → `run_tool` 执行 →
   结果回喂，直到 `finish` 或步数上限（6）。
3. 工具执行被审批门包装：`file_write` / `python_exec` / `composio_execute`
   先挂起，网页弹窗，批准才真执行（见 [approval.md](approval.md)）。
4. 涉及用户私有事实时，提示词硬约束先 `memory_search`，查空答「没有相关记录」。
5. 对话历史落 `data/history-<bot>.json`，记忆落 `data/memory-<bot>/`。

## 目录

| 路径 | 内容 |
|---|---|
| `assistant.py` | bot 名册、审批门、提醒、搜索、历史、模型后端选择 |
| `web.py` | 零依赖网页外壳（标准库 ThreadingHTTPServer） |
| `sea/` | vendored mnemo 内核（agent/memory/model） |
| `docs/` | 本文档集 |
| `examples/` | 示例对话与配置 |
| `tests.py` | 4 项离线断言 |
