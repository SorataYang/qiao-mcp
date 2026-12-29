"""Exercise MCP scopes through the real SDK transport without a desktop."""

import asyncio
import json
import threading
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from conftest import ready_model_state, tool_fns

from qiao_mcp.domain_server import DomainMCPServer
from qiao_mcp.jobs import JobStore, start_job
from qiao_mcp.providers.qtmodel_provider import QtModelProvider
from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.catalog import register_tool_catalog
from qiao_mcp.tools.checking import register_checking_tools
from qiao_mcp.tools.envelope import ToolError, _wrap
from qiao_mcp.tools.group_management import register_group_tools
from qiao_mcp.tools.modifications import register_modification_tools


@pytest.fixture
def guarded_native(fake_provider, monkeypatch):
    import qtmodel
    from qtmodel.core.qt_server import QtServer

    if not all(callable(getattr(QtServer, name, None)) for name in (
        "require_model_instance", "require_model_revision",
    )):
        pytest.skip("Installed qtmodel lacks instance/revision contexts")
    snapshot = ready_model_state()
    snapshot["server"] = {"model_instance_guard": 1, "model_revision_schema": 1,
                          "runtime_error_schema": 1, "node_merge_confirmation": 1}
    snapshot["model_state"].update(
        model_instance_id="project-a", model_revision="state-a", history_revision="history-a",
        pending_command_count=0, model_revision_uncertain=False,
    )
    wire = SimpleNamespace(calls=[], response=lambda header, body: (200, "{}"))

    def post(cls, command, header, read_timeout):
        try:
            body = json.loads(command) if command else {}
        except ValueError:
            body = command  # Legacy file routes use a bare path.
        wire.calls.append((header, body))
        code, text = wire.response(header, body)
        return SimpleNamespace(status_code=code, text=text)

    monkeypatch.setattr(QtServer, "_ensure_connection", classmethod(lambda cls: None))
    monkeypatch.setattr(QtServer, "_last_connection_status", snapshot)
    monkeypatch.setattr(QtServer, "_post", classmethod(post))
    fake_provider._mdb, fake_provider._odb, fake_provider._cdb = qtmodel.mdb, qtmodel.odb, qtmodel.cdb
    fake_provider.get_model_state = lambda: deepcopy(snapshot)
    return fake_provider, snapshot, wire, QtServer


def assert_scope_cleared(server, wire):
    server.send_dict("UPDATE")
    assert wire.calls[-1] == ("UPDATE", {})
    assert QtModelProvider._bound_model_instance.get() is None


def test_node_batch_uses_sdk_preview_and_single_guarded_commit(guarded_native, monkeypatch):
    provider, snapshot, wire, sdk = guarded_native
    changes = {"changes": [{"node_id": 3, "z": 2.5}]}
    call = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    if not hasattr(provider._mdb, "update_nodes"):
        with pytest.raises(ToolError, match="no method"):
            call(api_object="mdb", method="update_nodes", kwargs=changes)
        assert wire.calls == []
        return
    snapshot["server"].update(pending_rollback=1, model_update_operation_name=1)
    state = snapshot["model_state"]
    state["capabilities"]["modify_model"] = False
    monkeypatch.setattr(sdk, "get_model_state", lambda: deepcopy(snapshot))
    node = {"node_id": 3, "x": 1.0, "y": 2.0, "z": 2.0}

    def respond(header, payload):
        if header == "GET-NODE-DATA":
            assert payload["ids"] == [3]
            return 200, json.dumps([node])
        assert payload["expected_model_instance_id"] == "project-a"
        if header == "MOVE-NODES-BY-OFFSETS":
            assert payload["offsets"] == [[0, 0, 0.5]]
            assert payload["expected_model_revision"] == "state-a"
            node["z"] = 2.5
            state.update(pending_command_count=1, model_revision="state-b")
            return 200, "ok"
        assert header == "UPDATE"
        assert payload["operation_name"] == "move"
        assert payload["capture_command_state"] is True
        assert payload["expected_model_revision"] == "state-b"
        state.update(pending_command_count=0, history_revision="history-b", latest_undo_id="undo-b")
        return 200, json.dumps({"success": True, "command_count": 1, "command_state": state})

    wire.response = respond
    plan = provider.call_api("mdb", "update_nodes", changes)
    assert plan["dry_run"] is True and plan["summary"]["planned_node_count"] == 1
    assert [h for h, _ in wire.calls] == ["GET-NODE-DATA"]
    state["capabilities"]["modify_model"] = True
    result = provider.call_api("mdb", "update_nodes", {
        **changes, "dry_run": False, "plan_id": plan["plan"]["plan_id"], "operation_name": "move",
    })
    assert [h for h, _ in wire.calls] == [
        "GET-NODE-DATA", "GET-NODE-DATA", "MOVE-NODES-BY-OFFSETS", "UPDATE", "GET-NODE-DATA",
    ]
    assert result["receipt"]["undo_id"] == "undo-b"
    assert result["verification"]["checked_node_count"] == 1


