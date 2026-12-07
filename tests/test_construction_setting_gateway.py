"""Complete construction settings keep gateway edit guards and one commit."""
import pytest
from conftest import ready_model_state, tool_fns, tool_text

from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError

DEFINITION = {
    "do_analysis": False, "end_stage_type": 1, "termination_stage_name": "133",
    "analysis_type": 1, "do_creep_analysis": False, "shrink_creep_type": 1, "creep_load_type": 3,
    "sub_step_info": [False, 0, 6, 8, 11, 21], "cable_stiffness_ratio": 0.37,
    "cable_tension_position": 2, "master_slave_constraint_analysis_type": 1, "consider_completion_stage": False,
    "nonlinear_setting": {"analysis_type": 2, "method": 0, "max_loading_steps": 4,
                          "max_iteration_times": 45, "accuracy_of_displacement": 8e-6, "accuracy_of_force": 9e-5},
}


def test_full_construction_write_and_read(qtmodel_wire, snapshot_qtmodel):
    provider, requests = qtmodel_wire
    tools = tool_fns(register_api_gateway_tools, provider)
    discovery = tool_text(tools["list_qtmodel_api"](api_object="mdb", pattern="construction_stage_setting"))
    if not snapshot_qtmodel:
        for method in ("set_construction_stage_setting", "get_construction_stage_setting"):
            assert method not in {item["method"] for item in provider.list_api_methods("mdb")}
            with pytest.raises(ToolError, match=f"mdb has no method '{method}'"):
                tools["call_qtmodel_api"](api_object="mdb", method=method,
                                          kwargs={"definition": DEFINITION} if method.startswith("set_") else {})
        assert requests == []
        return
    assert "set_construction_stage_setting" in discovery and "get_construction_stage_setting" in discovery
    tools["call_qtmodel_api"](api_object="mdb", method="set_construction_stage_setting", kwargs={"definition": DEFINITION})
    assert [header for header, _ in requests] == ["SET-CONSTRUCTION-STAGE-SETTING", "UPDATE"]
    assert requests[0][1]["definition"] == DEFINITION
    tools["call_qtmodel_api"](api_object="mdb", method="get_construction_stage_setting")
    assert [header for header, _ in requests] == ["SET-CONSTRUCTION-STAGE-SETTING", "UPDATE", "GET-CONSTRUCTION-STAGE-SETTING"]


@pytest.mark.parametrize("unknown", [False, True])
def test_construction_write_cannot_bypass_guard(qtmodel_wire, unknown):
    provider, requests = qtmodel_wire
    state = ready_model_state()
    state["model_state"]["capabilities"]["modify_model"] = False
    provider.get_model_state = lambda: {"status": "state_unknown"} if unknown else state
    with pytest.raises(ToolError):
        tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"](
            api_object="mdb", method="set_construction_stage_setting", kwargs={"definition": DEFINITION})
    assert requests == []
