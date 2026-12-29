"""Contract tests for the v0.9.0 minimal 8-tool MCP catalog and resources."""

import asyncio

from mcp.server.mcpserver import MCPServer

from qiao_mcp.resources import register_resources
from qiao_mcp.tools.catalog import register_tool_catalog

EXPECTED_TOOLS = {
    "check_qiaotong_connection",
    "get_model_status",
    "get_model_edit_readiness",
    "get_model_summary",
    "save_model_screenshot",
    "plot_analysis_result",
    "set_view_angle",
    "execute_qtmodel_code",
}

EXPECTED_RESOURCES = {
    "bridge://model/summary",
    "bridge://model/materials",
    "bridge://model/sections",
    "bridge://model/load-cases",
    "bridge://model/stages",
    "bridge://model/structure-groups",
    "bridge://model/boundaries",
}


def test_minimal_catalog_exposes_exact_eight_tools(fake_provider):
    server = MCPServer("qiao-mcp-test")
    register_tool_catalog(server, fake_provider)
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == EXPECTED_TOOLS
    assert len(tools) == 8
    for tool in tools:
        assert tool.description, f"{tool.name} must have a description"
        assert tool.annotations is not None, f"{tool.name} must have annotations"


def test_minimal_server_exposes_readonly_model_resources(fake_provider):
    server = MCPServer("qiao-mcp-test")
    register_resources(server, fake_provider)
    resources = asyncio.run(server.list_resources())
    assert {str(r.uri) for r in resources} == EXPECTED_RESOURCES
