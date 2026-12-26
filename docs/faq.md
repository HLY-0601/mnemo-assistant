# FAQ

**clone 下来怎么跑？**
`pip install -r requirements.txt`（numpy + requests），然后
`python web.py` 打开 http://127.0.0.1:8765，或
`python assistant.py xiaoman` 命令行。没模型 key 时自动 Mock 离线演示。

**Mock 是什么？**
`sea/model/mock.py` 的模拟后端，只验流程（工具调用、审批、记忆），
回答不是真模型。接真模型见 README「接模型（三档）」。

**为什么默认走作者的中转站？**
作者自用配置（`USE_SHIRONE=1`）。别人没有这个中转，设
`USE_SHIRONE=0` + `SEA_API_KEY` 走任意 OpenAI 兼容接口即可。

**记忆存在哪？会上传吗？**
本机 `data/memory-<bot>/`，不进仓库。调模型时召回内容随提示词发出，
经中转站则中转商可见明文；直连厂商则只到厂商。

**和 OpenMausBot 什么关系？**
只借产品形态（多 bot 名册、审批、本地优先），不含其代码。
内核是作者自己的 mnemo-sonnet-agent。没有云电脑面板。

**能加新 bot 吗？**
`assistant.py` 的 `BOTS` 字典加一项（name/role/color/persona），
重启即出现在侧边栏，记忆目录自动建。

**审批弹窗没出现？**
只有 file_write / python_exec / composio_execute 触发。模型没调这些
工具就不会弹。120 秒不点自动拒绝。

**测试怎么跑？要花钱吗？**
`python tests.py`，离线 Mock，4 项断言，不花钱。CI 同样跑这个。
