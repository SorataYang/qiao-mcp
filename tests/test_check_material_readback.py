from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from conftest import ready_model_state, tool_fns

from qiao_mcp.tools.check_snapshots import register_check_snapshot_tools
from qiao_mcp.tools.envelope import ToolError


def definition():
    return {"index": 1, "name": "材料", "kind": 1, "standard": 9, "model": 7,
            "elastic_modulus": 3e10, "properties": {"Fck": 0}, "parameters": {"Fck": 25.5}}


def test_material_readback_is_full_definition_and_commits_once(fake_provider):
    data = definition()
    fake_provider._cdb.get_check_material_snapshots = Mock(return_value=[data])
    result = tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_material"](
        request={"action": "set", "definition": data})
    assert result["data"] == {"index": 1, "overridden": True, "definition": data}
    assert fake_provider._cdb.count("set_check_material") == 1
    assert fake_provider._mdb.count("update_model") == 1


def test_reset_verifies_absence_of_only_the_requested_override(fake_provider):
    fake_provider._cdb.get_check_material_snapshots = Mock(return_value=[{**definition(), "index": 2}])
    result = tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_material"](
        request={"action": "reset", "index": 1})
    assert result["data"] == {"index": 1, "overridden": False, "definition": None}
    assert fake_provider._cdb.count("remove_check_material") == 1
    assert fake_provider._mdb.count("update_model") == 1


@pytest.mark.parametrize("actual", [None, {}, [], [definition(), definition()],
    [{**definition(), "elastic_modulus": 1}], [{**definition(), "parameters": {"Fck": 25}}],
    [{**definition(), "properties": {"Fck": False}}], [{**definition(), "name": "wrong"}],
])
def test_bad_material_readback_reports_commit_without_replay(fake_provider, actual):
    fake_provider._cdb.get_check_material_snapshots = Mock(return_value=actual)
    with pytest.raises(ToolError, match="was committed, but readback failed"):
        tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_material"](
            request={"action": "set", "definition": definition()})
    assert fake_provider._cdb.count("set_check_material") == 1
    assert fake_provider._mdb.count("update_model") == 1


@pytest.mark.parametrize("records", [[definition()], [{**definition(), "index": True}]])
def test_reset_rejects_remaining_or_invalid_override(fake_provider, records):
    fake_provider._cdb.get_check_material_snapshots = Mock(return_value=records)
    with pytest.raises(ToolError, match="Do not repeat the write"):
        tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_material"](
            request={"action": "reset", "index": 1})
    assert fake_provider._cdb.count("remove_check_material") == 1


def test_missing_material_getter_is_rejected_before_write(fake_provider):
    write = Mock()
    fake_provider._cdb = SimpleNamespace(set_check_material=write)
    with pytest.raises(ToolError, match="does not support"):
        tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_material"](
            request={"action": "set", "definition": definition()})
    write.assert_not_called()
    assert fake_provider._mdb.calls == []


def test_independent_material_snapshot_query_needs_only_model_read(fake_provider):
    state = ready_model_state()
    state["model_state"]["capabilities"].update(modify_model=False, check_model=False, run_check=False)
    fake_provider.get_model_state = lambda: state
    fake_provider._cdb.get_check_material_snapshots = Mock(return_value=[definition()])
    assert fake_provider.call_api("cdb", "get_check_material_snapshots", {}) == [definition()]
    assert fake_provider._mdb.calls == []


def test_unsupported_material_desktop_never_receives_write(fake_provider, monkeypatch):
    import qtmodel
    from qtmodel.core.qt_server import QtServer

    if not callable(getattr(qtmodel.cdb, "get_check_material_snapshots", None)):
        pytest.skip("SDK lacks complete check-material snapshots")
    fake_provider._cdb = qtmodel.cdb
    monkeypatch.setattr(QtServer, "_ensure_connection", Mock())
    monkeypatch.setattr(QtServer, "_last_connection_status", {"server": {}})
    post = Mock()
    monkeypatch.setattr(QtServer, "_post", post)
    with pytest.raises(ToolError, match="API_NOT_OPEN"):
        tool_fns(register_check_snapshot_tools, fake_provider)["manage_check_material"](
            request={"action": "set", "definition": definition()})
    post.assert_not_called()
    assert fake_provider._mdb.calls == []
