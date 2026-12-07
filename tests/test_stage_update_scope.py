"""Ordinary updates must not reach the destructive API when sub-steps exist."""

import json
from unittest.mock import Mock

import pytest
from conftest import tool_fns

from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError
from qiao_mcp.tools.group_management import register_group_tools


def update(provider, gateway, **fields):
    arguments = {"name": "目标阶段", "duration": 4.25, **fields}
    if gateway:
        return tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"](
            api_object="mdb", method="update_construction_stage", kwargs=arguments,
        )
    return tool_fns(register_group_tools, provider)["update_construction_stage"](**arguments)


@pytest.mark.parametrize("gateway", [False, True])
@pytest.mark.parametrize("capability", [None, 1])
@pytest.mark.parametrize("fields", [{}, {"sub_steps": None}, {"new_name": "改名阶段"}])
def test_existing_substeps_block_ordinary_update(fake_provider, stage_readback, gateway, capability, fields):
    stage_readback(fake_provider, "目标阶段", [.25, 1.125])
    fake_provider.get_connection_status = lambda: {"server": {"construction_stage_definition": capability}}
    with pytest.raises(ToolError, match="STAGE_SUBSTEPS_UPDATE_UNAVAILABLE"):
        update(fake_provider, gateway, **fields)
    assert fake_provider._mdb.calls == []  # neither mutation nor commit


@pytest.mark.parametrize("gateway", [False, True])
@pytest.mark.parametrize("names, definition", [
    (None, {}),
    (["其他阶段"], {}),
    (["目标阶段", "目标阶段"], {}),
    (["目标阶段"], None),
    (["目标阶段"], {"schema": 1, "stage_id": 1, "name": "其他阶段", "sub_steps": []}),
    (["目标阶段"], {"schema": 1, "stage_id": 2, "name": "目标阶段", "sub_steps": []}),
    (["目标阶段"], {"schema": True, "stage_id": 1, "name": "目标阶段", "sub_steps": []}),
    (["目标阶段"], {"schema": 1, "stage_id": 1, "name": "目标阶段"}),
    (["目标阶段"], {"schema": 1, "stage_id": 1, "name": "目标阶段", "sub_steps": None}),
])
def test_uncertain_readback_never_writes(fake_provider, gateway, names, definition):
    fake_provider._mdb.get_stage_names = Mock(return_value=names)
    fake_provider._mdb.get_construction_stage_definition = Mock(return_value=definition)
    with pytest.raises(ToolError, match="STAGE_UPDATE_READBACK_UNAVAILABLE"):
        update(fake_provider, gateway)
    assert fake_provider._mdb.calls == []


@pytest.mark.parametrize("gateway", [False, True])
@pytest.mark.parametrize("missing", [False, True])
def test_unavailable_readback_never_writes(fake_provider, gateway, missing):
    fake_provider._mdb.get_stage_names = Mock(return_value=["目标阶段"])
    fake_provider._mdb.get_construction_stage_definition = (
        None if missing else Mock(side_effect=RuntimeError("API_NOT_OPEN"))
    )
    with pytest.raises(ToolError, match="STAGE_UPDATE_READBACK_UNAVAILABLE"):
        update(fake_provider, gateway)
    assert fake_provider._mdb.calls == []


@pytest.mark.parametrize("gateway", [False, True])
def test_explicit_supported_substeps_remain_intentional(fake_provider, stage_readback, gateway):
    stage_readback(fake_provider, "目标阶段", [.25, 1.125])
    update(fake_provider, gateway, sub_steps=[])
    assert fake_provider._mdb.last("update_construction_stage")[2]["sub_steps"] == []
    assert fake_provider._mdb.count("update_model") == 1


@pytest.mark.parametrize("gateway", [False, True])
@pytest.mark.parametrize("steps", [[], [.25, 1.125]])
def test_real_sdk_reads_target_before_deciding_to_write(qtmodel_wire, monkeypatch, legacy_qtmodel, gateway, steps):
    from qtmodel.core.qt_server import QtServer

    provider, requests = qtmodel_wire
    provider.get_connection_status = lambda: {"server": {}}

    def record(command="", header="", read_timeout=600):
        payload = json.loads(command) if command else None
        requests.append((header, payload))
        if header == "GET-STAGE-NAMES":
            return json.dumps(["首阶段", "目标阶段"])
        if header == "GET-CONSTRUCTION-STAGE-DEFINITION":
            assert payload["stage_id"] == 2
            return json.dumps({"schema": 1, "stage_id": 2, "name": "目标阶段", "sub_steps": steps})
        return ""

    monkeypatch.setattr(QtServer, "send_command", staticmethod(record))
    if legacy_qtmodel:
        with pytest.raises(ToolError, match="STAGE_UPDATE_READBACK_UNAVAILABLE"):
            update(provider, gateway)
        assert not any(header in {"UPDATE-CONSTRUCTION-STAGE", "UPDATE"} for header, _ in requests)
    elif steps:
        with pytest.raises(ToolError, match="STAGE_SUBSTEPS_UPDATE_UNAVAILABLE"):
            update(provider, gateway)
        assert [header for header, _ in requests] == ["GET-STAGE-NAMES", "GET-CONSTRUCTION-STAGE-DEFINITION"]
    else:
        update(provider, gateway)
        assert [header for header, _ in requests] == [
            "GET-STAGE-NAMES", "GET-CONSTRUCTION-STAGE-DEFINITION", "UPDATE-CONSTRUCTION-STAGE", "UPDATE",
        ]
