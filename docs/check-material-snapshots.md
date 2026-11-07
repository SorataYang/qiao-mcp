# 检算材料完整快照

`manage_check_material` 使用基础模型覆盖值接口，要求本地 SDK 提供专用读取方法且
桌面声明 `check_material_snapshot=1`。锁定的 qtmodel 2.9.3 仍可能拒绝历史路由；
不能通过移除保护参数或调用当前检算窗口接口来绕过。

`action="set"` 需要完整 `definition`：已有材料的 `index/name`、原生
`kind/standard/model`、`elastic_modulus`、全部 `properties` 与 `parameters`。
从桌面导出或完整快照获取输入，保留零值、非活动字段及自定义曲线 X/Y 点。
`action="reset"` 只需明确 `index`，只移除检算覆盖值，基础材料不删除。

工具先核对写入与读取方法，再在模型实例守卫内执行命令及一次 `update_model()`。
提交后逐字段核对完整定义；reset 核对指定覆盖值已不存在。
返回 `data={"index": ..., "overridden": ..., "definition": ...}`，reset 的定义为 null。
这不代表已完成规范计算或工程算法验证。

独立读回使用：

```json
{"api_object":"cdb","method":"get_check_material_snapshots","kwargs":{}}
```

将上面参数传给 `call_qtmodel_api`。此查询只要求模型读取权限，不打开或修改
CSAN 窗口，不提交模型。读回失败时工具明确报告写入已经提交并要求先查询核对；
调用者不能自动重放 set/reset。其他尚未开放的检算工况、箍筋及配筋工具不受本能力声明覆盖。

Windows 验证分别保存离线测试、真实 HTTP/MCP 请求与响应、原生 BFMD 表、
导出脚本和保存重开证据；不沿用 macOS 历史测试数量作为当前结果。
