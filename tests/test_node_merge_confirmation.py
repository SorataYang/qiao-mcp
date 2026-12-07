"""Preserve node-merge consent and propagate rejection without a commit or retry."""
import inspect

import pytest
from conftest import tool_fns

from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.envelope import ToolError
from qiao_mcp.tools.modifications import register_modification_tools


@pytest.mark.parametrize("ids", [None, [20, 1]])
@pytest.mark.parametrize("accept", [False, True])
def test_merge_confirmation_reaches_sdk_once(qtmodel_wire, ids, accept):
    provider, requests = qtmodel_wire
    fn = tool_fns(register_modification_tools, provider)["merge_nodes"]
    if accept and "accept_warnings" not in inspect.signature(provider._mdb.merge_nodes).parameters:
        with pytest.raises(ToolError, match="accept_warnings"):
            fn(ids=ids, tolerance=.001, accept_warnings=True)
        assert requests == []
        return
    fn(ids=ids, tolerance=.001, accept_warnings=accept)
    assert [command for command, _ in requests] == ["MERGE-NODES", "UPDATE"]
    payload = requests[0][1]
    assert payload.get("ids") == ids
    assert payload["tolerance"] == .001
    assert payload.get("accept_warnings", False) is accept


def test_group_gateway_preserves_confirmation(qtmodel_wire):
    provider, requests = qtmodel_wire
    kwargs = {"node_groups": [[20, 1]], "accept_warnings": True}
    fn = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    method = getattr(provider._mdb, "merge_node_groups", None)
    if method is None or "accept_warnings" not in inspect.signature(method).parameters:
        with pytest.raises(ToolError):
            fn(api_object="mdb", method="merge_node_groups", kwargs=kwargs)
        assert requests == []
        return
    fn(api_object="mdb", method="merge_node_groups", kwargs=kwargs)
    assert [command for command, _ in requests] == ["MERGE-NODE-GROUPS", "UPDATE"]
    for key, value in kwargs.items():
        assert requests[0][1][key] == value


@pytest.mark.parametrize("accept", [False, True])
def test_failed_merge_never_retries_or_commits(fake_provider, accept):
    calls = []

    def fail(ids=None, tolerance=.0001, *, accept_warnings=False):
        calls.append((ids, tolerance, accept_warnings))
        raise RuntimeError("需要明确确认叠加影响")

    fake_provider._mdb.merge_nodes = fail
    with pytest.raises(ToolError, match="明确确认"):
        tool_fns(register_modification_tools, fake_provider)["merge_nodes"](ids=[20, 1], accept_warnings=accept)
    assert calls == [([20, 1], .0001, accept)]
    assert fake_provider._mdb.count("update_model") == 0


def test_legacy_sdk_does_not_drop_confirmation(fake_provider):
    calls = []

    def legacy(ids=None, tolerance=.0001):
        calls.append((ids, tolerance))

    fake_provider._mdb.merge_nodes = legacy
    with pytest.raises(ValueError, match="accept_warnings"):
        fake_provider.merge_nodes(ids=[20, 1], accept_warnings=True)
    assert calls == []
