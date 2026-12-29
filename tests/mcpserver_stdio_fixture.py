"""Offline desktop facade for testing the real MCPServer stdio request context."""

from conftest import FakeDb, ready_model_state
from mcp.server.mcpserver import MCPServer

from qiao_mcp.providers.qtmodel_provider import QtModelProvider
from qiao_mcp.resources import register_resources
from qiao_mcp.tools.catalog import register_tool_catalog


def main():
    provider = QtModelProvider.__new__(QtModelProvider)
    provider._available = True
    provider._unavailable_reason = ""
    provider._mdb = FakeDb()
    provider._odb = FakeDb()
    provider._cdb = FakeDb()

    def state():
        snapshot = ready_model_state()
        snapshot["model_state"].update(model_instance_id="stdio-test-model", model_revision="r1")
        snapshot["server"] = {"model_instance_guard": 1}
        return snapshot

    provider.get_model_state = state
    provider.get_connection_status = lambda: {
        "status": "connected",
        "connected": True,
        "compatible": True,
        "client": {"qtmodel_version": "2.10.1"},
        "server": {"api_version": "2.10.1"},
        "action": "",
    }
    server = MCPServer("stdio-context-test", version="test")
    register_tool_catalog(server, provider)
    register_resources(server, provider)
    server.run()


if __name__ == "__main__":
    main()
