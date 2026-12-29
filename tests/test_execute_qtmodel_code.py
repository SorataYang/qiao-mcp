"""Unit tests for `execute_qtmodel_code` MCP tool."""

import pytest
from conftest import tool_fns

from qiao_mcp.ast_guard import SAFE_MODE_ENV
from qiao_mcp.tools.code_execution import register_code_execution_tools
from qiao_mcp.tools.envelope import ToolError, ToolInputError


def test_execute_code_injects_mdb_odb_cdb_and_captures_stdout_and_result(fake_provider):
    fake_provider._mdb.add_nodes = lambda rows: fake_provider._mdb.calls.append(("add_nodes", (rows,), {}))
    fake_provider._mdb.update_model = lambda: fake_provider._mdb.calls.append(("update_model", (), {}))

    fns = tool_fns(register_code_execution_tools, fake_provider)
    out = fns["execute_qtmodel_code"](
        code=(
            "mdb.add_nodes([[0, 0, 0], [10, 0, 0]])\n"
            "mdb.update_model()\n"
            "print('created 2 nodes')\n"
            "result = {'nodes': 2, 'has_odb': odb is not None, 'has_cdb': cdb is not None}\n"
        )
    )
    assert out["status"] == "success"
    assert out["safe_mode"] is True
    assert out["stdout"] == "created 2 nodes\n"
    assert out["result"] == {"nodes": 2, "has_odb": True, "has_cdb": True}
    assert [c[0] for c in fake_provider._mdb.calls] == ["add_nodes", "update_model"]


def test_execute_code_rejects_empty_snippet(fake_provider):
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolInputError, match="non-empty"):
        fns["execute_qtmodel_code"](code="   \n  ")


def test_execute_code_blocks_unsafe_code_by_default(fake_provider, monkeypatch):
    monkeypatch.delenv(SAFE_MODE_ENV, raising=False)
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolInputError, match="AST safety check blocked"):
        fns["execute_qtmodel_code"](code="import subprocess\nsubprocess.run(['echo', 'x'])")


def test_execute_code_allows_bypass_when_safe_mode_disabled(fake_provider, monkeypatch):
    monkeypatch.setenv(SAFE_MODE_ENV, "0")
    fns = tool_fns(register_code_execution_tools, fake_provider)
    out = fns["execute_qtmodel_code"](code="result = eval('21 + 21')")
    assert out["status"] == "success"
    assert out["safe_mode"] is False
    assert out["result"] == 42


def test_execute_code_surfaces_traceback_and_stdout_on_runtime_error(fake_provider):
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolError) as exc:
        fns["execute_qtmodel_code"](code="print('before boom')\nraise ValueError('bad span')")
    text = str(exc.value)
    assert "ValueError: bad span" in text
    assert "before boom" in text


def test_execute_code_preserves_command_outcome_unknown_error(fake_provider):
    class CommandOutcomeUnknownError(RuntimeError):
        pass

    def lost_reply():
        raise CommandOutcomeUnknownError("reply timed out")

    fake_provider._mdb.update_model = lost_reply
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolError, match="OUTCOME UNKNOWN"):
        fns["execute_qtmodel_code"](code="mdb.update_model()")


def test_execute_code_falls_back_to_repr_for_non_json_result(fake_provider):
    fns = tool_fns(register_code_execution_tools, fake_provider)
    out = fns["execute_qtmodel_code"](code="result = {1, 2, 3}")
    assert out["status"] == "success"
    assert isinstance(out["result"], str)
    assert "1" in out["result"]
