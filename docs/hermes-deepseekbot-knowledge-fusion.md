# 三项融合：Hermes 学习闭环 / DeepSeekBot 多 bot 编排 / knowledge-compiler 文档编译

借机制不搬代码：Hermes（NousResearch/hermes-agent，MIT）、
DeepSeekBot（BotHarness/DeepSeekBot，MIT）、
knowledge-compiler（GoogleCloudPlatform/knowledge-compiler，Apache-2.0），
实现都在 `assistant.py` 末尾三节，自己写的。

## 1. Hermes 学习闭环

- 任务后自动提炼：`chat()` 发现本轮用了工具且任务不短时，
  `distill_skill()` 启发式（不调模型）生成技能草稿存 `skills/learned/`，
  标「状态：待审」。待审草稿不被 `load_skills()` 加载，不直接生效。
  `MNEMO_LEARN=0` 可关；`MNEMO_SKILLS_DIR` 可换技能目录（测试用）。
- 批准生效：`approve_skill(slug)` 把草稿移入 `skills/` 顶层，之后任务自动注入。
- 使用计数与改进：`record_skill_use(name, success)` /
  `record_skill_improvement(name, note)` 记 `data/skill-stats.json`
  （uses/ok/fail/improvements）；同类任务重复提炼自动记一条改进。
- 退休坏技能：`dream()` 顺带 `retire_bad_skills()`——用过 3 次以上且
  成功率低于 34% 的已批准技能移入 `skills/learned/retired/` 并标注。
- 短板：提炼是模板启发式，不是模型总结；技能成败目前靠调用方记录，
  没有自动判定任务成败。真模型接入后可让模型写草稿正文，审批环节不变。

## 2. DeepSeekBot 多 bot 编排

- `delegate(bot, task)` 工具：当前 bot 把子任务派给另一个 bot
  （xiaoman/bianji/gongcheng），结果以「[名字 回报] …」回传。
- 记忆仍隔离：目标 bot 用自己的记忆目录；`chat()` 开跑前
  `bind_memory(self.memory)`，派活结束恢复派活方绑定，不串话。
- 审批不变：目标 bot 新建时沿用派活方的审批回调；它调
  file_write/python_exec 等危险工具照样弹窗等用户点头。
  `delegate` 本身不走审批（只是转交一句话）。
- 防死循环：不能派给自己，嵌套深度上限 2。
- 短板：同步串行派活，没有并行派多个 bot、没有任务队列和进度回传。

## 3. knowledge-compiler 文档编译

- `compile_doc(path)` 工具（走审批）：PDF/txt/md 编译成 Markdown 笔记
  存 `data/notes-<bot>/`，带来源路径与编译时间；正文分段（上限 50 段）
  前 20 段进对应 bot 记忆，条目标 `kind=doc`、meta 带 source，可召回。
- PDF 只用标准库：解 FlateDecode 流、抽 Tj/TJ 文本算子。
  扫描件、加密 PDF、复杂字体编码抽不到文本时明说降级，
  提示装 pypdf 换解析器或先转 txt，不假装成功。
- 限制：文件上限 10MB；不支持 docx/pptx（knowledge-compiler 本体支持，
  这里没搬依赖）。
