"""
MCP Tools for read-only connection, lifecycle, edit-readiness, and model summary diagnostics.
桥通连接、模型状态、编辑就绪与模型概要诊断工具
"""

from mcp.server.mcpserver import MCPServer

from qiao_mcp.providers import BridgeProvider
from qiao_mcp.tools.envelope import ToolError
from qiao_mcp.tools.schemas import (
    ConnectionResult,
    ModelEditReadinessResult,
    ModelStateResult,
    ModelSummaryResult,
)


def register_status_tools(mcp: MCPServer, provider: BridgeProvider) -> None:
    """Register read-only status and model summary tools."""

    @mcp.tool()
    def check_qiaotong_connection() -> ConnectionResult:
        """
        Diagnose the connection to QiaoTong software (诊断桥通软件连接状态).

        CALL THIS FIRST when any tool reports the backend is unavailable.
        It distinguishes the failure modes, which need different fixes:
        （任一工具报后端不可用时先调用本工具，它区分需要不同处置的状态）

        - connected (已连接): HTTP service is reachable; use get_model_status
          to check whether the current model permits the intended operation.
        - software_not_running (软件未启动): start QiaoTong and wait for the
          main window, then retry. （启动桥通并等待主界面加载）
        - server_busy or server.ui_busy (桥通忙): wait for the existing desktop
          to respond and check for a modal dialog. Do not start a second instance.
        - version_mismatch (版本不匹配): only with qtmodel 2.6/2.7, which pinned
          an exact QiaoTong API version — upgrade QiaoTong or install a matching
          qtmodel. qtmodel 2.8.2+ removed that handshake; older QiaoTong builds
          instead report `state_unknown` in get_model_status.

        IMPORTANT: when connecting through a port forward (e.g. an SSH tunnel to
        QiaoTong on another machine), the URL host must be `localhost`, not
        `127.0.0.1`. Windows HTTP.sys validates the Host header and rejects the
        bare IP with "400 Invalid Hostname" even though the port is reachable.
        """
        try:
            status = provider.get_connection_status()
        except Exception as e:
            raise ToolError(f"Error checking connection (连接诊断失败): {e}") from e

        lines = [
            f"status: {status.get('status', 'unknown')}",
            f"connected: {status.get('connected')}",
        ]
        if status.get("compatible") is not None:
            lines.append(f"compatible: {status['compatible']}")
        for key in ("message", "action"):
            if status.get(key):
                lines.append(f"{key}: {status[key]}")

        client = status.get("client") or {}
        if client.get("qtmodel_version"):
            lines.append(f"qtmodel (client): {client['qtmodel_version']}")
        if client.get("active_url"):
            lines.append(f"active url: {client['active_url']}")

        server = status.get("server") or {}
        if server.get("api_version"):
            lines.append(f"QiaoTong API (server): {server['api_version']}")

        model_state = status.get("model_state") or server.get("model_state")
        if isinstance(model_state, dict):
            lines.extend(
                [
                    f"model opened: {model_state.get('model_opened')}",
                    f"phase: {model_state.get('phase')}",
                    f"stage: {model_state.get('stage_name')}",
                    f"base stage: {model_state.get('is_base_stage')}",
                    f"has result data: {model_state.get('has_result_data')}",
                ]
            )

        if not status.get("connected") and status.get("status") != "server_busy":
            configured = str(client.get("configured_url") or "")
            active = str(client.get("active_url") or "")
            if "127.0.0.1" in configured or "127.0.0.1" in active:
                lines.append(
                    "hint: the URL uses 127.0.0.1 — Windows HTTP.sys rejects that "
                    "Host header with '400 Invalid Hostname' even when the port is "
                    "reachable. Set QIAOTONG_HTTP_URL to use localhost instead, "
                    "e.g. http://localhost:55125/pythonForQt/ "
                    "（请改用 localhost，而非 127.0.0.1）"
                )

        return ConnectionResult(
            status="success",
            message="\n".join(lines),
            connection_status=status.get("status", "unknown"),
            connected=bool(status.get("connected")),
            compatible=status.get("compatible"),
            client=client,
            server=server,
            action=status.get("action") or "",
        )

    @mcp.tool()
    def get_model_status() -> ModelStateResult:
        """Get QiaoTong's current model lifecycle and operation capabilities.

        获取桥通当前是否打开模型、前处理/求解/后处理阶段、当前显示阶段是否
        为基本阶段、是否存在结果，以及 MCP 当前可执行的读模型、改模型、
        修改施工阶段、结果查询、分析和视图操作能力。

        Call this before starting a model workflow and whenever an operation is
        rejected. This tool only observes state; it never switches stages,
        deletes results, or changes the model.
        """
        try:
            return ModelStateResult.model_validate(provider.get_model_state())
        except Exception as e:
            raise ToolError(f"Error checking model status (模型状态查询失败): {e}") from e

    @mcp.tool()
    def get_model_edit_readiness() -> ModelEditReadinessResult:
        """Diagnose why the current model cannot be edited (只读检查编辑准备项).

        Available even when model reads/writes are blocked, including solving,
        postprocessing, and an unknown model state. The readiness object contains
        only bridge-reported fields: success means a response was received, NOT
        that editing is safe. Missing API, connection failure, and unknown data
        are reported explicitly. This tool never switches stages or deletes results.
        """
        try:
            return ModelEditReadinessResult.model_validate(provider.get_model_edit_readiness())
        except Exception as e:
            raise ToolError(f"Error checking edit readiness (编辑就绪诊断失败): {e}") from e

    @mcp.tool()
    def get_model_summary() -> ModelSummaryResult:
        """Read entity counts and lightweight metadata from the active bridge model (读取当前模型概要统计).

        Returns counts of nodes, elements, materials, sections, construction stages,
        load cases, structure groups, and boundary groups. Requires an open model;
        performs no edits, selection changes, or analysis.
        """
        try:
            summary = provider.get_model_summary()
            message = (
                "Bridge Model Summary (桥梁模型概要):\n"
                f"  Nodes (节点): {summary['node_count']}\n"
                f"  Elements (单元): {summary['element_count']}\n"
                f"  Materials (材料): {summary['material_count']}\n"
                f"  Sections (截面): {summary['section_count']}\n"
                f"  Construction Stages (施工阶段): {summary['stage_count']}\n"
                f"  Load Cases (荷载工况): {summary['load_case_count']}\n"
                f"  Structure Groups (结构组): {summary['structure_group_count']}\n"
                f"  Boundary Groups (边界组): {summary['boundary_group_count']}"
            )
            return ModelSummaryResult(status="success", message=message, summary=summary)
        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"Error getting model summary (获取模型概要失败): {e}") from e
