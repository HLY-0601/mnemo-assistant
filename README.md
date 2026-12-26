# Mnemo 个人助理

结论：OpenMausBot 的壳能装自己的内核。代价是放弃云电脑面板，Composio 连接可选接入，收益是没有双写记忆、没有沙箱冲突——记忆、审批、工具执行都在自己进程里。

内核是 mnemo-sonnet-agent（vendored from main @ c89ffc2，本地 clone 的实际版本），外壳借 OpenMausBot 的多 bot 名册与审批形态。

mnemo-sonnet-agent 内核 + OpenMausBot 产品形态。

运行：
- 命令行：python assistant.py xiaoman（或 bianji / gongcheng）
- 网页：python web.py 打开 http://127.0.0.1:8765
- 接真模型（三档开关）：
- 默认 USE_SHIRONE=1：走作者的中转站 deepseek-v4.1-flash（别人没有这个中转用不了，见下）
- USE_SHIRONE=0 且设 SEA_API_KEY：走任意 OpenAI 兼容接口（DeepSeek 官方等），SEA_MODEL 指定模型名
- 都不设：Mock 离线演示，只验流程不花钱

文件：assistant.py 内核与 bot 名册、审批门；web.py 侧边栏聊天外壳。

## 防护边界（如实说明）
- 审批是工具级：file_write 与 python_exec 执行前须批准，未批准不执行（已验证拒绝后文件不落盘）。
- 批准 python_exec 后，代码内部的写文件不再二次审批——批准即信任这段代码。
- 记忆冲突消解目前发生在模型推理时（新旧条目都保留，模型判断新者为准），存储层未做 supersede 标记；记忆量大后需补。
- 涉及用户私有事实时，提示词硬约束先查 memory_search，查空明确答「没有相关记录」。
- 模型经第三方中转站调用时，中转商可见明文；敏感数据请直连模型厂商。

- Composio：设 COMPOSIO_API_KEY（项目 key）后可用 composio_execute 调外部应用工具，执行走审批门；敏感应用（邮箱/日历）连接前先确认。

## 功能清单
- 多 bot 名册：小满（日常）/ 编辑（写作）/ 工程师（代码），各有人格、头像色块、独立四层记忆，互不串话
- 审批门：file_write / python_exec / composio_execute 执行前须批准，网页端弹窗确认（120 秒超时自动拒绝），未批准不执行
- 先查再答：涉及用户私有事实先 memory_search，查空明确答「没有相关记录」
- 提醒/定时：remind 工具存 data/reminders.json，网页每 5 秒轮询，到期弹提示（只弹一次）
- 真网页搜索：web_search / search 走 DuckDuckGo lite 端点，零 key 零依赖
- 对话历史持久化：每 bot 存 data/history-<bot>.json（最近 200 条），重启回显不丢
- 模型三档开关：中转站 / 任意 OpenAI 兼容接口 / Mock 离线
- 测试：python tests.py（审批拒绝、记忆隔离、先查再答、提醒存取 4 项，离线不花钱）
