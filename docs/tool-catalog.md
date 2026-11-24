# 工具发现与兼容目录

`domains` 模式列出 15 个领域工具，完整覆盖原有 153 项操作。
先选择领域，再在 `request.operation` 中选择具体操作，其余字段使用原操作的参数。
每个操作的完整说明、必填项、默认值、单位和嵌套 Schema 都随目录发布。
完整 Schema 仍然较大；这次组织调整主要减少客户端需要选择的并列入口。

## 默认按需发现

0.7.0 默认 `QIAO_MCP_CATALOG_LAYOUT=discovery`，初始目录仅包含搜索、
读取定义和执行三个入口。无需任何特定客户端的动态工具加载支持，也不改变每个连接的目录。

1. `search_operations(query="节点", limit=10)`：中英文关键词、精确操作名；
   可用领域名称筛选；按 `next_offset` 翻页，空 query 可遍历全部操作。
2. `get_operation_schema(operation="create_nodes")`：获取原始完整参数/输出 Schema、
   默认值、单位、说明与副作用；定义存在不代表当前桌面版本支持。
3. `execute_operation(operation="create_nodes", arguments={"node_data":[[0,0,0]]})`：
   使用原始字段执行。原操作有 request 时保持嵌套，不添加领域的 operation 字段。

首次使用先查 `check_qiaotong_connection`、`get_model_status`。
未知操作、额外字段与无效参数仍报错；执行仍进入原处理器和状态守卫。
执行入口可能读写模型或返回图片，因此采用保守的副作用提示且不声明统一输出 Schema。
读取定义可取得精确的操作级注解与输出 Schema。搜索返回分页摘要，避免一次传输完整目录。
目录成本下降不等于已证明模型任务成功率提高；两者分别评估。

0.7.0 另有 3 个[持久任务操作](analysis-jobs.md)，共 156 项操作。

模型概要与主要结果查询在兼容的 `message` 外增加 `data`、`source`、`pagination`、
`units`、`coordinate_system` 和 `warnings`。机器读取应使用 `data` 中的原始数值；
`pagination.scope=local` 表示仍先取回后端完整列表再切片，`backend` 表示保留原生分页。
`source.selectors` 记录实际查询条件，包括普通静力工况补齐后的 `ST:` 名称。
观测到的模型修订号不证明结果已按该修订求解；后端没有提供的单位/坐标系元数据为 null，
需按操作和原生接口文档解释，不能当作已经统一换算。

## 领域调用示例

读取模型状态，MCP `tools/call` 参数：

```json
{
  "name": "inspect_bridge",
  "arguments": {
    "request": {"operation": "get_model_status"}
  }
}
```

原操作本来就使用 `request` 时，保留该层。例如按节点号筛选：

```json
{
  "name": "query_model",
  "arguments": {
    "request": {
      "operation": "query_model_data",
      "request": {"kind": "nodes", "node_ids": [1, 2], "limit": 20}
    }
  }
}
```

`operation` 是固定选项。其他领域的操作、不属于该操作的字段、无效的嵌套参数会在
调用后端前被拒绝。例如 `inspect_bridge` 不接受 `initialize_model`。

## 兼容方式

原调用仍有效，例如 `tools/call` 的 `name="get_model_status"`、`arguments={}`。
三种目录都调用同一原处理函数，原参数默认值、省略与 `null` 的区别、空列表清空语义、
状态守卫、结构化内容、错误和求解进度都保留。

如果客户端要求旧名称必须出现在 `tools/list` 中，在其 MCP 服务器配置加入：

```json
{"env": {"QIAO_MCP_CATALOG_LAYOUT": "flat"}}
```

应把该环境变量合入现有 `env`，保留原有连接地址等设置。重启 MCP 服务器后，
`flat` 列出全部 156 项操作名称；`domains` 列出 15 个领域入口。
不支持的配置值会明确报错。0.5.1 默认使用旧目录；从该版本升级后应刷新客户端目录缓存。

## 选择边界与响应

| 需求 | 入口 |
| --- | --- |
| 连接、当前阶段和可用权限 | `inspect_bridge` |
| 模型定义、实体查找、几何检查 | `query_model` |
| 保存、打开、初始化项目 | `manage_model_files` |
| 节点和单元、标准建桥流程 | `edit_geometry` |
| 材料、截面、板厚和时变属性 | `edit_properties` |
| 支座、弹簧、连接、梁端释放 | `edit_boundaries` |
| 分组、施工阶段、激活与钝化 | `edit_construction` |
| 静力工况、组合、荷载 | `edit_loads` |
| 动力输入、求解设置、结构计算 | `analyze_model` |
| 钢束属性、线形、预应力 | `edit_prestress` |
| 车辆、车道、横向和国际活载 | `edit_traffic` |
| 检算快照、当前检算窗口、规范验算 | `manage_checks` |
| 数值结果、模态、活载包络、钢束结果 | `query_results` |
| 视图、阶段显示、截图和云图 | `view_model` |
| 原生接口检索与长尾调用 | `access_backend` |

14 个领域入口合并其操作的原输出模型。`view_model` 同时支持 MCP 图像与文本/结构化
响应，因此不声明统一输出 Schema。每项操作仍使用原输出协议。
领域提示按所含操作的行为合并：只读诊断和查询保持只读；含写入、删除或外部调用的
领域保留相应提示。实际权限始终由所选操作的原守卫判断。

施工阶段钝化在 `edit_construction` 的 `update_construction_stage` 中完成；
`delete_structures`、`delete_boundaries`、`delete_loads` 钝化对应组，保留模型定义。
阶段显示属于 `view_model`，结构求解属于 `analyze_model`，混凝土检算属于
`manage_checks`。调用流程仍需满足原有的桥通版本、活动阶段和能力要求。
