# MCPB 构建与验收边界

```powershell
uv run --no-sync python scripts/build_mcpb.py
```

在已安装开发依赖的环境运行。脚本固定使用 `@anthropic-ai/mcpb@2.1.2`，
需要 Node.js/npm 和 uv。CI 的 MCPB 作业固定 Node 24.18.0、uv 0.12.5；
项目 `.python-version` 随包携带，目前为 Python 3.11。

输出 `dist/mcpb/qiao-mcp-<版本>.mcpb`、相邻 `.sha256` 和 `verification.json`。
`--output-dir` 可另选目录，`--smoke-timeout` 控制安装与握手时限（默认 300 秒）。
`--tag v<版本>` 额外校验标签，`--no-smoke` 只打包，不能通过 Release 附件校验。
脚本保留每次独立的 `smoke-*` 目录以供排查；这些环境不应随产物发布。

校验包括 manifest/项目/锁文件版本、完整文件清单、逐字节源码一致、ZIP 路径、
Python 版本和 SDK 导入来源；随后在包内新环境安装锁定依赖，验证 MCP 握手、
三个发现工具、分页后的 156 项操作、schema、断连诊断及非法参数错误通道。
发布锁仍是 qtmodel 2.9.3。开发环境可编辑安装的 2.9.5 不会进入包内环境，
完整总体/施工/轨道设置等新契约不会因此自动出现在发布包中。
旧 SDK 的拒绝检查与新版成功检查见 `tests/README.md`。
SDK 的连接诊断仍会扫描本机候选端口；若发现正在运行的桥通，断连检查会失败，
不会关闭该进程。请在独立环境执行此检查，不能把失败解释为安装失败。

## CI 与发布

现有质量检查成功后，Windows、macOS、Linux 各自构建、校验并启动独立 MCP
服务，上传 `mcpb-windows`、`mcpb-macos`、`mcpb-linux` 三份 artifact。
runner 统一关闭 Git 自动换行转换，使包内源码可与标签 checkout 逐字节比较。
这三种平台检查均不启动桥通或 Claude Desktop，不验收模型写入与求解。

`v*` 标签流程在 Python 包发布成功后，下载同一 workflow 的三份 artifact。
`scripts/check_mcpb_release.py` 重新核对全部包、版本/标签、SHA256、平台及
成功握手报告，任一缺失或不符就拒绝；验证完成前不生成待发布附件。
取 Linux 作业已经验证的通用源码包，附上校验文件及三平台报告，不重新打包。
GitHub Release 命令要求标签已存在，不覆盖既有 Release/附件；重复发布需人工核对。
仓库中的 workflow 配置不代表已实际跑过远程矩阵或已发布。

## Windows 宿主仍需单独验收

`server.type=uv` 依赖宿主对 MCPB v0.4 uv 类型的支持。打包和 stdio 检查不能
代替 Claude Desktop 的实际导入安装、首次启动、用户地址配置保持、升级、卸载，
也不能代替连接指定构建桥通后的真实操作。报告始终明确
`host_installation_verified=false`，不表示进入任何官方扩展目录。

宿主验收应保留安装前后配置与版本、扩展日志、实际桥通进程路径/版本/端口、
独立实验模型请求响应和文件往返证据。遇到认证或宿主工具限制时记录具体阻塞。
未完成这些步骤前，不能将跨平台 CI 成功写成 Windows 桌面安装验收通过。
