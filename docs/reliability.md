# 可靠性补齐（熔断 / 评测 / 记忆存储层 / 并行派活 / 文档编译 / 常驻恢复）

桌面端与 Sable 真机验证按用户决定不做。其余六项如下，tests.py 14–19 项、
evals.py 18 题覆盖。

## 1. 熔断与预算

工具执行总闸 `_hooked_run_tool`：钩子拦截 → 预算/熔断检查 → 执行 → 记账。

- 步数预算：`MNEMO_MAX_STEPS`（默认 6）ReAct 步数上限；
  `MNEMO_MAX_TOOL_CALLS`（默认 30）每轮对话工具调用上限。
- token 预算：`MNEMO_TOKEN_BUDGET`（默认 30000），按字符粗估
  （len//2），任务文本与工具输出都计入；超限返回「预算熔断」不再调用。
  并行派活共享同一份 `RunBudget`（线程安全计数）。
- 连续失败熔断：同一工具连续失败 `MNEMO_CIRCUIT_THRESHOLD`（默认 3）次
  熔断 `MNEMO_CIRCUIT_COOLDOWN`（默认 60 秒），期间直接拒绝并报剩余秒数；
  成功一次清零（半开恢复）。
- 退避重试：只读幂等工具（web_search/search/browse）失败重试
  `MNEMO_RETRY_ATTEMPTS`（默认 3）次，指数退避 + jitter
  （`MNEMO_RETRY_BASE` 默认 0.5 秒）。写操作不重试，防重复副作用。

## 2. 评测扩容与技能自动判定

- evals.py 从 5 题扩到 18 题，临时数据目录跑，不污染真实记忆。
- `judge_outcome(reply, expected)`：expected 可为字符串（子串/数值边界
  比对，42≠420）、列表（全部命中）、dict（contains/not_contains/regex）。
- `evaluate_skill(name, reply, expected)` 判定后记 `record_skill_use`。
- `Assistant.chat(text, expected=..., skill=...)`：给了预期就自动判定记账；
  不指定 skill 时按技能名是否出现在任务文本里匹配。无预期不记账，
  不拿猜测污染成功率。`dream()` 据此退休低成功率技能。

## 3. 记忆存储层

- 冲突标记：条目带 `status`（current/superseded/retired）、`source`、
  `supersedes`/`superseded_by` 互链。写入时 meta 带 `conflict_key`
  （同 kind+conflict_key 旧 current 自动标 superseded），或显式传
  `supersedes=<旧 id>`。`recall` 默认只返回 current，
  `include_superseded=True` 可查历史。`dream()` 不动 superseded。
- 写入结构化校验 `validate_memory_record`：文本/类型 kind/来源 source/
  时间 ts 必填且合法，密钥样式（sk-/Bearer/password=/api_key= 等）
  拒绝落盘。旧数据无 status/source 时读入默认 current/assistant。
- 短板：冲突只在显式 conflict_key/supersedes 时标记，不做语义自动
  冲突检测——没带 key 的旧偏好仍是 current，靠模型推理消解。

## 4. 并行派活

- `delegate_many(tasks)` 线程池并行派多个 bot，等全部完成拼回报；
  工具层同名可用，tasks 为 `[{bot, task}, ...]`。
- `submit_delegate(bot, task)` 入队立即返回 job_id；
  `get_delegate_job(id)` / `list_delegate_jobs()` 查进度
  （queued→running→done/failed，progress 0/50/100），
  web 端 `GET /delegate/jobs`（`?id=` 查单个）同接口；
  `on_progress` 回调推送状态变化。
- 隔离：每线程自己的 bot/gate/budget 上下文，记忆绑定改线程本地，
  并行不串话；同 bot 并行请求串行化。审批门沿用派活方，嵌套上限 2。

## 6. 文档编译补全

`compile_doc` 支持 PDF/docx/pptx/txt/md，全标准库：docx 读
`word/document.xml`、pptx 按页序读 `ppt/slides/slideN.xml`
（zip + XML 解析，段落级抽文本）。损坏文件、纯图片文档、扫描件/
加密 PDF 抽不到文本时明说降级（转 txt 或装 pypdf），不假装成功。
不支持 xlsx、旧版 .doc/.ppt、docx 表格结构还原（只抽段落文本）。

## 7. 常驻恢复

- 状态落盘（原子写）：`data/state.json` 汇总快照、
  `data/checkpoints.json` 每 bot 对话断点（running/done）、
  `data/delegate-jobs.json` 派活任务、`data/pending-approvals.json` 待审批。
- `recover_state()` 启动恢复：running 断点标 interrupted（不自动重跑，
  工具可能已执行，自动重跑有重复副作用；`resume_checkpoint(bot)`
  人工确认后重跑，危险工具重新审批）；queued/running 的 job 标
  interrupted（`recover_delegate_jobs(requeue=True)` 可重新入队）；
  bot 状态复位 idle。
- 待审批恢复 `web.recover_pending_approvals()`：旧进程等待线程已消失，
  过截止标 timeout、未过标 interrupted，工具一律不执行（安全默认），
  回复拼「审批超时，操作已取消」的可读文本逻辑不变。
- web.py 启动时自动跑恢复并打印报告。
