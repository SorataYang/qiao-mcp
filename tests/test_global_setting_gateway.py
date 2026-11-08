"""Global settings use the existing gateway with complete payloads and guards."""
import pytest
from conftest import ready_model_state, tool_fns, tool_text

from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError

DEFINITION = {"node_number_optimization": False, "solver_type": 1,
              "calculation_type": 2, "thread_count": 4}


def test_discovery_complete_write_and_read_without_commit(qtmodel_wire):
    provider, requests = qtmodel_wire
    tools = tool_fns(register_api_gateway_tools, provider)
    discovery = tool_text(tools["list_qtmodel_api"](api_object="mdb", pattern="global_setting"))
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
