# 🌉 Qiao-MCP

[English](./README.md) · **简体中文**

> 桥梁全过程结构分析 MCP 服务器 — 建模、施工阶段、规范验算  
> Full-lifecycle bridge structural analysis — modeling, staging, code checks

Qiao-MCP 是一个基于 [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) 的服务器，让 AI 助手能够与桥梁结构分析软件交互。它提供了创建桥梁模型、施加荷载、运行结构分析和查看结果的工具。

0.7.0 新增可恢复的分析/检算任务，支持断线后查询与请求号去重，见[任务使用说明](docs/analysis-jobs.md)。
完整目录为 156 项操作：原有 153 项加 3 个任务入口。

## 功能特性

### 🔧 工具（按需发现，保留完整工程操作）

0.7.0 默认使用 `discovery`：`search_operations` 搜索，
`get_operation_schema` 按需获取完整参数，`execute_operation` 执行。
升级后需重启服务并刷新客户端目录。

设置 `QIAO_MCP_CATALOG_LAYOUT=domains` 可列出 15 个领域工具。每个工具接收 `request`，通过 `operation`
选择具体操作并填写对应字段；Schema 完整保留各操作的参数说明、默认值与约束。
原有 153 个名称仍可使用原参数直接调用。

| 领域工具 | 范围 |
| --- | --- |
| `inspect_bridge` | 连接、模型状态与编辑就绪 |
| `manage_model_files` | 打开、保存和初始化模型 |
| `query_model` | 模型定义、实体查找与几何检查 |
| `edit_geometry` | 节点、单元与标准桥梁布置 |
| `edit_properties` | 材料、截面、板厚与时变属性 |
| `edit_boundaries` | 对地支承、节点连接与梁端释放 |
| `edit_construction` | 分组、阶段、激活与钝化 |
| `edit_loads` | 静力工况、组合与荷载施加 |
| `analyze_model` | 求解设置、动力输入与结构计算 |
| `edit_prestress` | 钢束属性、线形与预应力 |
| `edit_traffic` | 移动、横向与国际活载 |
| `manage_checks` | 模型检算快照与当前检算窗口 |
| `query_results` | 结构、模态、活载与钢束结果 |
| `view_model` | 显示、阶段视图、截图与云图 |
| `access_backend` | 原生接口检索与长尾调用 |

例如，向 `inspect_bridge` 传入 `{"request":{"operation":"get_model_status"}}`。
详见[调用示例与兼容方式](docs/tool-catalog.md)。设置
`QIAO_MCP_CATALOG_LAYOUT=flat` 可列出全部 156 项操作。
0.5.1 默认使用原有目录。

非图片操作保留输出 Schema，并返回 MCP 结构化内容（`{status, message, ...}`）。连接诊断另有 `connection_status`、`connected` 等字段；一键建桥返回实际节点、单元、材料和截面编号；`get_model_status` 的 `status` 保留桥通状态。两个支持图片的操作返回可预览的 MCP 图像或文本说明。领域目录中，14 个入口提供合并后的输出 Schema，`view_model` 支持图片与文本混合内容。执行失败使用类型化 MCP 错误；工具注解说明只读、破坏性和开放世界行为。调用长尾 API 前，请先使用 `list_qtmodel_api` 查询真实签名。

输入 Schema 包含参数说明、固定枚举、分页范围和坐标/自由度数组长度约束，不符合 Schema 的输入会在调用后端前被拒绝。梁端 `release_i` / `release_j` 中 **True 表示释放**，省略某端表示该端六自由度均不释放。荷载组合分项顺序为 `[工况类型, 工况名, 系数]`，`combine_type=3` 才是包络。

覆盖支承时，省略坐标系和附加设置会保留原值。只提供 `extra_parameters` 时自动启用，
显式 `extra_enabled=False` 则清空；这一行为也适用于支持这些选项的旧版 SDK。

### 开发版适配 qtmodel 2.10.1

开发版锁定 qtmodel 2.10.1，操作总数仍为 156。先用 `list_qtmodel_api` 查看已安装 SDK
的实际签名。支持时用 `call_qtmodel_api(api_object="mdb", method="get_capabilities")`
查看桥通声明的能力，再用 `get_model_status` 核对当前工程的操作权限。

- `create_tendon_2d` 可传 `[x, z, 半径, 贴底标记]`（标记取 0 或 1），也可单独传逐点布尔列表
  `vertical_bot_flags`。直线定位的贴底钢束需指定 `relevant_element_ids`。显式传 `[]` 清除自定义关联。
