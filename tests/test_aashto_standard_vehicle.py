import json
from unittest.mock import Mock

import pytest
from conftest import tool_fns

from qiao_mcp.tools.envelope import ToolError
from qiao_mcp.tools.international_load import register_international_load_tools


@pytest.mark.parametrize("action", ["add", "update"])
@pytest.mark.parametrize("kind,axles", [(1, [[111205.5, 1.2192], [111205.5, -1]]),
                                       (2, [[35585.76, 4.2672], [142343.04, 9.144], [142343.04, -1]])])
def test_standard_vehicle_terminal_marker_reaches_the_sdk(fake_provider, monkeypatch, action, kind, axles):
    import qtmodel
    from qtmodel.core.qt_server import QtServer

    record = {"name": "标准车", "index": 71, "standard": "AASHTO", "vehicle_type": kind,
              "definition_mode": 1, "parameters": {}, "load_items": axles}
    send = Mock(side_effect=lambda command="", header="", **kwargs:
                json.dumps([record]) if header == "GET-INTERNATIONAL-VEHICLES" else "")
    monkeypatch.setattr(QtServer, "send_command", send)
    fake_provider._mdb = qtmodel.mdb
    result = tool_fns(register_international_load_tools, fake_provider)["set_international_vehicle"](
        request={"action": action, **record})
    assert result == {"status": "success", "committed": True, "data": record}
    assert send.call_args_list[0].kwargs["header"] == f"{action.upper()}-INTERNATIONAL-VEHICLE"
    assert json.loads(send.call_args_list[0].kwargs["command"])["load_items"] == axles


@pytest.mark.parametrize("kind,mode,axles", [
    (0, 1, [[10, -1]]), (1, 2, [[10, -1]]), (2, 2, [[10, -1]]),
    (1, 1, [[10, -2]]), (2, 1, [[10, -0.5]]),
    (1, 1, [[10, -1], [20, 0]]), (2, 1, [[10, -1], [20, 0]]),
])
def test_other_negative_spacings_fail_before_provider(fake_provider, kind, mode, axles):
    fake_provider.set_international_vehicle = Mock()
    with pytest.raises(ToolError):
        tool_fns(register_international_load_tools, fake_provider)["set_international_vehicle"](request={
            "action": "add", "name": "非法轴列", "standard": "AASHTO", "vehicle_type": kind,
            "definition_mode": mode, "parameters": {}, "load_items": axles})
    fake_provider.set_international_vehicle.assert_not_called()
