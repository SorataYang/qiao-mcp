"""Exercise the distinct tendon and report contracts in released and source SDKs."""

import inspect
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from conftest import ready_model_state, tool_fns

from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError
from qiao_mcp.tools.queries import register_query_tools
from qiao_mcp.tools.tendon import register_tendon_tools

TENDON_METHODS = ["add_tendon_2d", "update_tendon"]
REPORT_METHOD = "get_report_concrete_check_snapshot"


@pytest.fixture
def extended_tendons(reviewed_qtmodel_version):
    """Develop may retain an older version label; inspect the actual public contract."""
    import qtmodel

    fields = [
        {"relevant_elements", "relevant_element_ids", "vertical_bot_flags"}
        & inspect.signature(getattr(qtmodel.mdb, method)).parameters.keys()
        for method in TENDON_METHODS
    ]
    assert fields[0] == fields[1], "Review a build with only one extended tendon method"
    return fields[0]


def tendon_arguments():
    return {
        "name": "T1", "property_name": "P1", "group_name": "G1", "num": 2,
        "line_type": 2, "symmetry": 0, "position_type": 2,
        "control_points": [[0, 0.2, 0, 1], [10, -0.3, 0, 0]],
        "control_points_lateral": [[0, 0.1, 0], [10, 0.2, 0]],
        "point_insert": [1, 1, 3], "tendon_direction": None,
        "rotation_angle": 3, "rotate_bias": [0.1, 0.2],
        "track_group": "Track", "projection": False,
    }


@pytest.mark.parametrize("method", TENDON_METHODS)
@pytest.mark.parametrize("association", [
    {}, {"relevant_elements": [3, 5]}, {"relevant_elements": []},
    {"relevant_element_ids": [3, 5]}, {"relevant_element_ids": []},
    {"vertical_bot_flags": [True, False], "relevant_element_ids": [3, 5]},
])
def test_extended_tendon_wire_or_explicit_rejection(
    qtmodel_wire, extended_tendons, method, association,
):
    provider, requests = qtmodel_wire
    functions = tool_fns(register_api_gateway_tools, provider)
    arguments = {**tendon_arguments(), **association}
    if method == "update_tendon":
        arguments.update(new_name="T2", tendon_2d=True)
    listed = provider.list_api_methods("mdb", method)
    signature = next(item["signature"] for item in listed if item["method"] == method)
    for key in ("relevant_elements", "relevant_element_ids", "vertical_bot_flags"):
        assert (key in signature) == (key in extended_tendons)
    if not extended_tendons or association.keys() - extended_tendons:
        match = "Arguments do not match" if association else "control_points"
        with pytest.raises(ToolError, match=match):
            functions["call_qtmodel_api"](api_object="mdb", method=method, kwargs=arguments)
        assert requests == []
        return

    expected = dict(arguments)
    result = functions["call_qtmodel_api"](api_object="mdb", method=method, kwargs=arguments)
    assert arguments == expected
    assert result["status"] == "success"
    assert [header for header, _ in requests] == [method.replace("_", "-").upper(), "UPDATE"]
    payload = dict(requests[0][1])
    payload.pop("version")
    if "relevant_elements" in expected and "relevant_element_ids" in extended_tendons:
        expected["relevant_element_ids"] = expected.pop("relevant_elements")
    assert payload == expected


@pytest.mark.parametrize("method", TENDON_METHODS)
@pytest.mark.parametrize("invalid", [
    {"control_points": [[0, 0.2, 0, 2], [10, 0.3, 0, 1]]},
    {"relevant_elements": [0]},
    {"relevant_elements": [-1]},
    {"relevant_elements": [True]},
    {"relevant_elements": [1.5]},
    {"relevant_elements": ["3"]},
    {"relevant_element_ids": ["3"]},
    {"relevant_element_ids": [True]},
    {"relevant_element_ids": [3, 3]},
    {"relevant_element_ids": [3, 5], "relevant_elements": [3, 4]},
    {"vertical_bot_flags": [False, False]},
])
def test_invalid_tendon_extensions_never_write(qtmodel_wire, extended_tendons, method, invalid):
    provider, requests = qtmodel_wire
    functions = tool_fns(register_api_gateway_tools, provider)
    match = next(iter(invalid)) if not invalid.keys() - extended_tendons - {"control_points"} else "Arguments do not match"
    with pytest.raises(ToolError, match=match):
        functions["call_qtmodel_api"](
            api_object="mdb", method=method, kwargs={**tendon_arguments(), **invalid},
        )
    assert requests == []


