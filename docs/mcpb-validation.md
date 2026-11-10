# MCPB 验证范围

默认命令在新的目录解包，并安装锁定依赖、验证 MCP 握手、三个发现工具、156个操作、
参数拒绝和无桥通连接状态：

```powershell
uv run --no-sync python scripts/build_mcpb.py
```

冒烟目录包含中文和空格；启动参数及环境覆盖值直接取自manifest，联网模式只替换指定地址。
发布包使用`--no-editable`安装，避免Python 3.11在Windows读取含中文源码路径的`.pth`时因本机编码而退出。
验证同时要求Qiao-MCP和锁定SDK都从包内`.venv`加载，`verification.json`中的`smoke.launch`记录实际启动配置。

SDK 会扫描本机备用端口。默认脚本因此要求本机没有桥通运行；配置一个无效端口不等于隔离。
CI 保留这个离线要求，意外发现桥通时明确失败。

本机已有桥通时，可显式指定已核对的 API 地址和桌面 PID，执行联网只读检查：

```powershell
uv run --no-sync python scripts/build_mcpb.py --bridge-url http://localhost:55125/pythonForQt/ --bridge-pid 1234
```

将1234替换为实际桥通进程编号，端口以当前HTTP服务为准。脚本要求SDK实际选中的URL、
桌面服务标识和PID都匹配，备用端口连接不能替代指定目标；缺失身份或模型状态明确失败。
通过包内MCP读取模型状态，并在检查前后验证状态不变。唯一提交给建模工具的请求是
包含未知参数的无效请求，必须由参数校验拒绝，不创建节点、模型或结果。

`verification.json` 记录 `smoke.mode`、连接诊断、模型状态、包内Python及SDK导入来源。
联网报告不能替代三平台离线CI证据，Release门禁仍拒绝联网报告。
`--no-smoke`仅打包，不能同时传入联网目标；不计为协议验证。

包内始终使用发布锁定SDK，不会自动带入同级editable SDK。因此包内支持状态要独立核对，
本地新SDK通过不表示发布包也支持新接口。任何冒烟通过均不代表Claude Desktop实际安装、
配置保持、升级/卸载、宿主权限或官方目录收录已验收。
