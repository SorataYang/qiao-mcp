import asyncio
import copy
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from conftest import ready_model_state, tool_fns
from jsonschema import Draft202012Validator
from pydantic import TypeAdapter, ValidationError

from qiao_mcp.registration import OperationServer
from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.check_schemas import SectionReinforcementId
from qiao_mcp.tools.check_snapshots import register_check_snapshot_tools
from qiao_mcp.tools.envelope import ToolError, register_tools_with_envelope


@pytest.mark.parametrize("value,valid", [
    ("1", True), ("8-I", True), ("8-J", True), ("G7-2", True),
    ("01", False), ("G7-0", False), ("8-J\n", False), ("8-J\r\n", False),
    ("8-J\u2028", False), ("8-J\u2029", False), (" 8-J", False), ("8-J ", False),
])
def test_identifier_runtime_and_published_json_schema_agree(value, valid):
    adapter = TypeAdapter(SectionReinforcementId)
    schema = adapter.json_schema()
    Draft202012Validator.check_schema(schema)
    assert Draft202012Validator(schema).is_valid(value) is valid
    if valid:
        assert adapter.validate_python(value) == value
    else:
        with pytest.raises(ValidationError):
            adapter.validate_python(value)


def definition(name="8-J", has_parameters=True):
    return {"section_id_name": name, "section_reference_id": int(name.removeprefix("G").split("-")[0]),
            "section_type": "RectSection", "generation_method": 1, "has_parameters": has_parameters,
            "has_outer": False, "has_inner": False, "outer_type": 0, "inner_type": 0,
            "outer": [[.013123456789, 77, .123456789, 3, .04123456789, 2]] if has_parameters else [], "inner": [],
            "parts": [[1, 1, -.1, .2, 77, .014123456789, 1, .2, 4, .03, 2]],
            "points": [[.1, -.2, .016123456789, 77], [-.3, .4, .022123456789, 77]]}


@pytest.mark.parametrize("action", ["add", "replace", "remove", "clear"])
def test_full_state_readback_preserves_other_sections_and_endpoints(fake_provider, action):
    target = definition(has_parameters=False)
    old = definition()
    before = [definition("G7-2"), definition("8-I")]
    if action != "add":
        before.append(old)
    expected = [item for item in before if item["section_id_name"] != "8-J"]
    if action != "remove":
        if action == "clear":
            target["parts"] = target["points"] = []
        expected.append(target)
    read = Mock(side_effect=[before, list(reversed(expected))])
    fake_provider._cdb.get_section_reinforcement_snapshots = read
    fns = tool_fns(register_check_snapshot_tools, fake_provider)
    result = fns["remove_section_reinforcement"](section_id_name="8-J") if action == "remove" else fns["set_section_reinforcement"](definition=target)
    assert result["committed"] is True
    assert result["data"] == {"section_id_name": "8-J", "exists": action != "remove", "definitions": sorted(expected, key=lambda item: item["section_id_name"])}
    assert read.call_count == 2
    assert fake_provider._mdb.count("update_model") == 1
    assert len(fake_provider._cdb.calls) == 1


@pytest.mark.parametrize("corruption", ["unrelated", "missing", "extra", "partial", "coerced", "duplicate", "failure-envelope"])
def test_bad_post_commit_readback_never_replays_write(fake_provider, corruption):
    target, other = definition(), definition("G7-2")
    after = [copy.deepcopy(other), copy.deepcopy(target)]
    if corruption == "unrelated":
        after[0]["points"][0][0] += .01
    elif corruption == "missing":
        after.pop()
    elif corruption == "extra":
        after.append(definition("1"))
    elif corruption == "partial":
        del after[-1]["inner"]
    elif corruption == "coerced":
        after[-1]["has_parameters"] = 1
    elif corruption == "duplicate":
        after.append(target)
    else:
        after = {"success": False, "error": {"message": "read failed"}}
    read = Mock(side_effect=[[other], after])
    fake_provider._cdb.get_section_reinforcement_snapshots = read
    with pytest.raises(ToolError, match="was committed.*Do not repeat"):
        tool_fns(register_check_snapshot_tools, fake_provider)["set_section_reinforcement"](definition=target)
    assert read.call_count == 2
    assert fake_provider._cdb.count("set_section_reinforcement") == 1
    assert fake_provider._mdb.count("update_model") == 1