@pytest.mark.parametrize("change,error", [
    ({"model_instance_id": "project-b"}, "MODEL_INSTANCE_MISMATCH"),
    ({"model_revision": "state-b"}, "MODEL_REVISION_MISMATCH"),
    ({"capabilities": {"modify_model": False}}, "modify_model"),
])
def test_node_batch_checks_the_sdk_target_before_starting(guarded_native, monkeypatch, change, error):
    provider, snapshot, wire, sdk = guarded_native
    current = deepcopy(snapshot)
    current["model_state"].update(change)
    monkeypatch.setattr(sdk, "get_model_state", lambda: current)
    expected = error if hasattr(provider._mdb, "update_nodes") else "no method"
    with pytest.raises((ValueError, RuntimeError), match=expected):
        provider.call_api("mdb", "update_nodes", {"changes": [{"node_id": 1, "z": 2}], "dry_run": False})
    assert wire.calls == []
    assert_scope_cleared(sdk, wire)


@pytest.mark.parametrize("preview", [True, False])
def test_check_generation_requires_native_capabilities_and_only_commits_writes(guarded_native, preview):
    provider, snapshot, wire, sdk = guarded_native
    snapshot["model_state"]["capabilities"].update(modify_model=False, modify_check_data=True)
    call = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    args = {"standard": 3, "preview": preview, "replace": True, "importance_factor": 1.1,
            "parameters": {"local_bearing_check": True}, "combination_types": ["基本"]}
    method = "auto_generate_check_load_combinations"
    if not hasattr(provider._cdb, method):
        with pytest.raises(ToolError, match="no method"):
            call(api_object="cdb", method=method, kwargs=args)
        assert wire.calls == []
        return
    snapshot["server"]["auto_check_load_combinations"] = 1
    with pytest.raises(ToolError, match="API_NOT_OPEN"):
        call(api_object="cdb", method=method, kwargs=args)
    assert wire.calls == []
    snapshot["server"]["auto_check_load_combination_options"] = 1
    wire.response = lambda header, body: (200, '{"count":1,"replaced_names":["C1"]}')
    result = call(api_object="cdb", method=method, kwargs=args)
    assert "replaced_names" in result["message"]
    assert wire.calls[0][0] == "AUTO-GENERATE-CHECK-LOAD-COMBINATIONS"
    assert {key: wire.calls[0][1][key] for key in args} == args
    if preview:
        assert len(wire.calls) == 1
    else:
        assert wire.calls[0][1]["expected_model_instance_id"] == "project-a"
        assert wire.calls[1:] == [("UPDATE", {"expected_model_instance_id": "project-a"})]


