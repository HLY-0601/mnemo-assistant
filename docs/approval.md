# 审批门

危险工具执行前必须用户点头。借 OpenMausBot 的 approve 形态，实现在
框架层，不靠模型自觉。

## 哪些工具要审批

`assistant.py` 的 `NEEDS_APPROVAL = {"file_write", "python_exec", "composio_execute"}`。
其余工具（calculator、file_read、search、memory_search、remind 等）直接执行。

## 怎么接的

包装 mnemo 的 `sea.agent.react.run_tool`：命中审批名单先问回调，
未批准返回「用户未批准执行 X，已取消。」，工具根本不跑。
已验证：拒绝批准后写文件，磁盘上没有文件（tests.py 第 1 项）。

- 命令行：`input` 问 y/n。
- 网页：请求挂起，页面 1 秒轮询 `/pending` 弹窗，点批准/拒绝回
  `/approve`；120 秒没人点自动拒绝。聊天线程阻塞时轮询照常响应
  （ThreadingHTTPServer）。

## 边界（如实说明）

- **审批是工具级，不是代码级。** 批准 `python_exec` 后，代码内部写文件、
  删文件、发网络请求都不再二次审批。批准即信任这段代码，弹窗里看清
  代码再点。
- 模型可能绕开工具自己拒绝或改道——那是模型行为，不算审批失效；
  闸门保证的是「未批准，工具不执行」。
- 审批日志在 `ApprovalGate.log`（内存），不落盘。
