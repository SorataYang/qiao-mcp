# 节点合并确认

`merge_nodes` 的 `accept_warnings` 默认为 `false`，用于节点合并造成的荷载或支承叠加。
核对输入影响后才显式设为 `true`；几何及坐标系限制保持。分组合并通过
`call_qtmodel_api(api_object="mdb", method="merge_node_groups", kwargs=...)` 使用同一确认参数。

新版本地 SDK 要求桌面声明 `node_merge_confirmation=1`，旧桌面不会收到合并请求。
发布锁中的 qtmodel 2.9.3 不支持新确认参数，明确请求该参数时 MCP 拒绝且不写入；
默认调用仍沿用该版本 SDK 的能力，不能计为新版桌面契约验收。
依赖及锁文件没有因此升级。

默认拒绝、参数错误或响应丢失后不重试、不发送 `UPDATE`。
成功操作只提交一次，随后读回节点、荷载、支承和连接关系，不在 MCP 中补值。
桌面的确认回调仅属于当前界面操作，自动化请求不等待弹窗。