@pytest.mark.parametrize("edit", [False, True])
@pytest.mark.parametrize("import_forces", [True, False])
def test_case_definition_and_force_import_commit_contract(guarded_native, edit, import_forces):
    provider, snapshot, wire, _ = guarded_native
    case = {"name": "C1", "standard": 1, "structure_type": 1, "group_name": ["G1"],
            "component_force_type": 0, "user_force_type": [], "cal_setting_type": 0}
    method = "update_concrete_check_case" if edit else "add_concrete_check_case"
    args = {"name": "C1", "new_name": "C2"} if edit else case
    kwargs = {**args, "import_forces": import_forces}
    if not hasattr(provider._cdb, "update_concrete_check_case"):
        with pytest.raises(ValueError, match="no method|Arguments do not match"):
            provider.call_api("cdb", method, kwargs)
        assert wire.calls == []
        return
    snapshot["server"]["concrete_check_case_definition"] = 1
    wire.response = lambda header, body: (200, json.dumps(case) if header == "GET-CONCRETE-CHECK-CASE" else "ok")
    provider.call_api("cdb", method, kwargs)
    command = method.upper().replace("_", "-") + ("" if import_forces else "-DEFINITION")
    expected = ["GET-CONCRETE-CHECK-CASE"] if edit else []
    expected.append(command)
    if edit or not import_forces:
        expected.append("UPDATE")
    assert [h for h, _ in wire.calls] == expected
    sent = dict(wire.calls)[command]
    assert {key: sent[key] for key in case} == case
    assert "import_forces" not in sent
    assert sent["expected_model_instance_id"] == "project-a"


def test_check_edit_readiness_requires_declared_capability(guarded_native):
    provider, snapshot, wire, _ = guarded_native
    query = tool_fns(register_checking_tools, provider)["get_check_data"]
    error = "API_NOT_OPEN" if hasattr(provider._cdb, "get_check_edit_readiness") else "does not support"
    with pytest.raises(ToolError, match=error):
        query(kind="edit_readiness")
    assert wire.calls == []


def test_concrete_check_setup_explicit_definition_requires_desktop_support(guarded_native):
    provider, snapshot, wire, _ = guarded_native
    setup = tool_fns(register_checking_tools, provider)["setup_concrete_check"]
    if not hasattr(provider._cdb, "update_concrete_check_case"):
        with pytest.raises(ToolError, match="import_forces"):
            setup(name="C1", import_forces=False)
        assert wire.calls == []
        return
    with pytest.raises(ToolError, match="API_NOT_OPEN"):
        setup(name="C1", import_forces=False)
    assert wire.calls == []
    snapshot["server"]["concrete_check_case_definition"] = 1
    result = setup(name="C1", import_forces=False)
    assert "Definition only" in result["message"]
    assert [header for header, _ in wire.calls] == ["ADD-CONCRETE-CHECK-CASE-DEFINITION", "UPDATE"]
    assert all(payload["expected_model_instance_id"] == "project-a" for _, payload in wire.calls)
    wire.calls.clear()
    setup(name="C2")
    assert [header for header, _ in wire.calls] == ["ADD-CONCRETE-CHECK-CASE"]


@pytest.mark.parametrize("section", ["8-J", "G7-2"])
def test_parametric_reinforcement_uses_exact_native_identifier(guarded_native, section):
    provider, snapshot, wire, _ = guarded_native
    add = tool_fns(register_checking_tools, provider)["add_parametric_reinforcement"]
    args = dict(section_id=section, has_inner=False, outer_rebar_info=[[0.016, 77, 0.05, 0.15, 1]])
    if not hasattr(provider._cdb, "get_reinforceable_sections"):
        with pytest.raises(ToolError, match="get_reinforceable_sections"):
            add(**args)
        assert wire.calls == []
        return
    with pytest.raises(ToolError, match="API_NOT_OPEN"):
        add(**args)
    snapshot["server"]["reinforceable_sections"] = 1
    with pytest.raises(ToolError, match="position"):
        add(**args, position=1)
    assert wire.calls == []
    wire.response = lambda header, body: (200, "[]")
    with pytest.raises(ToolError, match="exact section_id_name"):
        add(**args)
    assert [h for h, _ in wire.calls] == ["GET-REINFORCEABLE-SECTIONS"]
    wire.calls.clear()
    wire.response = lambda header, body: (200, json.dumps([{"section_id_name": section}]))
    result = add(**args)
    assert section in result["message"] and "I端" not in result["message"]
    assert [h for h, _ in wire.calls] == ["GET-REINFORCEABLE-SECTIONS", "ADD-PARAMETER-REINFORCEMENT", "UPDATE"]
    assert wire.calls[1][1]["sec_id"] == section
    assert wire.calls[1][1]["outer_info"] == args["outer_rebar_info"]
    assert all(payload["expected_model_instance_id"] == "project-a" for _, payload in wire.calls[1:])


