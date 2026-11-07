from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from conftest import ready_model_state, tool_fns

from qiao_mcp.tools.check_snapshots import register_check_snapshot_tools
from qiao_mcp.tools.envelope import ToolError


def definition(index=33):
    return {"StirrupTypeId": index, "StirrupTypeName": f"箍筋{index}", "StirrupType": 0,
            "ReinforcementTypeId": 77, "LimbsNumber": 4, "LoopsNumber": 0,
            "StirrupDiameter": 13.123456789, "StirrupSpacing": .123456789, "CoreDiameter": 0}


def states():
    before = {"definitions": [definition(), definition(55)],
              "shear": [[1, 33, 55, 0, 33], [2, 55, 33, 33, 0]], "torsion": [[1, 33, 55], [2, 0, 33]]}
    after = {"definitions": [definition(55), definition(133)],
             "shear": [[1, 133, 55, 0, 133], [2, 55, 133, 133, 0]], "torsion": [[1, 133, 55], [2, 0, 133]]}
    return before, after


def write(provider, **kwargs):
    return tool_fns(register_check_snapshot_tools, provider)["set_check_stirrup_snapshot"](**kwargs)


def test_renumber_verifies_all_six_reference_slots_and_unrelated_state(fake_provider):
    before, after = states()
    events = []
    def read():
        events.append("read")
        return before if len(events) == 1 else after
    fake_provider._cdb.get_model_stirrups = read
    fake_provider._cdb.set_check_stirrup = Mock(side_effect=lambda **kw: events.append("set"))
    fake_provider._mdb.update_model = Mock(side_effect=lambda: events.append("commit"))
    result = write(fake_provider, definition=definition(133), original_id=33)
    assert result["data"] == after
    assert events == ["read", "set", "commit", "read"]


@pytest.mark.parametrize("index,original", [(33, None), (77, None), (33, 33)])
def test_set_without_renumber_preserves_every_reference(fake_provider, index, original):
    before, _ = states()
    replacement = {**definition(index), "LimbsNumber": 6}
    after = {**deepcopy(before), "definitions": sorted(
        [d for d in before["definitions"] if d["StirrupTypeId"] != index] + [replacement], key=lambda d: d["StirrupTypeId"])}
    fake_provider._cdb.get_model_stirrups = Mock(side_effect=[before, after])
    assert write(fake_provider, definition=replacement, original_id=original)["data"] == after
    assert fake_provider._cdb.count("set_check_stirrup") == fake_provider._mdb.count("update_model") == 1


@pytest.mark.parametrize("family,slot", [("shear", i) for i in range(1, 5)] + [("torsion", i) for i in range(1, 3)])
def test_bad_reference_readback_does_not_replay(fake_provider, family, slot):
    before, after = states()
    after[family][0][slot] = 999
    fake_provider._cdb.get_model_stirrups = Mock(side_effect=[before, after])
    with pytest.raises(ToolError, match="was committed, but readback failed"):
        write(fake_provider, definition=definition(133), original_id=33)
    assert fake_provider._cdb.count("set_check_stirrup") == fake_provider._mdb.count("update_model") == 1


@pytest.mark.parametrize("bad", [None, {}, {"definitions": [], "shear": None, "torsion": []},
    {"definitions": [definition(), definition()], "shear": [], "torsion": []},
    {"definitions": [{**definition(), "StirrupType": True}], "shear": [], "torsion": []},
    {"definitions": [definition()], "shear": [[1, 0, 0, 0, 0], [1, 33, 33, 33, 33]], "torsion": []},
    {"definitions": [definition()], "shear": [], "torsion": [[1, True, 33]]},
    {"definitions": [definition()], "shear": [], "torsion": [], "unexpected": 1},
])
@pytest.mark.parametrize("after_commit", [False, True])
def test_malformed_readback_distinguishes_before_and_after_commit(fake_provider, bad, after_commit):
    before, _ = states()
    fake_provider._cdb.get_model_stirrups = Mock(side_effect=[before, bad] if after_commit else [bad])
    with pytest.raises(ToolError) as error:
        write(fake_provider, definition=definition(133), original_id=33)
    assert ("was committed, but readback failed" in str(error.value)) is after_commit
    assert fake_provider._cdb.count("set_check_stirrup") == int(after_commit)
    assert fake_provider._mdb.count("update_model") == int(after_commit)


