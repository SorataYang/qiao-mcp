# SDK 版本与测试契约

发布锁使用正式 qtmodel 2.9.8；独立候选 SDK 必须按 wheel 安装或导入验证，
不能以可编辑源码的通过结果代替发布包验收。测试同时核对安装元数据和
`qtmodel.__version__`，二者不一致会失败。

同一版本号也可能对应不同源码构建。测试 develop 时须记录受测提交、wheel
来源及哈希，在独立环境安装实际 wheel，并使用 `uv run --no-sync` 防止被发布锁
替换。develop 的通过结果不改变 0.7.0 的正式依赖锁，也不能替代正式包测试。

`test_sdk_develop_compatibility.py` 按真实签名区分扩展钢束参数和报告快照：
新包验证完整载荷、一次提交及能力守卫；旧包验证明确拒绝和零请求/零提交，
不因方法缺失跳过。正式 2.9.8 和受测 develop wheel 必须分别运行，覆盖两条路径。
查询测试保留真实 SDK 解析后的新字段；预应力测试验证 Pa 数值原样透传。

`reviewed_qtmodel_version` 明确列出已核对的 2.9.3、2.9.5、2.9.6、2.9.7、2.9.8
及 2.9.9 候选，不按方法缺失自动跳过，也不把未知后续版本视为已经支持。
`legacy_qtmodel` 仅区分 2.9.3 的施工阶段/运行时契约；`snapshot_qtmodel` 单独
区分 2.9.7 起新增的总体/施工设置、活载追踪、配筋读回和 AASHTO 末轴标记。
旧包拒绝这些接口时，同时断言没有写入或 UPDATE；测试通过不代表功能可用。

新包的载荷测试验证完整字段和恰好一次提交，实际可用性另由真实 SDK 能力守卫
验证。完整轨道设置、完整配筋替换在桌面缺少对应能力时必须返回 `API_NOT_OPEN`，
不能发送写入或提交。独立配筋读回/删除能力不等于完整替换支持。
HS20 末轴标记的序列化成功不代表原生求解输入导出已支持。

阶段删除在 2.9.5/2.9.6 要求 `construction_stage_definition=1`；未声明时保留
`STAGE_DEFINITION_UNAVAILABLE`、原始异常和 `executed=False`，没有删除或 UPDATE。
2.9.7/2.9.8 恢复独立删除路由，仍由桌面检查依赖，拒绝时不提交。
国际 DTO 在旧 SDK 使用兼容适配器；明确声明 `STRICT_JSON_COMMANDS` 的新 SDK
使用公开方法。两条路径都保留验证、实例/状态守卫及不重放不确定写入的行为。

PowerShell 使用独立环境运行与 CI 相同的离线范围：

```powershell
$env:UV_PROJECT_ENVIRONMENT = "D:\Coding\MCP\artifacts\qiao-locked-tests"
uv sync --locked --all-extras --dev
uv run --no-sync pytest tests/ --ignore=tests/test_end_to_end.py -q -ra
Remove-Item Env:UV_PROJECT_ENVIRONMENT
```

HTTP 模拟、软件包和 stdio 检查不等于桌面实机、保存重开或工程算法验收。
原有需要服务端/特定数据的跳过项应单独记录，不能计为验收通过。