def test_parametric_reinforcement_preserves_legacy_integer_target(guarded_native):
    provider, snapshot, wire, _ = guarded_native
    add = tool_fns(register_checking_tools, provider)["add_parametric_reinforcement"]
    add(section_id=8, position=1)
    assert [header for header, _ in wire.calls] == ["ADD-PARAMETER-REINFORCEMENT"]
    assert wire.calls[0][1]["sec_id"] == 8 and wire.calls[0][1]["position"] == 1


def test_unknown_commit_receipt_never_causes_a_second_update(guarded_native):
    provider, _, wire, _ = guarded_native
    call = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    if not hasattr(provider._mdb, "commit_model"):
        with pytest.raises(ToolError, match="no method"):
            call(api_object="mdb", method="commit_model")
        assert wire.calls == []
        return
    wire.response = lambda header, payload: (200, "legacy confirmation")
    with pytest.raises(ToolError, match="OUTCOME UNKNOWN.*outcome_unknown"):
        call(api_object="mdb", method="commit_model")
    assert [h for h, _ in wire.calls] == ["UPDATE"]
    assert wire.calls[0][1]["capture_command_state"] is True


@pytest.mark.parametrize("action", ["add", "update"])
@pytest.mark.parametrize("family", ["vehicle", "live_load_case"])
@pytest.mark.parametrize("outcome", ["success", "rejected", "timeout"])
def test_international_native_payload_keeps_guards_without_replay(guarded_native, action, family, outcome):
    from requests.exceptions import ReadTimeout

    provider, _, wire, sdk = guarded_native
    method = f"{action}_international_{family}"
    kwargs = {"name": "定义"}
    if family == "live_load_case":
        kwargs.update(influence_plane="影响面", sub_cases=[{"vehicle_name": "车辆", "lane_names": ["车道"]}])

    def response(header, body):
        if outcome == "timeout":
            raise ReadTimeout("reply lost")
        return (409, "strict DTO rejected") if outcome == "rejected" else (200, "")

    wire.response = response
    tool = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    with sdk.require_model_edit_ready():
        if outcome == "success":
            tool(api_object="mdb", method=method, kwargs=kwargs)
            assert len(wire.calls) == 2
            assert wire.calls[1][0] == "UPDATE"
        else:
            with pytest.raises(ToolError):
                tool(api_object="mdb", method=method, kwargs=kwargs)
            assert len(wire.calls) == 1
    for _header, payload in wire.calls:
        assert payload["expected_model_instance_id"] == "project-a"
        assert payload["require_edit_ready"] is True
        assert "version" not in payload
    wire.response = lambda header, body: (200, "")
    assert_scope_cleared(sdk, wire)


@pytest.mark.parametrize("kind", ["analysis", "concrete_check"])
def test_durable_job_submission_carries_native_instance(guarded_native, tmp_path, kind):
    provider, _, wire, sdk = guarded_native

    def response(header, body):
        if header in {"GET-PROJECT-SOLVE-STATUS", "GET-CONCRETE-CHECK-SOLVE-STATUS"}:
            return 200, json.dumps({"state": "idle", "started_at": None})
        if header in {"DO-SOLVE", "SOLVE-CONCRETE-CHECK"}:
            return 200, json.dumps({"state": "running", "started_at": "T1", "is_running": True})
        return 200, "{}"

    wire.response = response
    job = start_job(JobStore(tmp_path / "jobs.db"), provider, "request-native", {
        "kind": kind, "name": "C1" if kind == "concrete_check" else "", "show_view": False,
    })
    assert job["state"] == "running", job
    writes = [(h, b) for h, b in wire.calls if not h.startswith("GET-")]
    assert writes
    for _, body in writes:
        assert "project-a" in json.dumps(body)
    assert_scope_cleared(sdk, wire)


