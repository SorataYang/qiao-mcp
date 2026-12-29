# Qiao-MCP

[English](./README.md) · **简体中文**

> 面向桥通（QiaoTong）的极简 MCP 桥接服务器 —— 看状态、安全执行 `qtmodel` 代码、看画面视觉自检。

Qiao-MCP 是面向桥通结构分析软件的轻量级 [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) 服务器。参考 `blender-mcp` 的极简设计，v0.9.0 告别 156 个细粒度封装工具与复杂目录分发，收敛为 **8 个直出核心原语工具** 与 **7 个只读模型资源**，大幅降低上下文占用，与桥梁领域 Skills 深度互补。

---

## 核心架构：看状态 -> 做执行 -> 看画面

| 原语类别 | 直出工具 | 职责说明 |
| --- | --- | --- |
| **1. 看状态** | `check_qiaotong_connection`<br>`get_model_status`<br>`get_model_edit_readiness`<br>`get_model_summary` | 只读诊断桥通连接与版本兼容、工程生命周期与操作权限、编辑阻塞原因以及模型实体数量概要 |
| **2. 看画面** | `set_view_angle`<br>`save_model_screenshot`<br>`plot_analysis_result` | 切换三维视角，直接返回模型 PNG 截图或分析结果云图，便于多模态模型视觉自检 |
| **3. 做执行** | `execute_qtmodel_code` | 在当前桌面或 `--headless` 会话中执行 `qtmodel` Python 代码，预注入 `mdb`、`odb`、`cdb` 句柄，返回 `stdout`、结构化 `result` 或异常堆栈 |

### 只读 MCP 资源（Resources）

保留全部 7 个受模型读权限守卫保护的只读资源：

- `bridge://model/summary`
- `bridge://model/materials`
- `bridge://model/sections`
- `bridge://model/load-cases`
- `bridge://model/stages`
- `bridge://model/structure-groups`
- `bridge://model/boundaries`

### Python AST 静态安全护栏（`QIAO_MCP_SAFE_MODE`）

`execute_qtmodel_code` 默认开启静态 AST 安全检查（`QIAO_MCP_SAFE_MODE=1`），在代码执行前拦截高危系统、网络、动态执行与文件删除调用（如 `subprocess`、`shutil`、`socket`、`requests`、`eval`、`exec`、`os.system`、`os.remove` 等）。仅在完全受信任的本地环境中需要放开时，可显式设置 `QIAO_MCP_SAFE_MODE=0`。

---

## 快速开始

### 环境要求

- Python `>=3.11`
- 本机已启动桥通软件（或通过 `QIAOTONG_HTTP_URL` 连接），或具备支持 `--no-gui` 的无界面版 `Qiaotong.exe`
- 推荐使用 [`uv`](https://docs.astral.sh/uv/)

### MCP 客户端配置（`uvx`）

```json
{
  "mcpServers": {
    "qiao-mcp": {
      "command": "uvx",
      "args": ["qiao-mcp"]
    }
  }
}
```

### 无界面模式（`--headless`）

支持以托管方式启动无界面桥通进程（首次访问后端时惰性启动，统一路由至专属单线程，服务退出时自动回收）：

```bash
uvx qiao-mcp --headless --headless-exe "C:/Path/To/Qiaotong.exe"
```

也可通过环境变量配置：

- `QIAOTONG_HEADLESS=1`
- `QIAOTONG_HEADLESS_EXE`
- `QIAOTONG_HEADLESS_PORT`
- `QIAOTONG_HEADLESS_TIMEOUT`
- `QIAOTONG_HEADLESS_LOG_DIR`
- `QIAOTONG_HEADLESS_SHOW_CONSOLE`
- `QIAOTONG_HEADLESS_REUSABLE`

### 端口转发注意事项（Windows HTTP.sys）

若通过 SSH 隧道或端口转发访问远端桥通，请将 `QIAOTONG_HTTP_URL` 的主机名设为 `localhost` 而非 `127.0.0.1`（例如 `http://localhost:55125/pythonForQt/`），避免 Windows HTTP.sys 返回 `400 Invalid Hostname`。

---

## 与领域 Skills 配合使用

v0.9.0 将 MCP 职责严格收敛为桥通会话连接、状态守卫、视觉反馈与安全代码执行；具体的建模模板、参数约定与工程工作流建议交由外部领域 Skills（例如 `qiaotong-bridge`）提供。模型先按 Skills 规范生成 `qtmodel` 脚本并通过 `execute_qtmodel_code` 执行，再调用 `save_model_screenshot` 与 `plot_analysis_result` 完成视觉核验。

---

## 本地开发与校验

```bash
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check src/ tests/
uv run --locked mypy src/
```

## 开源协议

Apache-2.0，详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
