# 视觉 GUI / 沙箱 / 消毒 / 影子回归

对应 12 个 Agent 工程项目里此前缺的四项，自己实现，不搬上游代码。

## 视觉 GUI 导航（gui_parse / gui_locate / gui_map_coords）
无 API 老门户：解析 DOM 找可交互元素（a/button/input/select/role/onclick），
坐标优先元素 data-x/y/w/h，没有就按文档顺序网格估算并标 `estimated`。
截图坐标与视口坐标互映射。诚实边界：这是接口骨架，真截图与点击要接浏览器驱动；
估算坐标不可靠，data-attr 或真驱动回读才可信。

## 沙箱执行（sandbox_exec，须审批）
独立子进程 + 临时工作目录 + 环境清洗（密钥/代理变量不带入）+
rlimit CPU/内存/文件大小 + 超时杀进程。成功才把产物拷到 commit_dir，
失败/超时全回滚。诚实边界：标准库不能真断网（无 netns），
真零外联要容器/microVM；当前靠环境清洗 + 审批门。

## 工具输出消毒（sanitize_tool_output）
web_search/browse/mcp/composio 输出进上下文前自动过：
剥零宽隐藏字符、HTML 注释、display:none 隐藏元素、
markdown 图片外联（数据外带通道）、指令式注入行。剥离记录进 TOOL_LOG。

## 影子回归（trajectory_diff / shadow_regression / shadow_run）
新旧版本同任务比工具轨迹，偏离度超阈值（默认 0.2）blocked 阻断。
shadow_run 记录一次运行的真实工具轨迹与基线 diff。