@pytest.mark.parametrize("layout", ["domains", "flat"])
def test_all_group_mutations_and_commits_keep_one_model(guarded_native, layout):
    provider, _, wire, sdk = guarded_native
    provider.get_model_state = Mock(side_effect=provider.get_model_state)
    server = DomainMCPServer("guard-test", catalog_layout=layout)
    register_tool_catalog(server, provider)
    fields = {"name": "girder", "element_ids": [2, 3]}
    if layout == "domains":
        result = asyncio.run(server.call_tool("edit_construction", {
            "request": {"operation": "create_structure_group", **fields},
        }))
    else:
        result = asyncio.run(server.call_tool("create_structure_group", fields))
    assert result.structured_content["status"] == "success"
    assert len(wire.calls) == 4
    assert [header for header, _ in wire.calls].count("UPDATE") == 2
    assert all(body["expected_model_instance_id"] == "project-a" for _, body in wire.calls)
    assert all("expected_model_revision" not in body for _, body in wire.calls)
    provider.get_model_state.assert_called_once_with()
    assert_scope_cleared(sdk, wire)


def test_real_sdk_handshake_supplies_instance_capability(guarded_native, monkeypatch):
    provider, snapshot, wire, sdk = guarded_native
    monkeypatch.setattr(provider, "get_model_state", QtModelProvider.get_model_state.__get__(provider))
    monkeypatch.setattr(sdk, "get_connection_status", classmethod(lambda cls: {
        "status": "connected", "connected": True, "compatible": True,
        "server": {**snapshot["server"], "model_state": snapshot["model_state"]},
    }))
    tool_fns(register_group_tools, provider)["create_structure_group"](name="girder")
    assert len(wire.calls) == 2
    assert all(body["expected_model_instance_id"] == "project-a" for _, body in wire.calls)
    assert_scope_cleared(sdk, wire)


@pytest.mark.parametrize("switch_at", ["first_write", "commit"])
def test_model_switch_rejection_stops_without_replay(guarded_native, switch_at):
    provider, _, wire, sdk = guarded_native
    current = {"instance": "project-b" if switch_at == "first_write" else "project-a"}

    def response(header, body):
        if body.get("expected_model_instance_id") != current["instance"]:
            return 400, "MODEL_INSTANCE_MISMATCH: active project changed"
        current["instance"] = "project-b"
        return 200, "{}"

    wire.response = response
    create = tool_fns(register_group_tools, provider)["create_structure_group"]
    with pytest.raises(ToolError, match="MODEL_INSTANCE_MISMATCH"):
        create(name="girder", element_ids=[2, 3])
    assert len(wire.calls) == (1 if switch_at == "first_write" else 2)
    assert all(body["expected_model_instance_id"] == "project-a" for _, body in wire.calls)
    wire.response = lambda header, body: (200, "{}")
    assert_scope_cleared(sdk, wire)


def test_unknown_write_outcome_keeps_error_and_clears_binding(guarded_native):
    provider, _, wire, sdk = guarded_native
    wire.response = lambda header, body: (504, "reply unavailable")
    create = tool_fns(register_group_tools, provider)["create_structure_group"]
    with pytest.raises(ToolError, match="OUTCOME UNKNOWN.*Do NOT retry"):
        create(name="girder")
    assert len(wire.calls) == 1 and wire.calls[0][0] != "UPDATE"
    wire.response = lambda header, body: (200, "{}")
    assert_scope_cleared(sdk, wire)


@pytest.mark.parametrize("instance", [None, "", "   ", 12, "x" * 129])
def test_advertised_guard_requires_valid_instance(guarded_native, instance):
    provider, snapshot, wire, sdk = guarded_native
    snapshot["model_state"]["model_instance_id"] = instance
    create = tool_fns(register_group_tools, provider)["create_structure_group"]
    with pytest.raises(ToolError, match="MODEL_IDENTITY_UNAVAILABLE"):
        create(name="girder")
    assert wire.calls == []
    assert_scope_cleared(sdk, wire)


@pytest.mark.parametrize("protocol", [True, "1", 2])
def test_invalid_instance_protocol_is_explicit(guarded_native, protocol):
    provider, snapshot, wire, _ = guarded_native
    snapshot["server"]["model_instance_guard"] = protocol
    with pytest.raises(RuntimeError, match="MODEL_IDENTITY_UNAVAILABLE"):
        with provider.operation_context("model_write"):
            pytest.fail("invalid protocol was accepted")
    assert wire.calls == []


