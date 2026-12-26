# Vendored 内核说明

本目录 `sea/` 复制自 [HLY-0601/mnemo-sonnet-agent](https://github.com/HLY-0601/mnemo-sonnet-agent)
的 `sea/` 包，版本为作者本地 clone 的实际 HEAD `c89ffc2`
（远端 main 后有宣传页提交，未包含在此）。

包含：`agent/`（ReAct 循环、工具、提示词）、`memory/`（四层记忆引擎、
向量索引、技能库、时序图）、`model/`（API / Mock / numpy / HF 后端、
级联路由）、`types.py`、`util.py`。

未包含：`evolution/`、`fusion/`、`orch/`（进化闭环与编排，demo 不用）。

依赖：Python 3.10+、numpy（记忆向量索引）。`model/api.py` 用真 API 时
需要 requests；HF 后端需要 transformers/peft，不用可不装。

许可与主仓库一致，见根目录 LICENSE。更新内核时整目录重新复制并改本文件版本号，
不要在 vendored 副本里散改逻辑——改动应回 mnemo-sonnet-agent 上游做。
