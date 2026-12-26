# Alma 融合说明

形态参考 [yetone/alma](https://github.com/yetone/alma)：每个 agent 一个聊天、
显示哪个 agent 需要你、自有 agent 带 skills、MCP、内置浏览器、本地记忆。
只借产品形态，不借代码（本仓库内核是 mnemo，外壳自写）。

## 借了什么

- **Bot 状态**：侧边栏每 bot 状态点（空闲灰 / 思考中黄 / 等审批红闪），
  后端 `/status` 接口，聊天进行中变思考中、审批挂起变等审批。
- **Skills**：`skills/` 目录每技能一个 `.md`（名称 + 说明 + 提示词），
  启动加载，bot 任务前缀注入可用技能清单。自带写作润色、代码审查、日常规划。
- **MCP**：`mcp_client.py` 标准库 stdio JSON-RPC 客户端
  （initialize / tools/list / tools/call），配置 `mcp.example.json`，
  `mcp_call` 工具走审批门。每次调用起新进程、用完即关，不做长连接池。
- **内置浏览器**：`browse(url)` 抓网页正文（urllib + html.parser 去标签），
  限 http/https、20 秒超时、512KB 大小上限、正文截断 8000 字。
- **本地记忆**：本来就有（每 bot 独立四层记忆），与 Alma 同路。

## 没借什么

- 桌面 / 移动端应用：这里只有网页外壳 + 命令行，不打包 Electron/移动端。
- Relay 中继 / 多设备同步：数据只在本机，不经中继服务器。
- 云电脑 / 沙箱桌面：审批是工具级，批准即信任，不做隔离桌面。
- 账号体系与多用户：单机单人，无登录。

## 边界

browse 抓的是静态 HTML，JS 渲染的页面拿不到正文；MCP 只支持 stdio
传输，不支持 HTTP/SSE 远程 server；skills 是提示词注入，不是可执行插件，
技能里写的东西模型不一定照做。
