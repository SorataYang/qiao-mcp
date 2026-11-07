from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from conftest import ready_model_state, tool_fns

from qiao_mcp.tools.check_snapshots import register_check_snapshot_tools
from qiao_mcp.tools.envelope import ToolError


def definition(family="concrete"):
    return {"family": family, "index": 133, "name": "工况", "standard": 0,
            "structure_type": 0, "group_names": ["梁2", "梁1"], "component_force_type": 0,
            "force_components": [True, False, True, False, True, False] if family == "concrete" else [True] * 6,
            "calculation_setting": 0, "seismic_import_type": 0, "strengthening_method": 0}


@pytest.mark.parametrize("family", ["concrete", "seismic", "strengthening"])
def test_case_readback_retains_full_definition_and_commits_once(fake_provider, family):
    data = definition(family)
    fake_provider._cdb.get_check_case_snapshots = Mock(return_value=[data])
    result = tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_case_definition"](
        request={"action": "set", "definition": data})
    assert result["data"] == {"family": family, "index": 133, "exists": True, "definition": data}
    assert fake_provider._cdb.last("set_check_case")[2] == {"definition": data}
    assert fake_provider._cdb.count("set_check_case") == 1
    assert fake_provider._mdb.count("update_model") == 1


def test_remove_checks_family_and_id_without_requiring_other_families_absent(fake_provider):
    fake_provider._cdb.get_check_case_snapshots = Mock(return_value=[definition("seismic"), {**definition(), "index": 233}])
    result = tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_case_definition"](
        request={"action": "remove", "family": "concrete", "index": 133})
    assert result["data"] == {"family": "concrete", "index": 133, "exists": False, "definition": None}
    assert fake_provider._cdb.count("remove_check_case_snapshot") == 1
    assert fake_provider._mdb.count("update_model") == 1


@pytest.mark.parametrize("actual", [None, {}, [], [definition(), definition()], [definition("seismic")],
    [{**definition(), "group_names": ["梁1", "梁2"]}], [{**definition(), "force_components": [1, 0, 1, 0, 1, 0]}],
    [{**definition(), "name": "wrong"}], [{**definition(), "strengthening_method": 1}],
    [{key: value for key, value in definition().items() if key != "calculation_setting"}],
])
def test_bad_case_readback_reports_commit_without_replay(fake_provider, actual):
    fake_provider._cdb.get_check_case_snapshots = Mock(return_value=actual)
    with pytest.raises(ToolError, match="was committed, but readback failed"):
        tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_case_definition"](
            request={"action": "set", "definition": definition()})
    assert fake_provider._cdb.count("set_check_case") == 1
    assert fake_provider._mdb.count("update_model") == 1


@pytest.mark.parametrize("records", [[definition()], [{**definition(), "index": True}], [{**definition(), "family": "unknown"}]])
def test_remove_rejects_remaining_or_invalid_case(fake_provider, records):
    fake_provider._cdb.get_check_case_snapshots = Mock(return_value=records)
    with pytest.raises(ToolError, match="Do not repeat the write"):
        tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_case_definition"](
            request={"action": "remove", "family": "concrete", "index": 133})
    assert fake_provider._cdb.count("remove_check_case_snapshot") == 1
    assert fake_provider._mdb.count("update_model") == 1


def test_case_read_exception_does_not_replay_write(fake_provider):
    fake_provider._cdb.get_check_case_snapshots = Mock(side_effect=RuntimeError("Disconnected"))
    with pytest.raises(ToolError, match="was committed, but readback failed.*Disconnected"):
        tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_case_definition"](
            request={"action": "set", "definition": definition()})
    assert fake_provider._cdb.count("set_check_case") == 1
    assert fake_provider._mdb.count("update_model") == 1


def test_missing_case_getter_rejected_before_write(fake_provider):
    write = Mock()
    fake_provider._cdb = SimpleNamespace(set_check_case=write)
    with pytest.raises(ToolError, match="does not support"):
        tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_case_definition"](
            request={"action": "set", "definition": definition()})
    write.assert_not_called()
    assert fake_provider._mdb.calls == []


def test_case_snapshot_query_requires_only_model_read(fake_provider):
    state = ready_model_state()
    state["model_state"]["capabilities"].update(modify_model=False, check_model=False, run_check=False)
    fake_provider.get_model_state = lambda: state
    fake_provider._cdb.get_check_case_snapshots = Mock(return_value=[definition()])
    assert fake_provider.call_api("cdb", "get_check_case_snapshots", {}) == [definition()]
    assert fake_provider._mdb.calls == []


def test_unsupported_case_desktop_never_receives_write(fake_provider, monkeypatch):
    import qtmodel
    from qtmodel.core.qt_server import QtServer

    if not callable(getattr(qtmodel.cdb, "get_check_case_snapshots", None)):
        pytest.skip("SDK lacks complete check-case snapshots")
    fake_provider._cdb = qtmodel.cdb
    monkeypatch.setattr(QtServer, "_ensure_connection", Mock())
    monkeypatch.setattr(QtServer, "_last_connection_status", {"server": {}})
    post = Mock()
    monkeypatch.setattr(QtServer, "_post", post)
    with pytest.raises(ToolError, match="API_NOT_OPEN"):
        tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_case_definition"](
            request={"action": "set", "definition": definition()})
    post.assert_not_called()
    assert fake_provider._mdb.calls == []