@pytest.mark.parametrize("method", TENDON_METHODS)
def test_extended_tendons_keep_model_write_guard(qtmodel_wire, method):
    provider, requests = qtmodel_wire
    state = ready_model_state()
    state["model_state"]["capabilities"]["modify_model"] = False
    provider.get_model_state = lambda: state
    with pytest.raises(ToolError, match="modify_model"):
        tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"](
            api_object="mdb", method=method,
            kwargs={**tendon_arguments(), "relevant_elements": [3, 5]},
        )
    assert requests == []


@pytest.mark.parametrize("declared", [False, True])
@pytest.mark.parametrize("check_allowed", [False, True])
def test_report_snapshot_requires_sdk_capability_and_permission(
    fake_provider, monkeypatch, reviewed_qtmodel_version, declared, check_allowed,
):
    import qtmodel
    from qtmodel.core import api_contract
    from qtmodel.core.qt_server import QtServer

    supported = callable(getattr(qtmodel.cdb, REPORT_METHOD, None))
    fake_provider._cdb = qtmodel.cdb
    state = ready_model_state()
    state["model_state"]["capabilities"]["check_model"] = check_allowed
    fake_provider.get_model_state = lambda: state
    server = {"runtime_error_schema": 1}
    if declared:
        server["report_concrete_check_snapshot"] = 1
    status = {"connected": True, "compatible": True, "server": server}
    connect = Mock()
    monkeypatch.setattr(QtServer, "_ensure_connection", connect)
    monkeypatch.setattr(QtServer, "_last_connection_status", status)
    monkeypatch.setattr(QtServer, "_probe_url", Mock(side_effect=AssertionError("No live probes")))
    fake_provider.get_connection_status = lambda: status
    snapshot = {"case_name": "C1", "definitions": [{"name": "C1"}], "summaries": [], "extra": {"available": False}}
    post = Mock(return_value=SimpleNamespace(status_code=200, text=json.dumps(snapshot)))
    monkeypatch.setattr(QtServer, "_post", post)
    functions = tool_fns(register_api_gateway_tools, fake_provider)
    kwargs = {"api_object": "cdb", "method": REPORT_METHOD, "kwargs": {"case_name": " C1 "}}
    if not supported or not check_allowed or not declared:
        match = "no method" if not supported else "check_model" if not check_allowed else "API_NOT_OPEN"
        with pytest.raises(ToolError, match=match):
            functions["call_qtmodel_api"](**kwargs)
        post.assert_not_called()
    else:
        assert api_contract.CAPABILITY_HTTP_COMMANDS["GET-REPORT-CONCRETE-CHECK"] == "report_concrete_check_snapshot"
        result = functions["call_qtmodel_api"](**kwargs)
        assert result["status"] == "success"
        assert json.loads(result["message"].split("\n", 1)[1]) == snapshot
        connect.assert_called_once()
        post.assert_called_once()
        command, header, _ = post.call_args.args
        assert header == "GET-REPORT-CONCRETE-CHECK"
        payload = json.loads(command)
        payload.pop("version")
        assert payload == {"case_name": "C1"}
    assert fake_provider._mdb.calls == []


