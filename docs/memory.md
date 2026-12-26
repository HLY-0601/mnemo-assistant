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

## 冲突消解的现状（如实说明）

改口「现在改喝美式」后，模型能答美式并注明旧偏好已改——但消解发生在
**推理时**：存储层新旧条目都保留，没有 supersede 标记。记忆量小
（几十条）时模型判得准；过百条后判错概率上升，届时需在存储层补
supersede/失效标记。这是已知欠账，不是已完成功能。

## 数据在哪

全部在本机 `data/` 下（已 .gitignore，不进仓库）。删掉对应目录即删记忆。
经第三方中转站调用模型时，记忆内容会随提示词过中转商明文——敏感数据
请直连模型厂商。