@pytest.mark.parametrize("protocol", [None, 0])
def test_older_desktop_keeps_existing_write_contract(guarded_native, protocol):
    provider, snapshot, wire, _ = guarded_native
    snapshot["server"]["model_instance_guard"] = protocol
    tool_fns(register_group_tools, provider)["create_structure_group"](name="girder")
    assert len(wire.calls) == 2
    assert all("expected_model_instance_id" not in body for _, body in wire.calls)


def test_older_sdk_keeps_existing_state_guard(guarded_native, monkeypatch):
    provider, snapshot, wire, sdk = guarded_native
    monkeypatch.delattr(sdk, "require_model_instance")
    create = tool_fns(register_group_tools, provider)["create_structure_group"]
    create(name="girder")
    assert all("expected_model_instance_id" not in body for _, body in wire.calls)
    wire.calls.clear()
    snapshot["model_state"]["capabilities"]["modify_model"] = False
    with pytest.raises(ToolError, match="modify_model"):
        create(name="blocked")
    assert wire.calls == []


def test_get_payload_is_not_changed_and_nested_scope_cannot_rebind(guarded_native):
    provider, snapshot, wire, sdk = guarded_native
    with provider.operation_context("model_write"):
        sdk.send_dict("GET-MODEL-DATA", {"ids": [1]})
        assert wire.calls == [("GET-MODEL-DATA", {"ids": [1], "version": sdk.QT_VERSION})]
        snapshot["model_state"]["model_instance_id"] = "project-b"
        with pytest.raises(RuntimeError, match="MODEL_INSTANCE_MISMATCH"):
            with provider.operation_context("model_write"):
                pytest.fail("nested scope changed the target model")
        sdk.send_dict("UPDATE")
        assert wire.calls[-1][1]["expected_model_instance_id"] == "project-a"
    assert_scope_cleared(sdk, wire)


def test_read_and_initialization_keep_their_payload_contracts(guarded_native):
    provider, _, wire, _ = guarded_native
    tool_fns(register_modification_tools, provider)["initialize_model"](confirm=True)
    assert wire.calls == [("INITIAL", {}), ("UPDATE", {})]
    wire.calls.clear()
    with provider.operation_context("model_read"):
        provider._mdb.get_model_edit_readiness()
    assert len(wire.calls) == 1
    assert wire.calls[0][0].startswith("GET-")
    assert wire.calls[0][1] == {}


def test_analysis_worker_receives_instance_context(guarded_native, monkeypatch):
    provider, _, wire, sdk = guarded_native
    server = DomainMCPServer("guard-solve")
    register_tool_catalog(server, provider)
    threads = []

    def solve(**kwargs):
        threads.append(threading.get_ident())
        sdk.send_dict("DO-SOLVE")
        return {"state": "succeeded", "is_running": False}

    provider.run_analysis = solve
    result = asyncio.run(server.call_tool("analyze_model", {
        "request": {"operation": "run_analysis", "read_timeout": 60},
    }))
    assert result.structured_content["status"] == "success"
    assert threads and threads[0] != threading.get_ident()
    assert wire.calls == [("DO-SOLVE", {"expected_model_instance_id": "project-a"})]
    assert_scope_cleared(sdk, wire)


def test_concurrent_async_tools_do_not_share_instance_bindings(guarded_native):
    provider, snapshot, wire, sdk = guarded_native
    other = QtModelProvider.__new__(QtModelProvider)
    other_state = deepcopy(snapshot)
    other_state["model_state"]["model_instance_id"] = "project-b"
    other.get_model_state = lambda: other_state

    async def scenario():
        ready = asyncio.Event()

        async def first() -> str:
            ready.set()
            await asyncio.sleep(0.01)
            sdk.send_dict("UPDATE", {"caller": "a"})
            return "ok"

        async def second() -> str:
            await ready.wait()
            sdk.send_dict("UPDATE", {"caller": "b"})
            return "ok"

        await asyncio.gather(
            _wrap(first, provider, "model_write")(),
            _wrap(second, other, "model_write")(),
        )

    asyncio.run(scenario())
    assert {body["caller"]: body["expected_model_instance_id"] for _, body in wire.calls} == {
        "a": "project-a", "b": "project-b",
    }
    assert_scope_cleared(sdk, wire)


