# Sable Host 融合

mnemo-assistant 是脑：ReAct、四层记忆、多 bot、审批、工具。
sable-host 是宿主加壳：Aru Host 运行时、手机配对、凭证管理、Web 分发，已有 OpenAI 兼容流式端点，只做文本转发不桥接工具。

## 接法

mnemo 做 provider，sable-host 做壳。

1. 起 mnemo：`python web.py`，网关在 `http://127.0.0.1:8765/v1`（`/v1/models` 列三 bot，`/v1/chat/completions` 支持流式 SSE）。
2. sable-host 里配置 provider profile 指向该地址，模型填 bot 名：xiaoman / bianji / gongcheng。
3. 记忆和审批留在 mnemo Python 进程，sable-host 不碰状态，单一权威源，不双写。

## 取舍

- Sable 前端只看到最终文本，看不到 ReAct 中间步骤；审批弹窗在 mnemo 网页，120 秒超时自动拒绝。
- Node 加 Python 双进程，HTTP 边界清晰。
- 手机配对等 Host 能力按需用，demo 阶段只用 Web 壳和 provider 管理。