def test_changed_unrelated_definition_fails_after_commit(fake_provider):
    before, after = states()
    after["definitions"][0]["StirrupSpacing"] = .2
    fake_provider._cdb.get_model_stirrups = Mock(side_effect=[before, after])
    with pytest.raises(ToolError, match="Do not repeat the write"):
        write(fake_provider, definition=definition(133), original_id=33)
    assert fake_provider._cdb.count("set_check_stirrup") == 1


def test_missing_getter_and_original_id_fail_before_write(fake_provider):
    setter = Mock()
    fake_provider._cdb = SimpleNamespace(set_check_stirrup=setter)
    with pytest.raises(ToolError, match="does not support"):
        write(fake_provider, definition=definition(133))
    fake_provider._cdb.get_model_stirrups = Mock(return_value=states()[0])
    with pytest.raises(ToolError, match="original_id"):
        write(fake_provider, definition=definition(133), original_id=999)
    setter.assert_not_called()
    assert fake_provider._mdb.calls == []


def test_stirrup_query_needs_model_read_only(fake_provider):
    state = ready_model_state()
    state["model_state"]["capabilities"].update(modify_model=False, check_model=False, run_check=False)
    fake_provider.get_model_state = lambda: state
    fake_provider._cdb.get_model_stirrups = Mock(return_value=states()[0])
    assert fake_provider.call_api("cdb", "get_model_stirrups", {}) == states()[0]
    assert fake_provider._mdb.calls == []


def test_readback_disconnect_reports_commit_without_retry(fake_provider):
    fake_provider._cdb.get_model_stirrups = Mock(side_effect=[states()[0], RuntimeError("disconnected")])
    with pytest.raises(ToolError, match="was committed, but readback failed.*disconnected"):
        write(fake_provider, definition=definition(133), original_id=33)
    assert fake_provider._cdb.count("set_check_stirrup") == fake_provider._mdb.count("update_model") == 1


def assign(provider, request):
    return tool_fns(register_check_snapshot_tools, provider)["set_element_stirrups"](request=request)


@pytest.mark.parametrize("shear", [None, [], [[2, 0, 55, 33, 0], [1, 33, 0, 0, 55]]])
@pytest.mark.parametrize("torsion", [None, [], [[2, 33, 55], [1, 0, 33]]])
def test_assignments_replace_only_explicit_families(fake_provider, shear, torsion):
    before, _ = states()
    expected = deepcopy(before)
    request = {"shear": shear, "torsion": torsion}
    for key, rows in request.items():
        if rows is not None:
            expected[key] = sorted(rows, key=lambda row: row[0])
    fake_provider._cdb.get_model_stirrups = Mock(side_effect=[before, expected])
    assert assign(fake_provider, request)["data"] == expected
    assert fake_provider._cdb.last("set_element_stirrups")[2] == request
    assert fake_provider._cdb.count("set_element_stirrups") == fake_provider._mdb.count("update_model") == 1


def test_omitted_assignment_families_keep_both(fake_provider):
    before, _ = states()
    fake_provider._cdb.get_model_stirrups = Mock(return_value=before)
    assert assign(fake_provider, {})["data"] == before
    assert fake_provider._cdb.last("set_element_stirrups")[2] == {"shear": None, "torsion": None}


@pytest.mark.parametrize("changed", ["shear", "torsion", "definitions", "malformed", "disconnected"])
def test_assignment_readback_rejects_partial_change_without_replay(fake_provider, changed):
    before, _ = states()
    after = {**deepcopy(before), "shear": []}
    if changed == "shear":
        after["shear"] = before["shear"]
    elif changed == "torsion":
        after["torsion"] = []
    elif changed == "definitions":
        after["definitions"][0]["LimbsNumber"] = 8
    fake_provider._cdb.get_model_stirrups = Mock(side_effect=[before,
        None if changed == "malformed" else RuntimeError("disconnected") if changed == "disconnected" else after])
    with pytest.raises(ToolError, match="was committed, but readback failed"):
        assign(fake_provider, {"shear": []})
    assert fake_provider._cdb.count("set_element_stirrups") == fake_provider._mdb.count("update_model") == 1


def test_assignment_setter_failure_does_not_commit_or_read_after(fake_provider):
    fake_provider._cdb.get_model_stirrups = Mock(return_value=states()[0])
    fake_provider._cdb.set_element_stirrups = Mock(side_effect=RuntimeError("rejected reference"))
    with pytest.raises(ToolError, match="rejected reference"):
        assign(fake_provider, {"torsion": [[1, 999, 0]]})
    fake_provider._cdb.get_model_stirrups.assert_called_once()
    fake_provider._cdb.set_element_stirrups.assert_called_once()
    assert fake_provider._mdb.calls == []
