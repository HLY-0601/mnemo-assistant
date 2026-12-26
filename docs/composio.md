# Composio 连接（可选）

[Composio](https://composio.dev) 是现成应用连接器平台：连好 GitHub、
邮箱、日历等应用后，用统一 API 执行工具。本 demo 可选接入，
不设 key 时完全不影响其他功能。

## 接入

1. Composio 后台建项目，**Project Settings → API Keys** 建项目 key。
   注意：Sessions & API Key 页的 key 不是项目 key，REST 接口认项目 key；
   权限创建后不能改，建时把 Read All / Write All 勾全
   （尤其 tool execution 写权限，否则执行被 403）。
2. 设环境变量 `COMPOSIO_API_KEY=<项目key>`（不要写进代码或仓库）。
3. bot 调 `composio_execute(tool_slug, arguments)`，执行走审批门。

接口：`POST https://backend.composio.dev/api/v3.1/tools/execute/{tool_slug}`，
key 在 `x-api-key` 头。已实测：列工具、执行 `COMPOSIO_SEARCH_TOOLS`
返回 GitHub 工具清单。

## 先想清楚再连

- 多一层第三方：工具参数和返回都过 Composio 明文。
- 收费：免费额度外按量计。
- 敏感应用（邮箱、日历、网盘）连接前先确认授权范围，能只读就只读。
- key 泄露按已暴露处理：后台撤销重建，不要在聊天里发 key。
