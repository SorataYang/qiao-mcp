"""Stage routes preserve the installed SDK's capability and dependency guards."""

import asyncio
from unittest.mock import Mock

import pytest
from conftest import tool_fns

from qiao_mcp.registration import OperationServer
from qiao_mcp.tools import register_modeling_tools
from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError, register_tools_with_envelope
from qiao_mcp.tools.group_management import register_group_tools


@pytest.mark.parametrize("name", ["施工阶段", ""])
def test_stage_delete_without_full_capability_preserves_sdk_contract(
    qtmodel_wire, monkeypatch, stage_delete_requires_definition, name,
):
    from qtmodel.core.qt_server import QtServer

    provider, requests = qtmodel_wire
    monkeypatch.setattr(QtServer, "get_connection_status", lambda: {"server": {}})
    remove = tool_fns(register_group_tools, provider)["remove_construction_stage"]
    if stage_delete_requires_definition:
        from qtmodel.core.runtime_errors import QiaotongRuntimeError

        with pytest.raises(ToolError, match="STAGE_DEFINITION_UNAVAILABLE") as raised:
            remove(name=name)
        assert isinstance(raised.value.__cause__, QiaotongRuntimeError)
        assert raised.value.__cause__.code == "STAGE_DEFINITION_UNAVAILABLE"
        assert raised.value.__cause__.executed is False
        assert requests == []
        return
    result = remove(name=name)
    assert result["status"] == "success"
    assert requests == [
        ("REMOVE-CONSTRUCTION-STAGE", {"name": name, "version": QtServer.QT_VERSION}),
        ("UPDATE", None),
    ]


@pytest.mark.parametrize("name", ["施工阶段", ""])
@pytest.mark.parametrize("gateway", [False, True])
def test_stage_delete_with_full_capability_sends_once_and_commits(qtmodel_wire, name, gateway):
    from qtmodel.core.qt_server import QtServer

    provider, requests = qtmodel_wire
    if gateway:
        function = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
        result = function(api_object="mdb", method="remove_construction_stage", kwargs={"name": name})
    else:
        result = tool_fns(register_group_tools, provider)["remove_construction_stage"](name=name)
    assert result["status"] == "success"
    assert requests == [
        ("REMOVE-CONSTRUCTION-STAGE", {"name": name, "version": QtServer.QT_VERSION}),
        ("UPDATE", None),
    ]


@pytest.mark.parametrize("reason", ["计重引用", "预警起点", "预警终点", "最后阶段组合"])
def test_dependency_rejection_keeps_reason_and_does_not_commit(
    qtmodel_wire, monkeypatch, legacy_qtmodel, reason,
):
    from qtmodel.core.qt_server import QtServer

    provider, requests = qtmodel_wire
    code = "STAGE_REMOVAL_DEPENDENCY_UNAVAILABLE"
    if legacy_qtmodel:
        # 2.9.3 propagates the HTTP rejection text as a generic exception.
        error = Exception(f"{code}: {reason}")
    else:
        from qtmodel.core.runtime_errors import QiaotongRuntimeError

        error = QiaotongRuntimeError(code, reason, executed=False)
    send = Mock(side_effect=error)
    monkeypatch.setattr(QtServer, "send_dict", send)
    with pytest.raises(ToolError, match=reason) as raised:
        tool_fns(register_group_tools, provider)["remove_construction_stage"](name="阶段")
    assert "STAGE_REMOVAL_DEPENDENCY_UNAVAILABLE" in str(raised.value)
    assert raised.value.__cause__ is error
    assert send.call_count == 1
    assert requests == []


@pytest.mark.parametrize("gateway", [False, True])
@pytest.mark.parametrize("method, kwargs", [
    ("merge_all_stages", {"name": "合并"}),
    ("add_construction_stage", {"name": "阶段", "duration": 2, "sub_steps": []}),
    ("update_construction_stage", {"name": "阶段", "sub_steps": [.5]}),
])
def test_unsupported_writes_block_before_legacy_sdk(fake_provider, gateway, method, kwargs):
    fake_provider.get_connection_status = lambda: {"server": {}}
    if gateway:
        function = tool_fns(register_api_gateway_tools, fake_provider)["call_qtmodel_api"]
        arguments = {"api_object": "mdb", "method": method, "kwargs": kwargs}
    else:
        register = register_modeling_tools if method == "add_construction_stage" else register_group_tools
        function = tool_fns(register, fake_provider)[
            "merge_operation_stage" if method == "merge_all_stages" else method
        ]
        arguments = kwargs
    with pytest.raises(ToolError, match="STAGE_DEFINITION_UNAVAILABLE"):
        function(**arguments)
    assert fake_provider._mdb.calls == []


