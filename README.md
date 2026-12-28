# Mnemo 个人助理

[![CI](https://github.com/HLY-0601/mnemo-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/HLY-0601/mnemo-assistant/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MITNC--1.0-green)

自己的 agent 内核，装进 OpenMausBot 的产品形态。

三个 bot 像联系人一样排在侧边栏：小满管日常、编辑管写作、工程师管代码。每人有人格、独立记忆，互不串话。写文件、跑代码、调外部工具前弹窗审批，你点头才执行。

内核是 [mnemo-sonnet-agent](https://github.com/HLY-0601/mnemo-sonnet-agent)（ReAct 循环 + 四层记忆），外壳借 OpenMausBot 的多 bot 名册与审批形态、Alma 的状态/skills/MCP/内置浏览器形态。记忆、审批、工具执行都在自己进程里，没有双写记忆，没有沙箱冲突。代价是放弃云电脑面板；Composio 连接可选接入。

![界面](screenshot.png)

## 运行

```bash
pip install -r requirements.txt   # numpy + requests，内核已 vendor 在 sea/
python assistant.py xiaoman       # 命令行，或 bianji / gongcheng
python web.py                     # 网页，打开 http://127.0.0.1:8765
python tests.py                   # 23 项离线测试
python evals.py                   # 18 题固定评测
```


## 接模型

| 档位 | 设置 | 说明 |
|---|---|---|
| 任意接口 | `SEA_API_KEY` + `SEA_API_BASE` | OpenAI 兼容接口（DeepSeek 官方等），`SEA_MODEL` 指定模型 |
| 本地模型 | `SEA_API_BASE=http://localhost:11434/v1` | Ollama 等本地推理，全离线 |
| Mock | 都不设 | 离线演示，只验流程不花钱 |

## 功能

- **多 bot 名册**：小满 / 编辑 / 工程师，各有人格、头像色、独立四层记忆
- **审批门**：file_write / python_exec / composio_execute 执行前须批准，网页弹窗确认，120 秒超时自动拒绝
- **先查再答**：涉及你的私有事实先查记忆，查空明确答「没有相关记录」，不编
- **提醒**：说「明早 9 点提醒我开会」，到期网页弹窗（只弹一次）
- **真网页搜索**：DuckDuckGo lite，零 key 零依赖
- **历史持久化**：每 bot 对话存本地，重启回显不丢
- **Composio**：设 `COMPOSIO_API_KEY` 后可调外部应用工具，执行走审批
- **Bot 状态**（Alma 式）：侧边栏状态点，空闲 / 思考中 / 等审批，哪个 agent 需要你一眼可见
- **Skills**（Alma 式）：`skills/*.md` 每技能一文件，自带写作润色 / 代码审查 / 日常规划，任务自动注入
- **MCP 客户端**（Alma 式）：标准库 stdio JSON-RPC 连 MCP server，配置见 `mcp.example.json`，调用走审批
- **内置浏览器**（Alma 式）：`browse(url)` 抓网页正文，限 http/https、超时与大小上限
- **学习闭环**（Hermes 式）：任务后自动提炼技能草稿到 `skills/learned/` 待审，
  批准才生效；使用计数记成败，`dream()` 退休低成功率技能
- **多 bot 派活**（DeepSeekBot 式）：`delegate(bot, task)` 把子任务派给另一个 bot
  并拿回结果，记忆仍隔离、危险工具审批不变，嵌套上限 2 防死循环；
  `delegate_many` 线程池并行派活，`submit_delegate` 入队 + 进度查询
  （`GET /delegate/jobs`）
- **文档编译**（knowledge-compiler 式）：`compile_doc(path)` 把
  PDF/docx/pptx/txt/md 编译成带来源标注的 Markdown 笔记并分块进
  对应 bot 记忆（走审批，标准库解析，扫描件明说降级）
- **熔断与预算**：工具调用/token 预算上限、连续失败熔断（冷却后半开）、
  只读工具指数退避重试，环境变量可调
- **评测与技能判定**：evals 18 题；`chat(expected=...)` 结果与预期
  自动比对记技能成败，低成功率技能 dream 退休
- **记忆存储层**：冲突 current/superseded 标记互链、召回默认只给
  current；写入校验类型/来源/时间必填、密钥样式拒绝落盘
- **常驻恢复**：断点/派活任务/待审批落盘，崩溃后恢复标记
  interrupted（不自动重跑防重复副作用），待审批超时安全取消
- **视觉 GUI 导航**：`gui_locate(html, target)` DOM 解析定位点击坐标，截图坐标映射
- **沙箱执行**：`sandbox_exec(code)` 子进程隔离、资源限制、失败回滚（须审批）
- **工具输出消毒**：搜索/浏览/MCP 输出自动剥隐藏注入与图片外联
- **影子回归**：新旧轨迹 diff，偏离超阈值阻断
- **OpenAI 兼容接口**：`/v1/models` + `/v1/chat/completions`（含 SSE 流式），
  三个 bot 当三个模型，Sable 等聊天前端填自定义服务地址即可直连

## Sable 融合

[Sable](https://github.com/HLY-0601/sable) 是成熟的纯静态聊天前端
（命令面板、Markdown 渲染、会话导出），mnemo 是后端。融合不改 Sable 代码：
`python web.py` 起后端后，Sable 设置里选「自定义服务」，
地址填 `http://127.0.0.1:8765/v1`、Key 填任意非空字符串、
模型填 `xiaoman` / `bianji` / `gongcheng`，三个 bot 就成了三个模型。
审批弹窗仍只在 mnemo 网页，配置步骤与边界见 [docs/sable-fusion.md](docs/sable-fusion.md)。

## 防护边界（如实说明）

- 审批是工具级：批准 python_exec 后，代码内部写文件不再二次审批。批准即信任这段代码。
- 记忆冲突存储层已做 supersede 标记，但只在显式 conflict_key/supersedes 时触发；没带 key 的旧条目仍靠模型推理消解，不做语义自动冲突检测。
- 模型经第三方中转站调用时，中转商可见明文。敏感数据请直连模型厂商。
- 敏感应用（邮箱 / 日历）连 Composio 前先确认范围。

## 架构与文档

外壳（bot 名册 / 审批 / 网页）+ vendored mnemo 内核 `sea/`
（agent / memory / model，来源与版本见 [sea/VENDOR.md](sea/VENDOR.md)），
clone 下来装好依赖直接跑，不依赖作者本地仓库。

- [架构](docs/architecture.md) — 分层图、一次对话的路径、为什么这样分
- [四层记忆](docs/memory.md) — 隔离、先查再答、冲突消解现状
- [审批门](docs/approval.md) — 哪些工具要批、工具级边界
- [Composio](docs/composio.md) — 可选连接、项目 key 坑
- [Alma 融合](docs/alma-fusion.md) — 借了什么、没借什么
- [Sable 融合](docs/sable-fusion.md) — Sable 前端直连 mnemo 后端的配置与边界
- [三项融合](docs/hermes-deepseekbot-knowledge-fusion.md) — Hermes 学习闭环 / 多 bot 派活 / 文档编译，借了什么、短板在哪
- [可靠性补齐](docs/reliability.md) — 熔断预算 / 评测判定 / 记忆存储层 / 并行派活 / docx·pptx / 常驻恢复
- [GUI/沙箱/消毒/影子回归](docs/gui-sandbox-sanitize-shadow.md) — 四项补齐与诚实边界

- [FAQ](docs/faq.md)

## 文件

`assistant.py` bot 名册与审批门；`web.py` 网页外壳；`sea/` vendored 内核；
`examples/` 示例对话与配置；`tests.py` 测试；`docs/` 文档。

## 设计

界面按 [DESIGN.md](DESIGN.md) 令牌实现：干净浅色极简（白底、浅灰侧边栏、细边框、单一主色、大留白），含无障碍与响应式。