@pytest.mark.parametrize("before", [None, {}, [definition(), definition()], [{"section_id_name": "8-J"}]])
def test_invalid_pre_read_does_not_write(fake_provider, before):
    fake_provider._cdb.get_section_reinforcement_snapshots = Mock(return_value=before)
    with pytest.raises(ToolError):
        tool_fns(register_check_snapshot_tools, fake_provider)["set_section_reinforcement"](definition=definition())
    assert fake_provider._cdb.calls == fake_provider._mdb.calls == []


def test_missing_removal_target_does_not_write(fake_provider):
    fake_provider._cdb.get_section_reinforcement_snapshots = Mock(return_value=[definition("8-I")])
    with pytest.raises(ToolError, match="does not exist"):
        tool_fns(register_check_snapshot_tools, fake_provider)["remove_section_reinforcement"](section_id_name="8-J")
    assert fake_provider._cdb.calls == fake_provider._mdb.calls == []


@pytest.mark.parametrize("patch", [
    {"section_id_name": "08-J"}, {"section_id_name": "8-J\n"}, {"section_id_name": "G7-0"}, {"section_reference_id": 7},
    {"generation_method": 3}, {"outer_type": 2}, {"inner_type": 2}, {"has_parameters": False},
    {"parts": [[1, 2, 0, 0, 77, .02, 0, .1, 3, .04, 1]]},
    {"parts": [[1, 0, 0, 0, 77, .02, 2, .1, 3, .04, 1]]},
])
def test_inconsistent_snapshot_fails_before_permission_or_io(fake_provider, patch):
    server = OperationServer("section-snapshots")
    register_tools_with_envelope(server, register_check_snapshot_tools, fake_provider)
    fake_provider.ensure_operation_allowed = Mock()
    with pytest.raises(ToolError):
        asyncio.run(server.call_tool("set_section_reinforcement", {"definition": {**definition(), **patch}}))
    fake_provider.ensure_operation_allowed.assert_not_called()
    assert fake_provider._cdb.calls == fake_provider._mdb.calls == []


def test_section_snapshot_getter_is_base_model_read_without_csan(fake_provider):
    state = ready_model_state()
    state["model_state"]["capabilities"]["check_model"] = False
    fake_provider.get_model_state = lambda: state
    fake_provider._cdb.get_section_reinforcement_snapshots = Mock(return_value=[definition()])
    result = tool_fns(register_api_gateway_tools, fake_provider)["call_qtmodel_api"](
        api_object="cdb", method="get_section_reinforcement_snapshots", kwargs={})
    assert result["status"] == "success"
    assert fake_provider._mdb.calls == []


def test_independent_read_remove_capabilities_use_real_sdk_without_full_set(fake_provider, monkeypatch):
    import qtmodel
    from qtmodel.core.qt_server import QtServer

    contract = pytest.importorskip("qtmodel.core.api_contract")
    if not hasattr(contract, "CAPABILITY_HTTP_ALTERNATIVES"):
        pytest.skip("Installed SDK lacks independent section removal capability negotiation")
    fake_provider._cdb = qtmodel.cdb
    target, other = definition(), definition("8-I")
    current = [target, other]
    wire = []

    def post(payload, header, read_timeout):
        nonlocal current
        wire.append((header, payload))
        if header == "GET-SECTION-REINFORCEMENT-SNAPSHOTS":
            return SimpleNamespace(status_code=200, text=json.dumps(current))
        assert header == "REMOVE-SECTION-REINFORCEMENT-BY-NAME"
        assert json.loads(payload)["section_id_name"] == "8-J"
        current = [other]
        return SimpleNamespace(status_code=200, text="Removed")

    monkeypatch.setattr(QtServer, "_ensure_connection", lambda: None)
    monkeypatch.setattr(QtServer, "_last_connection_status", {"server": {
        "section_reinforcement_readback": 1, "section_reinforcement_remove": 1, "runtime_error_schema": 1,
    }})
    monkeypatch.setattr(QtServer, "_post", post)
    functions = tool_fns(register_check_snapshot_tools, fake_provider)
    result = functions["remove_section_reinforcement"](section_id_name="8-J")
    assert result["data"] == {"section_id_name": "8-J", "exists": False, "definitions": [other]}
    assert [header for header, _ in wire] == [
        "GET-SECTION-REINFORCEMENT-SNAPSHOTS", "REMOVE-SECTION-REINFORCEMENT-BY-NAME", "GET-SECTION-REINFORCEMENT-SNAPSHOTS",
    ]
    assert fake_provider._mdb.count("update_model") == 1
    with pytest.raises(ToolError, match="API_NOT_OPEN"):
        functions["set_section_reinforcement"](definition=target)
    assert all(header != "SET-SECTION-REINFORCEMENT" for header, _ in wire)
    assert fake_provider._mdb.count("update_model") == 1
