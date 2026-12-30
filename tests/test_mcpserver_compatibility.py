"""Exercise MCPServer 2.x stdio transport and tool/resource dispatch end-to-end."""

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_stdio_minimal_catalog_and_error_recovery():
    async def inspect():
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(Path(__file__).with_name("mcpserver_stdio_fixture.py"))],
            env={
                "QIAOTONG_HTTP_URL": "http://localhost:1/pythonForQt/",
                "QIAO_MCP_ENABLE_CODE_EXEC": "1",
            },
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                tools = await session.list_tools()
                names = {t.name for t in tools.tools}
                assert names == {
                    "check_qiaotong_connection",
                    "get_model_status",
                    "get_model_edit_readiness",
                    "get_model_summary",
                    "save_model_screenshot",
                    "plot_analysis_result",
                    "set_view_angle",
                    "execute_qtmodel_code",
                }

                # Safe-mode violation returns is_error without killing the stdio session
                blocked = await session.call_tool(
                    "execute_qtmodel_code",
                    {"code": "import subprocess\nsubprocess.run(['echo', 'hi'])"},
                )
                assert blocked.is_error

                # Valid execution works and returns structured output
                ok = await session.call_tool(
                    "execute_qtmodel_code",
                    {"code": "print('hello')\nresult = {'ok': True}"},
                )
                assert not ok.is_error, ok
                assert ok.structured_content["stdout"] == "hello\n"
                assert ok.structured_content["result"] == {"ok": True}

                # Status tool remains healthy after a tool error
                state = await session.call_tool("get_model_status", {})
                assert not state.is_error
                assert state.structured_content["status"] == "model_state"

    asyncio.run(asyncio.wait_for(inspect(), timeout=30))