def test_cancelled_tool_clears_context(guarded_native):
    provider, _, wire, sdk = guarded_native

    async def cancelled() -> str:
        sdk.send_dict("UPDATE")
        raise asyncio.CancelledError

    async def scenario():
        with pytest.raises(asyncio.CancelledError):
            await _wrap(cancelled, provider, "model_write")()
        assert_scope_cleared(sdk, wire)

    asyncio.run(scenario())


def test_gateway_write_and_undo_use_their_own_contexts(guarded_native):
    provider, _, wire, sdk = guarded_native
    call = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    call(api_object="mdb", method="undo_model")
    assert wire.calls == [("UNDO", {
        "expected_model_instance_id": "project-a",
        "expected_model_revision": "state-a",
        "expected_history_revision": "history-a",
    })]
    wire.calls.clear()
    call(api_object="mdb", method="add_structure_group", kwargs={"name": "girder"})
    assert len(wire.calls) == 2
    assert all(body["expected_model_instance_id"] == "project-a" for _, body in wire.calls)
    assert all("expected_model_revision" not in body for _, body in wire.calls)
    assert_scope_cleared(sdk, wire)


def test_stale_undo_is_not_replayed(guarded_native):
    provider, _, wire, sdk = guarded_native
    wire.response = lambda header, body: (400, "MODEL_REVISION_MISMATCH")
    call = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    with pytest.raises(ToolError, match="MODEL_REVISION_MISMATCH"):
        call(api_object="mdb", method="undo_model")
    assert len(wire.calls) == 1 and wire.calls[0][0] == "UNDO"
    wire.response = lambda header, body: (200, "{}")
    assert_scope_cleared(sdk, wire)


@pytest.mark.parametrize("update,error", [
    ({"model_revision": ""}, "MODEL_REVISION_UNAVAILABLE"),
    ({"history_revision": None}, "MODEL_REVISION_UNAVAILABLE"),
    ({"pending_command_count": True}, "MODEL_REVISION_UNAVAILABLE"),
    ({"pending_command_count": -1}, "MODEL_REVISION_UNAVAILABLE"),
    ({"pending_command_count": 1}, "MODEL_REVISION_UNCERTAIN"),
    ({"model_revision_uncertain": "false"}, "MODEL_REVISION_UNAVAILABLE"),
    ({"model_revision_uncertain": True}, "MODEL_REVISION_UNCERTAIN"),
])
def test_undo_requires_valid_settled_revision(guarded_native, update, error):
    provider, snapshot, wire, sdk = guarded_native
    snapshot["model_state"].update(update)
    call = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    with pytest.raises(ToolError, match=error):
        call(api_object="mdb", method="undo_model")
    assert wire.calls == []
    assert_scope_cleared(sdk, wire)


@pytest.mark.parametrize("missing", ["sdk", "desktop"])
def test_undo_without_new_revision_protocol_keeps_existing_behavior(guarded_native, monkeypatch, missing):
    provider, snapshot, wire, sdk = guarded_native
    if missing == "sdk":
        monkeypatch.delattr(sdk, "require_model_revision")
    else:
        snapshot["server"].pop("model_revision_schema")
    call = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    call(api_object="mdb", method="undo_model")
    assert wire.calls == [("UNDO", {"expected_model_instance_id": "project-a"})]
    assert_scope_cleared(sdk, wire)


@pytest.mark.parametrize("method,path", [
    ("open_file", "C:/bridge test/model.bfmd"),
    ("save_file", "C:/bridge test/model.bfmd"),
    ("import_file", "C:/bridge test/model.mct"),
])
def test_native_file_routes_keep_bare_paths(guarded_native, method, path):
    provider, _, wire, sdk = guarded_native
    call = tool_fns(register_api_gateway_tools, provider)["call_qtmodel_api"]
    call(api_object="mdb", method=method, kwargs={"file_path": path})
    assert wire.calls[0][1] == path
    assert len(wire.calls) == (2 if method == "import_file" else 1)
    if method == "import_file":
        assert wire.calls[1] == ("UPDATE", {})
    assert_scope_cleared(sdk, wire)
