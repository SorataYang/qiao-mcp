"""Verify slim catalog layout exposes only core status & visual domains."""

import asyncio

from qiao_mcp.domain_server import SLIM_DOMAIN_NAMES, DomainMCPServer
from qiao_mcp.server import provider
from qiao_mcp.tools.catalog import register_tool_catalog


def test_slim_catalog_layout_exposes_only_status_and_view_domains():
    server = DomainMCPServer("Qiao-MCP-Slim", catalog_layout="slim")
    register_tool_catalog(server, provider)
    tools = asyncio.run(server.list_tools())
    names = [tool.name for tool in tools]
    assert names == ["inspect_bridge", "view_model"]
    assert names == list(SLIM_DOMAIN_NAMES)
