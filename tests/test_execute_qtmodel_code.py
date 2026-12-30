"""Unit tests for `execute_qtmodel_code` MCP tool (default disabled + instance binding + AST guard)."""

import pytest
from conftest import ready_model_state, tool_fns

from qiao_mcp.ast_guard import CODE_EXEC_ENV, SAFE_MODE_ENV
from qiao_mcp.tools.code_execution import register_code_execution_tools
from qiao_mcp.tools.envelope import ToolError, ToolInputError


def test_execute_code_is_disabled_by_default(fake_provider, monkeypatch):
    monkeypatch.delenv(CODE_EXEC_ENV, raising=False)
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolError, match="CODE_EXEC_DISABLED"):
        fns["execute_qtmodel_code"](code="result = 1 + 1")


def test_execute_code_injects_mdb_odb_cdb_and_captures_stdout_and_result(fake_provider, monkeypatch):
    monkeypatch.setenv(CODE_EXEC_ENV, "1")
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


def test_execute_code_enforces_model_write_guard_and_instance_revision_binding(fake_provider, monkeypatch):
    monkeypatch.setenv(CODE_EXEC_ENV, "1")

    # Blocked when modify_model is False (e.g. postprocessing)
    blocked_state = ready_model_state()
    blocked_state["model_state"]["capabilities"]["modify_model"] = False
    fake_provider.get_model_state = lambda: blocked_state
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolError, match="modify_model"):
        fns["execute_qtmodel_code"](code="result = 1")

    # When modify_model is True, mismatched instance or revision is rejected before exec
    state_a = ready_model_state()
    state_a["model_state"]["model_instance_id"] = "proj-A"
    state_a["model_state"]["model_revision"] = "rev-1"
    fake_provider.get_model_state = lambda: state_a
    fns = tool_fns(register_code_execution_tools, fake_provider)

    with pytest.raises(ToolError, match="MODEL_INSTANCE_MISMATCH"):
        fns["execute_qtmodel_code"](code="result = 1", expected_model_instance_id="proj-B")

    with pytest.raises(ToolError, match="MODEL_REVISION_MISMATCH"):
        fns["execute_qtmodel_code"](
            code="result = 1",
            expected_model_instance_id="proj-A",
            expected_model_revision="rev-2",
        )

    ok = fns["execute_qtmodel_code"](
        code="result = 42",
        expected_model_instance_id="proj-A",
        expected_model_revision="rev-1",
    )
    assert ok["result"] == 42
    assert ok["model_instance_id"] == "proj-A"
    assert ok["model_revision"] == "rev-1"


def test_execute_code_rejects_empty_snippet(fake_provider, monkeypatch):
    monkeypatch.setenv(CODE_EXEC_ENV, "1")
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolInputError, match="non-empty"):
        fns["execute_qtmodel_code"](code="   \n  ")


def test_execute_code_blocks_unsafe_code_by_default(fake_provider, monkeypatch):
    monkeypatch.setenv(CODE_EXEC_ENV, "1")
    monkeypatch.delenv(SAFE_MODE_ENV, raising=False)
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolInputError, match="AST safety check blocked"):
        fns["execute_qtmodel_code"](code="import subprocess\nsubprocess.run(['echo', 'x'])")


def test_execute_code_allows_bypass_when_safe_mode_disabled(fake_provider, monkeypatch):
    monkeypatch.setenv(CODE_EXEC_ENV, "1")
    monkeypatch.setenv(SAFE_MODE_ENV, "0")
    fns = tool_fns(register_code_execution_tools, fake_provider)
    out = fns["execute_qtmodel_code"](code="result = eval('21 + 21')")
    assert out["status"] == "success"
    assert out["safe_mode"] is False
    assert out["result"] == 42


def test_execute_code_surfaces_traceback_and_stdout_on_runtime_error(fake_provider, monkeypatch):
    monkeypatch.setenv(CODE_EXEC_ENV, "1")
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolError) as exc:
        fns["execute_qtmodel_code"](code="print('before boom')\nraise ValueError('bad span')")
    text = str(exc.value)
    assert "ValueError: bad span" in text
    assert "before boom" in text


def test_execute_code_preserves_command_outcome_unknown_error(fake_provider, monkeypatch):
    monkeypatch.setenv(CODE_EXEC_ENV, "1")

    class CommandOutcomeUnknownError(RuntimeError):
        pass

    def lost_reply():
        raise CommandOutcomeUnknownError("reply timed out")

    fake_provider._mdb.update_model = lost_reply
    fns = tool_fns(register_code_execution_tools, fake_provider)
    with pytest.raises(ToolError, match="OUTCOME UNKNOWN"):
        fns["execute_qtmodel_code"](code="mdb.update_model()")


def test_execute_code_falls_back_to_repr_for_non_json_result(fake_provider, monkeypatch):
    monkeypatch.setenv(CODE_EXEC_ENV, "1")
    fns = tool_fns(register_code_execution_tools, fake_provider)
    out = fns["execute_qtmodel_code"](code="result = {1, 2, 3}")
    assert out["status"] == "success"
    assert isinstance(out["result"], str)
    assert "1" in out["result"]


def test_get_model_summary_merges_project_metadata(fake_provider):
    fake_provider._mdb.get_model_summary = lambda: {
        "counts": {
            "nodes": 10, "elements": 9, "materials": 1, "sections": 1,
            "construction_stages": 2, "load_cases": 3, "structure_groups": 1, "boundary_groups": 1,
        }
    }
    fake_provider._mdb.get_project_metadata = lambda: {
        "project_name": "长江特大桥",
        "company": "桥梁院",
        "date": "2026-12-30",
    }
    summary = fake_provider.get_model_summary()
    assert summary["node_count"] == 10
    assert summary["project_metadata"]["project_name"] == "长江特大桥"
    assert summary["project_metadata"]["company"] == "桥梁院"
