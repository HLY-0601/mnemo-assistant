# Sable 融合：Sable 当脸，mnemo 当脑

[Sable](https://github.com/HLY-0601/sable) 是纯静态聊天前端（MIT，基于
deepseek-ai/chat-demo）：命令面板、Markdown / 代码高亮 / 数学公式渲染、
深浅色、会话存 IndexedDB 可导出。它没有后端，浏览器直连任意
OpenAI 兼容接口。mnemo 有内核、记忆、审批、工具，界面简陋。
融合方式不改 Sable 代码：mnemo 后端提供 OpenAI 兼容接口，
Sable 在设置里把「自定义服务」指向它，三个 bot 就成了三个可选模型。

## 架构

```
Sable（静态页，浏览器）
  │  GET  /v1/models            测试连接、列模型
  │  POST /v1/chat/completions  stream:true，SSE 下发
  ▼
web.py（127.0.0.1:8765，标准库零依赖）
  │  model 字段选 bot，取 messages 最后一条 user 文本
  ▼
Assistant.chat() → mnemo 内核（ReAct + 四层记忆 + 工具 + 审批门）
```

- `model` 只能是 `xiaoman`（小满）/ `bianji`（编辑）/ `gongcheng`（工程师），
  未知 model 返回 OpenAI 格式的 404 `model_not_found`。
- 非流式请求返回标准 `chat.completion`；`stream:true` 返回
  `chat.completion.chunk` 的 SSE 序列并以 `data: [DONE]` 结束。
  Sable 的自定义服务固定发 `stream:true` 并要求 `text/event-stream`，
  两条路都已实现。
- 回复是整段算完后一次下发，不逐 token 流。长任务期间 Sable 显示生成中，
  这是 agent 先干活后说话的正常形态。
- 只取最后一条 user 消息：多轮上下文靠 bot 自己的记忆与历史，
  不靠 Sable 回传的 messages。Sable 侧会话与 mnemo 侧历史是两份记录。
- 接口带 CORS 头，Sable 在任意源（本地 dev、静态托管）都能跨域直连。
  服务只绑 `127.0.0.1`，不对外网开放；不校验 API Key，
  Sable 设置里 Key 填任意非空字符串即可（如 `mnemo-local`）。

## Sable 侧配置

1. 本机先起后端：`python web.py`（监听 `http://127.0.0.1:8765`）。
2. 打开 Sable，进设置，服务类型选「自定义服务」。
3. 地址填 `http://127.0.0.1:8765/v1`，API Key 填 `mnemo-local`（不校验，
   但 Sable 要求非空），模型填 `xiaoman`（或 `bianji` / `gongcheng`）。
4. 点测试连接：它请求 `GET /v1/models`，应返回 3 个模型。
5. 换 bot 就是改模型名。三个 bot 记忆互不串话。

## 边界（如实说明）

- **审批弹窗在 Sable 里看不到。** 危险工具（file_write / python_exec /
  composio_execute / mcp_call）执行前仍挂起等批准，批准入口只有 mnemo
  自己的网页 `http://127.0.0.1:8765`。用 Sable 聊天时请同时开着那个页面；
  没人批准则 120 秒后自动拒绝，工具不执行，最终回复会带
  「审批超时，操作已取消」。流式等待期间网关每 5 秒发 SSE 心跳
  （`: ping`）保连接，审批挂起时先推一条「此操作需要审批，请到
  mnemo 网页确认」提示，不会静默卡死。批准入口仍只有 mnemo 网页，
  不会被模型或前端绕过。
- 提醒到期提示只在 mnemo 网页弹，Sable 里没有。
- Bot 状态点（思考中 / 等审批）只在 mnemo 网页侧边栏，Sable 里看不到；
  等审批时 Sable 里能看到审批提示文本，但没有状态点。
- 附件、语音、联网搜索开关是 Sable 对 DeepSeek 接口的功能，
  mnemo 接口只处理文本，附件内容不会进 bot。
- CORS 放行任意源意味着本机浏览器里打开的网页理论上也能请求这个接口
  聊天（消耗你配置的模型额度）。危险工具仍有审批门兜底；
  不用时关掉 `web.py` 即可。
- Sable 代码未 vendor 进本仓库，融合只靠协议。Sable 的 MIT 许可与
  上游 deepseek-ai/chat-demo 的 LICENSE 在 Sable 仓库内保留。
