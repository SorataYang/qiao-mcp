"""Track settings use the existing gateway with complete payloads and guards."""
import pytest
from conftest import ready_model_state, tool_fns, tool_text

from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError

DEFINITION = {"do_analysis": False, "node_stride": 1, "user_node_range": False,
              "start_index": 1, "end_index": 2, "analysis_kind": 0, "step_number": 0,
              "time_step": 0, "mass_factor": 0.0, "stiff_factor": 0.0, "gamma": 0.0, "beta": 0.0}


def test_discovery_complete_write_and_read_without_commit(qtmodel_wire, legacy_qtmodel):
    provider, requests = qtmodel_wire
    tools = tool_fns(register_api_gateway_tools, provider)
    discovery = tool_text(tools["list_qtmodel_api"](api_object="mdb", pattern="track_geometry_setting"))
    if legacy_qtmodel:
        for method in ("set_track_geometry_setting", "get_track_geometry_setting"):
            assert method not in {item["method"] for item in provider.list_api_methods("mdb")}
            with pytest.raises(ToolError, match=f"mdb has no method '{method}'"):
                tools["call_qtmodel_api"](api_object="mdb", method=method,
                                          kwargs={"definition": DEFINITION} if method.startswith("set_") else {})
        assert requests == []
        return
    assert "set_track_geometry_setting" in discovery and "get_track_geometry_setting" in discovery
    tools["call_qtmodel_api"](api_object="mdb", method="set_track_geometry_setting", kwargs={"definition": DEFINITION})
    assert [header for header, _ in requests] == ["SET-TRACK-GEOMETRY-SETTING", "UPDATE"]
    assert requests[0][1]["definition"] == DEFINITION
    tools["call_qtmodel_api"](api_object="mdb", method="get_track_geometry_setting")
    assert [header for header, _ in requests] == ["SET-TRACK-GEOMETRY-SETTING", "UPDATE", "GET-TRACK-GEOMETRY-SETTING"]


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
