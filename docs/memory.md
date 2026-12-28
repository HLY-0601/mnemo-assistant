# 四层记忆

内核 `sea/memory/memory_engine.py` 的 `MemoryEngine`，每 bot 一个独立
root 目录（`data/memory-<bot>/`），物理隔离：小满存的，工程师查不到
（tests.py 第 2 项验证）。

## 四层

| 层 | 枚举 | 装什么 |
|---|---|---|
| working | `MemoryLayer.WORKING` | 当前任务上下文 |
| episodic | `MemoryLayer.EPISODIC` | 发生过的事 |
| semantic | `MemoryLayer.SEMANTIC` | 事实与偏好（remember 默认层） |
| procedural | `MemoryLayer.PROCEDURAL` | 怎么做事的技能/流程 |

配套：`vector_index.py` 向量索引、`embedder.py` 嵌入（哈希嵌入零依赖，
可换 sentence-transformers）、`skill_library.py` 技能库、
`temporal_graph.py` 时序事实图。

## 召回是语义的，不是原词命中

问「开会前推荐喝什么」，能联想到存过的茶饮偏好。`recall(query, top_k)`
按向量相似度取，`build_context(query)` 把召回拼进提示词。

## 先查再答（治幻觉）

涉及用户个人信息、偏好、历史约定时，`assistant.py` 的任务前缀硬约束：
必须先调 `memory_search`；查空明确答「我这边没有相关记录」，严禁推测。
没有这条时模型会直接编（实测编过一整套找回 Wi-Fi 密码的教程）。

## 冲突消解（存储层已补）

条目带 `status`（current/superseded/retired）、`source`、
`supersedes`/`superseded_by` 互链。写入带 `conflict_key`
（`Assistant.remember(text, conflict_key="drink")`）时，同 kind+key 的
旧 current 自动标 superseded，`recall` 默认只返回 current，
`include_superseded=True` 可查历史。写入走结构化校验：类型/来源/时间
必填，密钥样式拒绝落盘。

短板：没带 conflict_key 的旧条目不会自动标记，仍靠模型推理消解；
不做语义自动冲突检测。细节见 [reliability.md](reliability.md)。

## 数据在哪

全部在本机 `data/` 下（已 .gitignore，不进仓库）。删掉对应目录即删记忆。
经第三方中转站调用模型时，记忆内容会随提示词过中转商明文——敏感数据
请直连模型厂商。