- `get_model_data(kind="tendon_material_statistics", name="T1")` 按钢束名精确查询用量，
  省略 `name` 时汇总全部钢束。重量沿用桥通返回的 N。用 `kind="taper_section_groups"` 查询变截面组原始定义。
- `get_check_data` 新增 `edit_readiness`、`load_combinations` 和 `reinforceable_sections`。
  将返回的完整截面号（如 `"8-J"` 或 `"G7-2"`）原样传给 `add_parametric_reinforcement` 的
  `section_id`，无需另选端部。`setup_concrete_check` 默认导入内力，设 `import_forces=False` 可只建定义。
- 网关中的节点、参数截面和钢束批量更新默认 `dry_run=True`。先核对计划，支持 `plan_id` 时保留该值，
  再用 `dry_run=False` 写入。SDK 负责提交。回执不确定时先回读模型，切勿自动重试。
  `mdb.update_taper_section_group` 和 `cdb.auto_generate_check_load_combinations` 默认写入，
  预览时分别显式传 `dry_run=True` 和 `preview=True`。
- 支持通过环境变量 `QIAOTONG_HEADLESS=1`（可选 `QIAOTONG_HEADLESS_EXE`、
  `QIAOTONG_HEADLESS_PORT`、`QIAOTONG_HEADLESS_TIMEOUT`、`QIAOTONG_HEADLESS_LOG_DIR`、
  `QIAOTONG_HEADLESS_SHOW_CONSOLE`、`QIAOTONG_HEADLESS_REUSABLE`）或命令行参数
  `qiao-mcp --headless [--headless-exe ...]` 启用无界面桥通模式：首次访问后端时
  惰性启动，统一路由至专属单线程执行，MCP 进程退出时自动回收子进程。

### 0.7.0：MCPServer 迁移、按需发现与持久任务

