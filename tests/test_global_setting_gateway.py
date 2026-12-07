"""Global settings use the existing gateway with complete payloads and guards."""
import pytest
from conftest import ready_model_state, tool_fns, tool_text

from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError

DEFINITION = {"node_number_optimization": False, "solver_type": 1,
              "calculation_type": 2, "thread_count": 4}


def test_discovery_complete_write_and_read_without_commit(qtmodel_wire, snapshot_qtmodel):
    provider, requests = qtmodel_wire
    tools = tool_fns(register_api_gateway_tools, provider)
    discovery = tool_text(tools["list_qtmodel_api"](api_object="mdb", pattern="global_setting"))
    if not snapshot_qtmodel:
        for method in ("set_global_setting", "get_global_setting"):
            assert method not in {item["method"] for item in provider.list_api_methods("mdb")}
            with pytest.raises(ToolError, match=f"mdb has no method '{method}'"):
                tools["call_qtmodel_api"](api_object="mdb", method=method,
                                          kwargs={"definition": DEFINITION} if method.startswith("set_") else {})
        assert requests == []
        return
    assert "set_global_setting" in discovery and "get_global_setting" in discovery
    tools["call_qtmodel_api"](api_object="mdb", method="set_global_setting", kwargs={"definition": DEFINITION})
    assert [header for header, _ in requests] == ["SET-GLOBAL-SETTING", "UPDATE"]
    assert requests[0][1]["definition"] == DEFINITION
    tools["call_qtmodel_api"](api_object="mdb", method="get_global_setting")
    assert [header for header, _ in requests] == ["SET-GLOBAL-SETTING", "UPDATE", "GET-GLOBAL-SETTING"]


@pytest.mark.parametrize("unknown", [False, True])
def test_global_setting_cannot_bypass_write_guard(qtmodel_wire, unknown):
    provider, requests = qtmodel_wire
    state = ready_model_state()
    state["model_state"]["capabilities"]["modify_model"] = False
    provider.get_model_state = lambda: {"status": "state_unknown"} if unknown else state
    with pytest.raises(ToolError):
        tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"](
            api_object="mdb", method="set_global_setting", kwargs={"definition": DEFINITION})
    assert requests == []