@pytest.mark.parametrize("kind,header,record", [
    ("pre_stress_loads", "GET-PRE-STRESS-LOAD", {
        "case_name": "Prestress", "tendon_name": "T1", "tendon_type": 2,
        "force": 1395e6, "tension_stress": 1395e6, "tension_force": 1939050.0,
        "tendon_property_name": "P1", "group_name": "G1",
    }),
    ("tendon_properties", "GET-TENDON-PROPERTY-DATA", {
        "name": "P1", "tendon_type": 1, "material_name": "Steel", "duct_type": 1,
        "steel_type": 1, "steel_detail": [0.00139, 0.1, 0.25, 0.0015],
        "strength": 1860e6, "strength_unit": "Pa",
    }),
])
def test_tendon_query_fields_survive_real_sdk_parsing(
    qtmodel_wire, monkeypatch, reviewed_qtmodel_version, kind, header, record,
):
    from qtmodel.core.qt_server import QtServer

    provider, requests = qtmodel_wire

    def respond(command="", header="", read_timeout=600):
        requests.append((header, command))
        return json.dumps([record])

    monkeypatch.setattr(QtServer, "send_command", staticmethod(respond))
    result = tool_fns(register_query_tools, provider)["get_model_data"](kind=kind)
    assert result["data"] == [record]
    assert result["units"] is None  # No top-level backend unit metadata was supplied.
    assert [command for command, _ in requests] == [header]


def test_prestress_control_stress_in_pa_is_forwarded_without_conversion(qtmodel_wire):
    provider, requests = qtmodel_wire
    result = tool_fns(register_tendon_tools, provider)["apply_prestress"](
        case_name="Prestress", tendon_name=["T1", "T2"], force=1395e6, tension_type=0,
    )
    assert [header for header, _ in requests] == ["ADD-PRE-STRESS", "UPDATE"]
    assert requests[0][1]["force"] == 1395e6
    assert requests[0][1]["tendon_name"] == ["T1", "T2"]
    assert requests[0][1]["tension_type"] == 0
    assert "1395000000.0 Pa" in result["message"]
    assert "control stress" in result["message"]


@pytest.mark.parametrize("ids", [[3, 5], []])
def test_create_tendon_2d_preserves_native_flags_and_associations(qtmodel_wire, extended_tendons, ids):
    provider, requests = qtmodel_wire
    create = tool_fns(register_tendon_tools, provider)["create_tendon_2d"]
    arguments = dict(name="T", property_name="P", point_insert=[1, 1, 3], position_type=2,
                     control_points=[[0, 0.2, 0], [10, -0.3, 0]], vertical_bot_flags=[True, False],
                     relevant_element_ids=ids)
    if "vertical_bot_flags" not in extended_tendons:
        with pytest.raises(ToolError, match="does not support"):
            create(**arguments)
        assert requests == []
        return
    create(**arguments)
    assert [key for key, _ in requests] == ["ADD-TENDON-2D", "UPDATE"]
    assert requests[0][1] == {
        **arguments, "control_points": [[0, 0.2, 0, 1], [10, -0.3, 0, 0]],
        "group_name": "默认钢束组", "num": 1, "line_type": 1, "symmetry": 2,
        "tendon_direction": None, "control_points_lateral": None, "rotation_angle": 0,
        "rotate_bias": None, "track_group": "默认结构组", "projection": True,
        "version": provider.version,
    }


@pytest.mark.parametrize("name", ["", "T1"])
def test_tendon_statistics_preserve_filters_and_native_units(qtmodel_wire, monkeypatch, name):
    from qtmodel.core.qt_server import QtServer

    provider, requests = qtmodel_wire
    query = tool_fns(register_query_tools, provider)["get_model_data"]
    if not hasattr(provider._mdb, "get_tendon_material_statistics"):
        with pytest.raises(ToolError, match="get_tendon_material_statistics"):
            query(kind="tendon_material_statistics", name=name)
        assert requests == []
        return
    expected = {"units": {"weight": "N"}, "summary": {"total_weight": 125.5},
                "by_material": [{"id": 1}], "by_property": [], "by_group": [], "tendons": []}
    send = Mock(return_value=json.dumps(expected))
    monkeypatch.setattr(QtServer, "send_command", send)
    result = query(kind="tendon_material_statistics", name=name)
    send.assert_called_once()
    assert send.call_args.kwargs["header"] == "GET-TENDON-MATERIAL-STATISTICS"
    assert json.loads(send.call_args.kwargs["command"]) == {
        "tendon_names": [name] if name else [], "group_names": [], "material_names": [],
        "property_names": [], "include_details": False, "only_tensioned": False,
        "version": provider.version,
    }
    assert result["data"] == expected
    assert result["units"] == expected["units"]
    assert result["source"]["selectors"]["name"] == name