0.7.0 迁移到 MCP SDK 2.3.0 的 `MCPServer`，增加按需加载的操作目录和持久分析/检算任务，
保留旧名称直接调用。0.7.0 发布时锁定 qtmodel 2.9.8。完整总体/施工设置和活载追踪
仍要求桌面声明对应能力。轨道完整设置及完整配筋替换在缺少桌面契约时继续拒绝；
HS20 载荷传递通过不代表原生求解输入导出已支持。参见[更新日志](CHANGELOG.md#070---2026-12-07)。

### 0.6.0：领域工具与 qtmodel 2.9.3

0.6.0 汇总 GitHub 版本 0.5.1 以来、本地 0.5.2～0.5.9 的改进；无需依次安装这些中间版本。
15 个领域入口保留全部 153 项操作及旧名称调用。渐变截面、施工阶段、预应力、荷载、
边界、结果与图像操作的选择和参数说明已完善，逐工具修正见 [CHANGELOG](CHANGELOG.md)。
详见[发布与升级说明](https://github.com/SorataYang/qiao-mcp/releases/tag/v0.6.0)。

0.6.0 的锁定安装使用 qtmodel 2.9.3。SDK 支持实例上下文且桌面端声明 `model_instance_guard=1`
时，模型写入和提交携带本次入口检查的工程实例标识，后台求解线程也保留该保护。
通过网关调用 `undo_model` 时，若桌面声明 `model_revision_schema=1`，同时校验模型与
命令历史修订号；有待提交、状态不确定或无效修订数据时停止撤销。发生不匹配时先检查
当前工程和命令历史，不自动重放。旧协议保留现有状态检查。初始化、打开模型和使用
原始路径的文件接口保留原有契约，不能附带新实例字段；该保护不等于事务回滚，也不把
多个客户端请求绑定为同一份已审阅计划。

自定义温度必须使用原生三列 `[参考位置, 高度, 温度]`，参考位置 1=顶部、2=底部，
orientation 1=局部 Z、2=局部 Y；旧两列输入会被拒绝。写入选择拒绝空字符串、空数组、
布尔值和分数编号；改号的两列必须完整成对，或同时省略以明确选择全模型模式。
节点和组成员使用实际回读编号，局部修改先唯一回读并保留适用字段。截图与云图读取
PNG 后保存到 MCP 主机；检算结果保留类型化字段，活载结果可选择最大或最小包络。

### 操作选择

完整 Args 说明进入参数 Schema。绝对节点坐标用 `update_node`，相对位移用
`move_nodes`，改号用 `update_node_id`/`renumber_nodes`。截面几何试算、读取已存特性、
全模型重算分别用 `calc_section_property`、`get_model_data`、`calculate_section_property`。
钢束定义、阶段损失和离散坐标分别查询；自动自重由施工阶段设置控制，不靠创建名为
“自重”的工况启用。参见[领域目录与选择边界](docs/tool-catalog.md#选择边界与响应)。

### 0.5.0：查询、横向分析、检算快照与国际活载

本版实现 B1–B4，新增 20 个工具和 1 个工作流提示模板，包含 0.3.3 以来的全部改动，
也合入此前标为 0.4.0 的未发布工作。详见[发布说明](https://github.com/SorataYang/qiao-mcp/releases/tag/v0.5.0)
及[从 0.3.3 升级](#从-033-升级)。
新命令需要桥通服务端支持。实测已通过基础静力与部分 B1 核验，
限制见[当前实测桥通版本的限制](#当前实测桥通版本的限制)。

`get_model_edit_readiness` 在模型读写被阻断时仍可调用；`success` 仅表示收到响应，不表示可以编辑，应查看原始 `readiness` 对象。
工具不会保存/重用准备令牌，不切阶段、不删除结果。

`query_model_data` 使用按 `kind` 区分的类型化 `request`，例如：

```json
{"request": {"kind": "nodes", "structure_group_names": ["主梁"], "limit": 20, "offset": 0}}
```

支持 `nodes`、`elements`、`boundaries`、`loads`、`node_local_axes`、`section_summaries`。
名称须用列表；ID 用正整数或列表，不接受范围字符串；节点至少提供一个条件，`near` 与 `tolerance` 必须配对。
Qiao-MCP 自定列表/单页上限为 500；截面摘要按上游约束最多 100 个显式 ID、单页最多 100 条。
结构化 `data` 保留原生分页字段，不推算总数、不二次切片；缺接口明确报错，不全量下载后本地过滤。

`get_model_data` 增加 `material_summaries`、`material_detail`、`load_case_summaries`、`load_case_detail`、
`load_combination_summaries`、`load_combination_detail`、`construction_stage_summaries`、`element_section`、`spans`。
新详情通过 `ids` 指定一个正整数或单项整数列表；实际单元截面用 `position=0|1` 指定端部。
工况/组合详情在服务端分页，其他列表维持原文本分页。摘要不等于可无损写回的完整快照，施工阶段编号随当前阶段顺序变化。

`configure_live_load_system` 显式选择五类活载体系，默认不清理旧定义。`configure_operation_stage` 必须给出四类工况列表，`[]` 关闭对应分析；两个工具只提交设置，不启动求解。

横向定义使用 `set_transversal_vehicle` / `set_transversal_lane`，以完整的类型化
`request` 和 `action="add"|"update"` 增改；同名或指定编号可能覆盖已有定义。
先显式选择 `china_transversal`。荷载固定 kN、长度固定 m，不跟随显示单位。
车道节点保留输入顺序，相邻节点必须已有梁直接连接；`distribution_widths` 是米。
实际编号取返回的 `data.index` 或 `get_transversal_data`，不能猜测。
回读保留原生字段 `load_factors`，编辑时映射为 `distribution_widths`。

`set_transversal_case` 核验车辆/车道实际编号，使用正数 `reduction_factors` 列表
表示 1..N 车道系数，另传 `greater_lane_factor` 表示超过 N 车道的系数。
`remove_transversal_data` 必须指定目标，车辆/车道默认 `cascade=False`；工况删除
不接受 cascade。荷载组合和运营设置的引用须先显式解除。

基础模型配筋使用 `set_section_reinforcement` 的完整 UI 导出快照，或通过
`remove_section_reinforcement` 按 `1`、`1-I`、`1-J`、`G7-2` 等完整标识删除。
所有快照字段必填，空数组清空对应部分；外/内侧六项行、模型长度单位与旧参数配筋
工具不同。当前 CSAN 查询不是可无损写回的模型快照；新工具要求模型写权限并提交一次。

`set_check_stirrup_snapshot` 保存完整导出定义，改编号时显式传 `original_id`。
`set_element_stirrups` 分别完整替换剪力五项行、扭转三项行；`null` 保持该类、`[]`
清空，箍筋号 `0` 表示该方向未配置。既有 CSAN 箍筋工具保留原有接口。

`manage_check_material` 完整设置导出的材料覆盖值，或按编号恢复基础材料；
`manage_check_case_definition` 完整设置/删除混凝土、抗震、加固三类模型检算工况，
保留模型枚举原值。提交后既有 `run_concrete_check` 会先导入具名混凝土工况再检算，
它不负责抗震或加固求解。材料 properties/parameters 和存储单位须取自完整导出。
返回失败、取消或其他未成功的结束状态时，工具明确报错；旧 SDK 等待器不抛异常也不会误报完成。

国际车辆使用 `set_international_vehicle`，`request` 按
`standard="AASHTO"|"BS"|"EN1991"` 选择独立参数 Schema。先显式选择相应活载体系；
`parameters` 和 `load_items` 必须给出，包括 `{}`/`[]`。新增和修改都是完整替换，
省略或为 null 的标量采用新建默认值；修改按原名称定位并保留实际编号与引用。
写入只提交一次，随后按精确名称回读完整定义和实际编号。

| 规范 | 原生单位与约定 |
|------|----------------|
| AASHTO | 轴列 `[N, m]`，`w` 为 N/m，长度 m，`r` 为百分数（90 表示 90%） |
| BS | `pa`/`pb` 为 kN，`w3` 为 kN/m，长度 m；`w1`/`w2` 为公式系数，指数无量纲 |
| EN1991 | 轴列 `[kN, m]`，均布荷载 kN/m，点荷载 kN，长度 m；受载长度与间距分别传递 |

上游 SDK 未明确 BS 轴列的力单位。须使用已核实的 BS 原生导出/查询值并保持不变，
不能套用其他规范的单位。`get_international_live_load_data(kind="vehicles"|"cases")`
保留完整原生字段，对上游返回的全量列表做本地筛选与分页。车辆导出可能含其他规范的
非活动参数：专用工具只接收对应规范的字段；完整原生定义原样回放仍可使用网关。
以上接口不统一缩放荷载值。

`create_en1991_vehicle` 通过 `source="standard"|"user"` 选择原生工厂，必须明确名称。
标准工厂只暴露实际生效的控制字段，不能覆盖由规范生成的均布荷载、受载长度和间距。
用户工厂保留这些字段及 `p`/`dis`、`load_length`、`num`、`point_load`；LM71 的
`p`/`dis` 同为 null 时使用四个 250 kN 轴载。工厂也会提交并回读实际车辆编号。
例如，显式选择 `en1991` 后调用：

```json
{"request": {"source": "standard", "name": "LM71", "load_type": "LM71"}}
```

`set_planned_lane` 必须传入影响面、参考纵列、宽度、车辆数、有符号偏移和方向。
规划车道使用独立端点，与 `add_traffic_lane(optimize=True)` 不同。上游没有独立
规划车道 getter，响应只确认提交，定义须通过模型导出或界面核验。经网关删除时，
`remove_lane_line` 必须显式传 `lane_kind="planned"`。

`set_international_live_load_case` 在写前核对车辆的精确名称与预期 `standard`。
子工况通过 `optimized=False|True` 选择普通/规划车道；EN1991 拒绝重复车道分配。
车道存在性、类别及其所属影响面由桥通权威校验。系数对象保留完整原生字段和值；
null 表示使用服务端默认值，修改时亦如此。随后通过 `configure_operation_stage`
显式设置 `live_load_cases`，再调用 `run_analysis`，并使用已从桥通核实的完整结果
标识调用 `get_analysis_results(case_name_mode="full")`。定义接口不会隐式求解。
车辆和工况的删除继续经网关调用 `remove_international_vehicle`、`remove_live_load_case`。

0.5.0 也通过既有网关对齐上游 qtmodel 2.9 的质量/刚度系数、翼缘/有效宽度、统计和
结构合并接口。模型重量查询
固定使用 N，不随显示单位变化。

### 📦 资源 (7个)
| URI | 描述 |
|-----|-------------|
| `bridge://model/summary` | 模型概览 |
| `bridge://model/materials` | 材料列表 |
| `bridge://model/sections` | 截面列表 |
| `bridge://model/load-cases` | 荷载工况 |
| `bridge://model/stages` | 施工阶段 |
| `bridge://model/structure-groups` | 结构组 |
| `bridge://model/boundaries` | 边界条件 |

### 💬 提示词 (5个工作流)
| 提示词 | 描述 |
|--------|-------------|
| `design_simple_beam` | 简支梁桥设计工作流 |
| `design_continuous_beam` | 连续梁桥设计 |
| `check_structure` | 结构规范验算 |
| `construction_stage_analysis` | 施工阶段分析 |
| `analyze_transversal` | 横向定义、配置、求解及完整结果工况名查询 |

普通静力结果仍默认自动加 `ST:`。其他结果使用 `case_name_mode="full"`，传入桥通
结果界面或已验证接口给出的完整工况标识，工具原样转交；不能把组合类型 TV/MV 当作
结果接口的前缀约定。

## 架构设计

```
qiao-mcp/
├── src/qiao_mcp/
│   ├── server.py              # MCP 服务器入口
│   ├── tools/                 # MCP 工具（统一返回协议包装）
│   ├── resources/             # MCP 资源
│   ├── prompts/               # MCP 提示词
│   └── providers/             # 后端适配器
│       ├── __init__.py        # BridgeProvider 抽象基类
│       └── qtmodel_provider.py  # 桥通软件适配器
└── tests/                     # 离线单元、集成与 API 契约测试
```

**Provider 模式**让 153 项操作与具体后端解耦。用 `BRIDGE_PROVIDER` 选择后端；每个后端自己声明软件专有规则，因此换后端无需改提示词。当前支持：
- **QTModel**（`qtmodel`，默认）— [桥通 (QiaoTong)](https://www.brdi.com.cn/Software.html) 桥梁分析软件（[用户手册](https://soratayang.github.io/)）

接入新后端只需实现 `BridgeProvider` 并登记一行，不改工具层代码。详见 [后端选择](./INTEGRATION_GUIDE.md#后端选择-backend-selection)。

## 快速开始

### 前置要求
- Python >= 3.11
- [uv](https://docs.astral.sh/uv/) 包管理器
- MCP Python SDK `>=2.3.0,<2.4`（`uv sync` 自动安装，锁定 2.3.0）。
  服务端使用 `MCPServer`，保留现有 discovery、domains、flat 目录及调用方式。
- `qtmodel>=2.6.3,!=2.9.0,<2.11`（开发版用 `uv sync --locked` 安装 2.10.1）
- 调用建模、分析或可视化工具时，需要运行桥通软件（版本搭配见下文[兼容性对照](#兼容性对照)）

桥通未启动时 MCP 服务器仍可启动。调用 `check_qiaotong_connection` 可以区分已连接与软件未启动；调用 `get_model_status` 可以查看是否已打开模型、以及当前桥通状态允许哪些操作。

### 安装与运行

```bash
# 安装依赖
uv sync

# 运行服务器
uv run qiao-mcp
```

### 在 Claude Desktop 中配置

编辑 `claude_desktop_config.json` 文件：

```json
{
  "mcpServers": {
    "qiao-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/qiao-mcp", "run", "qiao-mcp"]
    }
  }
}
```

### 在 Cursor 中配置

创建 `.cursor/mcp.json` 文件：

```json
{
  "mcpServers": {
    "qiao-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/qiao-mcp", "run", "qiao-mcp"]
    }
  }
}
```

### 在 Reasonix 中配置（UI 界面）

打开 **Settings** → **MCP & Tools**，然后添加新的 MCP 服务器：

- **Name**: `qiao-mcp`
- **Transport**: `stdio`（保持默认）
- **Command**: `uv --directory /path/to/qiao-mcp run qiao-mcp`
  - 将 `/path/to/qiao-mcp` 替换为你的实际项目路径
  - Windows: 使用反斜杠 `D:\path\to\qiao-mcp`
  - macOS/Linux: 使用正斜杠 `/path/to/qiao-mcp`
- **Environment**（可选）: `UV_PYTHON=3.11`

点击 **Add** 保存。

### 在 Cherry Studio 中配置（UI 界面）

打开 **设置** → **扩展** → **MCP Servers**，然后添加新服务器：

- **名称**: `qiao-mcp`
- **描述**: 可选描述
- **类型**: `标准输入 / 输出 (stdio)`
- **命令**: `uv`
- **包管理器**: 选择 `默认`
- **参数**: 
  ```
  /path/to/qiao-mcp
  run
  qiao-mcp
  ```
  （每行一个参数，无需 `--directory` 前缀）
  - 将 `/path/to/qiao-mcp` 替换为你的实际项目路径

点击 **保存**。

### 使用 MCP Inspector 测试

```bash
npx @modelcontextprotocol/inspector uv run qiao-mcp
```

### 局域网调试转发

跨机器调试时，可以运行 [`scripts/qiaotong_lan_proxy.py`](./scripts/qiaotong_lan_proxy.py)，将局域网端口转发到代理所在机器上的桥通 API。脚本默认监听 `45125`，并转发到选定桥通进程的 `127.0.0.1:55125`：

```bash
python scripts/qiaotong_lan_proxy.py
```

客户端机器设置：

```python
from qtmodel import mdb

mdb.set_url("http://<代理机器局域网IP>:45125/pythonForQt/")
```

代理会在终端输出每次转发请求和响应。多个桥通进程同时运行时，请为该固定代理保留 `55125`，或者为不同进程分别启动不同监听端口的代理实例。

也可以使用 SSH 隧道，不直接暴露局域网 API 端口：

```bash
ssh -N -L 45125:127.0.0.1:55125 <用户名>@<桥通机器局域网IP>
```

隧道运行期间，客户端使用 `http://localhost:45125/pythonForQt/`。此场景下
Windows HTTP.sys 会校验 `Host` 请求头，并以 `400 Invalid Hostname` 拒绝
`127.0.0.1`。

## 开发

```bash
# 开发模式安装
uv sync

# 直接运行
uv run python -m qiao_mcp.server

# 质量检查
uv run ruff check src/ tests/
uv run mypy src/qiao_mcp/
uv run pytest tests/ --ignore=tests/test_end_to_end.py -q
```

测试设计为离线运行，不要求桥通软件。Provider/tool 调用会根据已安装的 `qtmodel` 真实 API 签名进行契约校验，并通过进程内 fake backend 验证分发逻辑。

## 后端软件：QTModel（桥通）

本 MCP 服务器封装了 `qtmodel` Python API，提供以下功能：
- **mdb** — 模型数据库：查询、构建和修改桥梁模型
- **odb** — 输出数据库：查询分析结果和可视化
- **cdb** — 验算数据库：结构验算和规范检查

## 版本策略

Qiao-MCP 的版本号独立于 `qtmodel`：本项目可以自行迭代（修 bug、加工具、补文档）而不必等后端发版，后端发版也不强制本项目跟着跳版本。对后端的要求写在依赖约束里，而不是编码进版本号。

### 兼容性对照

| Qiao-MCP        | qtmodel       | 桥通软件                               |
|-----------------|---------------|----------------------------------------|
| 开发版         | 2.6.3 – 2.10.x，不含 2.9.0 | 锁定 2.10.1。新参数和查询需要桌面端支持相应接口。 |
| 0.7.0         | 2.6.3 – 2.9.x，不含 2.9.0 | MCP SDK 2.3；默认按需发现，156 项操作及持久任务 |
| 0.6.0         | 2.6.3 – 2.9.x，不含 2.9.0 | 后端要求相同；15 个领域入口，保留全部 153 项旧操作 |
| 0.5.1          | 2.6.3 – 2.9.x，不含 2.9.0 | 配 2.9.x 时桥通须上报模型状态；新命令须服务端支持 |
| 0.5.0          | 2.6.3 – 2.9.x，不含 2.9.0 | 配 2.9.x 时桥通须上报模型状态；新命令须服务端支持 |
| 0.3.2 – 0.3.3  | 2.6.3 – 2.8.x | 2.6.3+；2.8.x 不再要求两侧版本精确一致 |
| 0.3.0 – 0.3.1   | 2.6.3 – 2.6.x | 2.6.3（qtmodel 强制精确匹配）          |
| 0.2.x           | 2.5.0 – 2.5.x | 2.5.0                                  |

**最低版本已知限制：** qtmodel 2.6.3 缺少 `get_load_group_names`，不能使用一键建桥工作流工具。这是既有问题；这些工作流请使用 2.6.4 或更新版本（仍排除 2.9.0）。
依赖范围不代表所有构建均有全部新能力：缺方法或参数不兼容时，工具会在写入前明确拒绝。
离线测试覆盖前后两个锁定版本，并对 2.9.9 至 2.9.11 做接口专项验证。桌面端保存重开与工程结果需单独验证。

两侧版本的匹配方式在 qtmodel 2.8.2 发生了变化：

- **qtmodel 2.6 / 2.7** 做精确版本握手——桥通 API 版本与已安装的 `qtmodel` 必须完全一致，否则 `check_qiaotong_connection` 报 `version_mismatch` 并拒绝连接。
- **qtmodel 2.8.2** 取消了该握手。任何暴露 Python API 的桥通都能连上，`version_mismatch` 不再出现。代价是偏旧的桥通可能缺少新命令；`get_model_status` 会把这种情况报为 `state_unknown`（桥通早于模型状态握手），工具据此 fail closed，而不是盲写。

不同构建可能都标记为 qtmodel 2.8.2：PyPI 上的 wheel（2026-08-20）不含 `QtServer.get_model_state`，而同版本号的上游源码已带上它。Qiao-MCP 按能力而非版本号探测——没有该方法时跳过模型状态守卫（`guard_unavailable`），行为与 0.3.1 一致；有该方法时，每个工具都会按桥通上报的状态放行或拦截。qtmodel 2.9.0 是首个带该方法的 PyPI 正式发布，因此在 2.9.x 上守卫始终生效。

### 当前实测桥通版本的限制

2026-10-12 使用桥通 **26.1.116.1010** 和 qtmodel **2.9.2** 在独立工程中实测。
悬臂梁的反力、弯矩和平动位移核对通过，端部位移与含剪切变形手算相差约 0.00125%。
同时确认了以下服务端限制：

- `GET-DEFORMATION` 的 `rz` 返回错误，在本次算例中返回了 `ry` 的值；求解数据库中的
  Rz 正确。此构建的 API Rz 不能作为可靠结果，本项目不会猜算替代值。
- `configure_live_load_system` 返回 `未知参数：clear_existing`，横向流程停在体系设置。
  国际流程共用此前置设置，未开展实测；不能据此认定各国际车辆接口均不支持。
- `SET-SECTION-REINFORCEMENT`、`SET-CHECK-STIRRUP` 和 `SET-CHECK-CASE` 均为未知命令，
  完整配筋及检算快照验收尚未完成。

`connected` 或 `compatible` 不代表上述新能力已通过验证。须使用支持对应命令的桥通构建，
并在可清空的测试模型上复核。BS 轴列力单位也仍待上游明确。

### 从 0.3.3 升级

0.5.0 修正了 `add_nodal_mass` 的字段布局，包含不兼容的参数变更：

- 三向相同的平动质量用 `mass`，如 `{"node_id": 1, "mass": 10}`。
  可选的 `mass_x`/`mass_y`/`mass_z` 覆盖各方向；省略的方向取 `mass`，其默认值为零。
- 移除 `mass_rm`。根据实际需要的转动惯量轴选择 `rot_x`、`rot_y` 或 `rot_z`，
  不要机械地重命名旧参数。
- 三向不等的质量要求 SDK 和桥通均支持 `mass_xyz`。

旧版曾将部分平动质量参数写入转动惯量字段。升级软件包不会修复已有模型，应回读此前
写入的节点质量，按原定工程值核对。徐变/材料校验、小数工期及上述模型状态要求的变化
见[更新日志](CHANGELOG.md)。

### qtmodel 2.9 上游对齐

本节最初参考上游 2.9.2 源码树，其内容与同版本的 PyPI wheel 有差异。

- **写入安全：** 写命令的响应丢失时抛 `CommandOutcomeUnknownError`，不再自动重发。本项目将其报为"结果未知"，并提示客户端先回读模型，不要重试。
- **客户端校验：** 许多写接口会在下发前拒绝不合法的数值。本项目的参数 schema 已对齐：徐变/收缩曲线不能为空，截面特性表只能是 26 或 29 项，各规范的徐变参数个数固定，自定义材料必须提供 `data_info`。
- **节点质量字段：** `add_nodal_mass` 的 `mass_info` 实为 `(平动质量, 绕X, 绕Y, 绕Z 转动惯量)`，并新增 `mass_xyz` 表达各向不同的平动质量。本项目已按此布局下发（字段修正见更新日志）。
- **现有工具补齐新参数：** 施工阶段支持小数工期和 `sub_steps`；`create_material` 增加 `is_orthotropic` / `ey`；`set_support`、`add_elastic_support` 增加 `coordinate`、`extra_enabled` 和 8 项 `extra_parameters`，单向弹性支承另支持正负轴 `axis_direction`；`add_influence_plane` 增加 `always_divided_by_beam_shape`，`create_live_load_case` 增加与子工况等长的布尔列表 `sub_case_optimized`。省略选项保持旧行为，显式指定则在写入前按真实签名检查；旧版会截断的小数工期创建请求改为明确报错。这些参数随 0.5.0 发布，其目录为 153 个工具。
- **运营设置与级联删除：** `configure_operation_stage` 显式提供横向在内的四类工况列表；网关的 `update_operation_stage_setting` 仍可调用，必须同时提供全部需计算的列表，省略/空列表会关闭对应分析。`remove_material` 默认 `cascade=True`，连同相关钢束特性和钢束删除；`remove_tendon_property` 默认 `False`，设为 `True` 会无弹窗删除引用钢束及其荷载。删除前须确认范围，不指定名称和编号会删除全部对象。
- **专用工具与长尾接口：** 0.5.0 为横向、国际/规划车道、模型配筋/检算快照和编辑就绪诊断提供专用工具。精确删除对象（`delete_model_object`）、系数、有效宽度、统计及结构合并等仍经网关调用。每次 MDB 写操作及明确列出的 CDB 模型快照操作都会调用 `update_model` 提交。
- **网关禁用：** `post_python_file`（读取本地文件并发往任意 URL 执行）、`prepare_model_edit`（可能不可逆地删除结果，应由宿主程序在用户确认后调用）、`export_api_help`（把 SDK 帮助写到本机任意路径），以及原有的 `ensure_running`、`set_url`、`set_version`、`export_qt_helper` 和 `wait_solve`（默认无限期轮询，请用 `run_analysis`）。

### 2026-09-04 至 09-08 上游源码变更

以下变更最初在版本号仍为 `2.8.2` 时同步，现已包含在 2.9.0 中：

- 模型查询由 `odb` 迁移至 `mdb`。本项目优先使用新接口，方法不存在时回退至旧版 `odb`；查询已有截面几何使用 `mdb.get_model_section_shape`，不会误调用本地几何生成器 `mdb.get_section_shape`。分析结果与视图仍使用 `odb`。
- 模型查询改为返回支持 `to_dict()` / `Mapping` 的类型化对象。本项目统一递归转换为普通 JSON 数据，覆盖工具、资源和 API 网关，保留服务端原始字段。MDB 查询按只读权限检查，不再要求修改模型权限，也不会触发模型刷新；`calculate_section_property` 等会改变模型的调用仍要求修改权限。
- 模型对象按结构、材料、荷载等领域拆分，`core.model_db` 保留兼容导出；本项目适配层不依赖这些内部类型路径。
- 9 月 7–8 日：新增板厚 `t_out`、求解 `show_view`、12 个分析设置重置接口和 3 个板厚批量管理接口。本项目在现有工具中增加这两个参数，15 个管理接口继续通过 API 网关检索和调用，无需增加重复封装工具。

**构建兼容性：** 这些新参数和管理接口已包含在 PyPI 2.9.x 正式发布中；PyPI 上 8 月 20 日发布的 2.8.2 不含。默认调用在两者上都能正常工作；显式指定 `t_out` 或 `show_view=True` 时，会先检查真实签名，不支持则在写入或启动求解之前明确报错，不能仅凭版本号判断功能是否可用。

使用支持这些功能的 qtmodel 构建时，MCP 工具调用示例：

```text
add_thickness(name="桥面板", t=0.20, t_out=0.30, thick_type=0)
run_analysis(read_timeout=3600, show_view=True)
list_qtmodel_api(api_object="mdb", pattern="thickness")
call_qtmodel_api(api_object="mdb", method="copy_thicknesses", kwargs={"ids": [1, 2]})
list_qtmodel_api(api_object="mdb", pattern="reset_")
```

`thick_type` 的实际语义是 **0=普通板、1=加劲肋板**，不是面内/面外等厚或不等厚；省略 `t_out` 时面外厚度与 `t` 相同。`show_view` 仅控制桥通的分析进度窗口，不改变后台求解、轮询等待和 MCP 进度心跳。

板厚批量接口仅接受正整数或整数列表，不接受 `"1to3"` 这类区间字符串；`remove_thicknesses([])` 不删除任何板厚。分析重置会删除对应设置，`arrange_thickness_ids` 会修改编号及引用，调用前应检索真实签名并确认修改目标。

不替换已安装包，直接对参考源码运行离线测试（macOS/Linux）：

```bash
PYTHONPATH=reference_codes/qtmodel-release/packages/qtmodel/src:src uv run pytest tests/ --ignore=tests/test_end_to_end.py -q
```

上述开发测试命令排除了 `test_end_to_end.py`；该测试会清空并重建桥通当前模型，只能在可丢弃的模型环境中单独运行。

第一位 `0` 表示 API 仍可能变化，与发布质量无关。升级到新的 qtmodel 次版本线时，同步提高依赖上界并在上表增加一行。

## 许可证

Apache-2.0