def test_add_forwards_supported_deactivation_and_release_fields(qtmodel_wire):
    provider, requests = qtmodel_wire
    fields = {
        "delete_structures": ["支架"], "delete_boundaries": ["临时支承"],
        "delete_loads": [["施工荷载", 1]], "temp_loads": ["临时荷载"],
        "index": 2, "tendon_cancel_loss": 12.5, "constraint_cancel_type": 1,
    }
    tool_fns(register_modeling_tools, provider)["add_construction_stage"](
        name="卸载", duration=2.75, **fields,
    )
    header, payload = requests[0]
    assert header == "ADD-CONSTRUCTION-STAGE"
    assert {key: payload[key] for key in fields} == fields


def test_update_forwards_release_fields(qtmodel_wire, stage_readback):
    provider, requests = qtmodel_wire
    stage_readback(provider, "卸载")
    tool_fns(register_group_tools, provider)["update_construction_stage"](
        name="卸载", tendon_cancel_loss=3.5, constraint_cancel_type=1,
    )
    assert requests[0][1]["tendon_cancel_loss"] == 3.5
    assert requests[0][1]["constraint_cancel_type"] == 1


def test_public_catalog_describes_actual_restrictions(fake_provider):
    server = OperationServer("stage-contract")
    register_tools_with_envelope(server, register_group_tools, fake_provider)
    register_tools_with_envelope(server, register_modeling_tools, fake_provider)
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    removal = tools["remove_construction_stage"].description
    assert "STAGE_REMOVAL_DEPENDENCY_UNAVAILABLE" in removal
    assert "self-weight" in removal and "alert" in removal and "combination" in removal
    assert "qtmodel 2.9.5" in removal and "construction_stage_definition=1" in removal
    assert "STAGE_DEFINITION_UNAVAILABLE" in removal
    for name in ("merge_operation_stage", "add_construction_stage", "update_construction_stage"):
        assert "construction_stage_definition=1" in tools[name].description
    assert "delete_loads" in tools["add_construction_stage"].input_schema["properties"]


INVALID_STAGE_FIELDS = [
    {"active_structures": [["梁", 7, 1]]},
    {"active_structures": [["梁", 7, 1, 1, 99]]},
    {"active_structures": [["梁", 7, 0, 1]]},
    {"active_structures": [["梁", 7, True, 1]]},
    {"active_structures": [["梁", float("nan"), 1, 1]]},
    {"active_boundaries": [["支座"]]},
    {"active_boundaries": [["支座", 2]]},
    {"active_loads": [["荷载"]]},
    {"active_loads": [["荷载", 0, 99]]},
    {"active_loads": [["荷载", .5]]},
    {"delete_loads": [["荷载"]]},
    {"delete_loads": [["荷载", True]]},
    {"temp_loads": ["  "]},
    {"delete_structures": [""]},
    {"duration": True},
    {"duration": float("inf")},
    {"constraint_cancel_type": 3},
    {"tendon_cancel_loss": -1},
]


@pytest.mark.parametrize("method", ["add_construction_stage", "update_construction_stage"])
@pytest.mark.parametrize("gateway", [False, True])
@pytest.mark.parametrize("fields", INVALID_STAGE_FIELDS)
def test_malformed_stage_input_never_reaches_sdk(fake_provider, method, gateway, fields):
    arguments = {"name": "阶段", "duration": 2, **fields}
    with pytest.raises(ValueError):
        if gateway:
            fake_provider.call_api("mdb", method, arguments)
        else:
            getattr(fake_provider, method)(**arguments)
    assert fake_provider._mdb.calls == []


@pytest.mark.parametrize("index", [0, -2, True, 1.5, "2", 2147483648])
@pytest.mark.parametrize("gateway", [False, True])
def test_stage_insertion_requires_explicit_valid_position(fake_provider, index, gateway):
    arguments = {"name": "阶段", "duration": 2, "index": index}
    with pytest.raises(ValueError):
        if gateway:
            fake_provider.call_api("mdb", "add_construction_stage", arguments)
        else:
            fake_provider.add_construction_stage(**arguments)
    assert fake_provider._mdb.calls == []


def test_stage_public_schema_exposes_exact_row_shapes(fake_provider):
    server = OperationServer("stage-contract")
    register_tools_with_envelope(server, register_group_tools, fake_provider)
    register_tools_with_envelope(server, register_modeling_tools, fake_provider)
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    for name in ("add_construction_stage", "update_construction_stage"):
        for field, length in (("active_structures", 4), ("active_boundaries", 2),
                              ("active_loads", 2), ("delete_loads", 2)):
            schema = tools[name].input_schema["properties"][field]
            rows = next(item for item in schema["anyOf"] if item.get("type") == "array")
            assert rows["items"]["minItems"] == rows["items"]["maxItems"] == length
    index = tools["add_construction_stage"].input_schema["properties"]["index"]
    assert index["minimum"] == -1 and index["not"] == {"const": 0}
