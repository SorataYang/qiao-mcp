"""The native gateway exposes complete live-load tracking settings safely."""

import pytest
from conftest import ready_model_state, tool_fns, tool_text

from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError

FIELDS = {"reaction_calc_type": 0, "reaction_track": True, "reaction_concurrent": True,
          "reaction_track_groups": ["支座"], "reaction_concurrent_groups": ["控制支座"]}


def test_discovery_and_exact_sdk_payload(qtmodel_wire, snapshot_qtmodel):
    provider, requests = qtmodel_wire
    tools = tool_fns(register_api_gateway_tools, provider)
    discovery = tool_text(tools["list_qtmodel_api"](api_object="mdb", pattern="update_live_load_setting"))
    if not snapshot_qtmodel:
        assert "update_live_load_setting" in discovery
        for field in ("reaction_concurrent", "reaction_track_groups", "reaction_concurrent_groups"):
            assert field not in discovery
        with pytest.raises(ToolError, match="Arguments do not match .*unexpected keyword argument 'reaction_concurrent'"):
            tools["call_qtmodel_api"](api_object="mdb", method="update_live_load_setting", kwargs=FIELDS)
        assert requests == []
        return
    for field in FIELDS:
        assert field in discovery
    tools["call_qtmodel_api"](api_object="mdb", method="update_live_load_setting", kwargs=FIELDS)
    assert [header for header, _ in requests] == ["UPDATE-LIVE-LOAD-SETTING", "UPDATE"]
    assert FIELDS.items() <= requests[0][1].items()


@pytest.mark.parametrize("unknown", [False, True])
def test_settings_cannot_bypass_model_write_guard(qtmodel_wire, unknown):
    provider, requests = qtmodel_wire
    state = ready_model_state()
    state["model_state"]["capabilities"]["modify_model"] = False
    provider.get_model_state = lambda: {"status": "state_unknown"} if unknown else state
    with pytest.raises(ToolError):
        tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"](
            api_object="mdb", method="update_live_load_setting", kwargs=FIELDS)
    assert requests == []
