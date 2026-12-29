# Qiao-MCP

<!-- mcp-name: io.github.SorataYang/qiao-mcp -->

**English** · [简体中文](./README.zh-CN.md)

> Minimal MCP bridge for QiaoTong (桥通) bridge structural analysis — inspect state, execute `qtmodel` code, and verify visually.

Qiao-MCP is a lightweight [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) server for QiaoTong bridge structural analysis software. Inspired by `blender-mcp`, v0.9.0 replaces 156 fine-grained wrapper tools with **8 direct core primitives** and **7 read-only model resources**, keeping LLM context overhead minimal and pairing naturally with domain Skills.

---

## Architecture: Inspect -> Execute -> Verify

| Category | Tools | Purpose |
| --- | --- | --- |
| **1. Inspect State** | `check_qiaotong_connection`<br>`get_model_status`<br>`get_model_edit_readiness`<br>`get_model_summary` | Read-only diagnostics for connectivity, lifecycle phase, allowed capabilities, edit blockers, and entity counts |
| **2. Visual Verification** | `set_view_angle`<br>`save_model_screenshot`<br>`plot_analysis_result` | Control 3D camera presets and return PNG screenshots or analysis contour plots directly for multimodal self-checking |
| **3. Execute Code** | `execute_qtmodel_code` | Run `qtmodel` Python scripts in the active desktop or `--headless` session with pre-injected `mdb`, `odb`, and `cdb` handles |

### Read-Only MCP Resources

All 7 `bridge://model/*` resources remain available under the model-read guard:

- `bridge://model/summary`
- `bridge://model/materials`
- `bridge://model/sections`
- `bridge://model/load-cases`
- `bridge://model/stages`
- `bridge://model/structure-groups`
- `bridge://model/boundaries`

### Static AST Safe Mode (`QIAO_MCP_SAFE_MODE`)

`execute_qtmodel_code` enables static Python AST safety checks by default (`QIAO_MCP_SAFE_MODE=1`), blocking dangerous system, network, dynamic-code, and file-deletion imports/calls (e.g. `subprocess`, `shutil`, `socket`, `requests`, `eval`, `exec`, `os.system`, `os.remove`). Set `QIAO_MCP_SAFE_MODE=0` only in trusted local environments where unrestricted execution is explicitly required.

---

## Installation & Quick Start

### Requirements

- Python `>=3.11`
- [QiaoTong (桥通)](https://github.com/SorataYang/qiao-mcp) running locally (or reachable via `QIAOTONG_HTTP_URL`), or a headless-capable `Qiaotong.exe`
- [`uv`](https://docs.astral.sh/uv/) (recommended)

### Run with `uvx`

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

### Headless Mode (`--headless`)

Run against a managed headless QiaoTong process (`--no-gui`) with lazy startup on a dedicated single worker thread and automatic cleanup on server exit:

```bash
uvx qiao-mcp --headless --headless-exe "C:/Path/To/Qiaotong.exe"
```

Or via environment variables:

- `QIAOTONG_HEADLESS=1`
- `QIAOTONG_HEADLESS_EXE`
- `QIAOTONG_HEADLESS_PORT`
- `QIAOTONG_HEADLESS_TIMEOUT`
- `QIAOTONG_HEADLESS_LOG_DIR`
- `QIAOTONG_HEADLESS_SHOW_CONSOLE`
- `QIAOTONG_HEADLESS_REUSABLE`

### Port Forwarding Note (Windows HTTP.sys)

When connecting to QiaoTong over an SSH tunnel or port forward, set `QIAOTONG_HTTP_URL` using `localhost` rather than `127.0.0.1` (for example `http://localhost:55125/pythonForQt/`). Windows HTTP.sys rejects a bare IP `Host` header with `400 Invalid Hostname`.

---

## Pairing with Domain Skills

Qiao-MCP v0.9.0 focuses strictly on the bridge transport, session lifecycle, visual feedback, and safe Python execution. Engineering templates, API references, and multi-step bridge modeling workflows are best supplied via domain Skills (such as `qiaotong-bridge`), which guide the model to generate concise `qtmodel` scripts for `execute_qtmodel_code` and verify results via `save_model_screenshot` / `plot_analysis_result`.

---

## Development

```bash
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check src/ tests/
uv run --locked mypy src/
```

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
