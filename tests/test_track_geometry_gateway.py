"""Track settings use the existing gateway with complete payloads and guards."""
import pytest
from conftest import ready_model_state, tool_fns, tool_text

from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError

DEFINITION = {"do_analysis": False, "node_stride": 1, "user_node_range": False,
              "start_index": 1, "end_index": 2, "analysis_kind": 0, "step_number": 0,
              "time_step": 0, "mass_factor": 0.0, "stiff_factor": 0.0, "gamma": 0.0, "beta": 0.0}


def test_discovery_complete_write_and_read_without_commit(qtmodel_wire, snapshot_qtmodel, monkeypatch):
    from unittest.mock import Mock

    from qtmodel.core.qt_server import QtServer

    provider, requests = qtmodel_wire
    tools = tool_fns(register_api_gateway_tools, provider)
    discovery = tool_text(tools["list_qtmodel_api"](api_object="mdb", pattern="track_geometry_setting"))
    if not snapshot_qtmodel:
        for method in ("set_track_geometry_setting", "get_track_geometry_setting"):
            assert method not in {item["method"] for item in provider.list_api_methods("mdb")}
            with pytest.raises(ToolError, match=f"mdb has no method '{method}'"):
                tools["call_qtmodel_api"](api_object="mdb", method=method,
                                          kwargs={"definition": DEFINITION} if method.startswith("set_") else {})
        assert requests == []
        return
    assert "set_track_geometry_setting" in discovery and "get_track_geometry_setting" in discovery
    # A method in a newer SDK is not proof that this desktop supports the
    # withdrawn complete track contract. Exercise the real capability guard.
    monkeypatch.setattr(QtServer, "send_command", provider._sdk_send_command)
    monkeypatch.setattr(QtServer, "_ensure_connection", lambda: None)
    monkeypatch.setattr(QtServer, "_last_connection_status", {"server": {}})
    post = Mock(side_effect=AssertionError("Unavailable track API must not be called"))
    monkeypatch.setattr(QtServer, "_post", post)
    for method in ("set_track_geometry_setting", "get_track_geometry_setting"):
        with pytest.raises(ToolError, match="API_NOT_OPEN.*track_geometry_setting"):
            tools["call_qtmodel_api"](api_object="mdb", method=method,
                kwargs={"definition": DEFINITION} if method.startswith("set_") else {})
    post.assert_not_called()
    assert requests == []


@pytest.mark.parametrize("unknown", [False, True])
def test_track_setting_cannot_bypass_write_guard(qtmodel_wire, unknown):
    provider, requests = qtmodel_wire
    state = ready_model_state()
    state["model_state"]["capabilities"]["modify_model"] = False
    provider.get_model_state = lambda: {"status": "state_unknown"} if unknown else state
    with pytest.raises(ToolError):
        tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"](
            api_object="mdb", method="set_track_geometry_setting", kwargs={"definition": DEFINITION})
    assert requests == []
