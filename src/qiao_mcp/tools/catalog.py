"""Canonical minimal tool registration for Qiao-MCP (8 tools)."""

from mcp.server.mcpserver import MCPServer

from qiao_mcp.providers import BridgeProvider
from qiao_mcp.tools.code_execution import register_code_execution_tools
from qiao_mcp.tools.envelope import register_tools_with_envelope
from qiao_mcp.tools.status import register_status_tools
from qiao_mcp.tools.visualization import register_visualization_tools

TOOL_REGISTRARS = (
    register_status_tools,
    register_visualization_tools,
    register_code_execution_tools,
)


def register_tool_catalog(mcp: MCPServer, provider: BridgeProvider) -> None:
    """Register the minimal Qiao-MCP toolset on an MCPServer instance."""
    for registrar in TOOL_REGISTRARS:
        register_tools_with_envelope(mcp, registrar, provider)
