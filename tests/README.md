# SDK 版本与测试结论

发布锁定环境使用 `uv.lock` 中的 qtmodel 2.9.3。Windows 联调环境使用
同级 `qtmodel-release/packages/qtmodel` 的可编辑安装，目前为 2.9.5。
两者必须分别测试；不能用本地 SDK 测试数量代表发布包能力。

`legacy_qtmodel` 只对已核对的 2.9.3 采用旧契约：AASHTO 末轴标记被拒绝，
总体/施工/轨道完整设置方法不出现在 SDK 目录，活载新增参数被签名校验拒绝，
配筋快照因缺少读回方法提前拒绝。每项同时断言没有发送模型写入或 UPDATE。
这些测试通过表示旧版本拒绝安全，不表示相关工具可用。

2.9.5 及后续版本继续执行完整成功、载荷与提交次数断言。判定依赖版本，
不按缺失方法跳过，因此新版删除接口仍会使测试失败。其他历史版本需要先
核对契约再纳入。其他测试已有的能力跳过必须单独报告，不能计为实机验收。

PowerShell 下可用独立环境验证发布锁，避免覆盖开发环境的可编辑 SDK：

```powershell
$env:UV_PROJECT_ENVIRONMENT = "D:\Coding\MCP\artifacts\qiao-locked-tests"
uv sync --locked --all-extras --dev
# 确认上一命令成功后运行，与 CI 相同的离线范围：
uv run --no-sync pytest tests/ --ignore=tests/test_end_to_end.py -q -ra
# 结束此独立测试会话前移除变量；不要对开发环境重新 sync。
Remove-Item Env:UV_PROJECT_ENVIRONMENT
```

本地 SDK 联调在开发 `.venv` 使用 `uv run --no-sync pytest -q -ra`。
HTTP 模拟测试不等同于桌面实机、持久化或工程算法验收。
