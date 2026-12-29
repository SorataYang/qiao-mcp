"""Verify operation_context model-instance and revision guard behavior."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from conftest import ready_model_state

from qiao_mcp.providers.qtmodel_provider import QtModelProvider


@pytest.fixture
def guarded_native(fake_provider, monkeypatch):
    import qtmodel
    from qtmodel.core.qt_server import QtServer

    if not all(callable(getattr(QtServer, name, None)) for name in (
        "require_model_instance", "require_model_revision",
    )):
        pytest.skip("Installed qtmodel lacks instance/revision contexts")
    snapshot = ready_model_state()
    snapshot["server"] = {"model_instance_guard": 1, "model_revision_schema": 1}
    snapshot["model_state"].update(
        model_instance_id="project-a",
        model_revision="state-a",
        history_revision="history-a",
        pending_command_count=0,
        model_revision_uncertain=False,
    )
    wire = SimpleNamespace(calls=[], response=lambda header, body: (200, "{}"))

    def post(cls, command, header, read_timeout):
        try:
            body = json.loads(command) if command else {}
        except ValueError:
            body = command
        wire.calls.append((header, body))
        code, text = wire.response(header, body)
        return SimpleNamespace(status_code=code, text=text)

    monkeypatch.setattr(QtServer, "_ensure_connection", classmethod(lambda cls: None))
    monkeypatch.setattr(QtServer, "_last_connection_status", snapshot)
    monkeypatch.setattr(QtServer, "_post", classmethod(post))
    fake_provider._mdb, fake_provider._odb, fake_provider._cdb = qtmodel.mdb, qtmodel.odb, qtmodel.cdb
    fake_provider.get_model_state = lambda: deepcopy(snapshot)
    return fake_provider, snapshot, wire, QtServer


def test_operation_context_binds_and_clears_model_instance(guarded_native):
    provider, _, wire, sdk = guarded_native
    with provider.operation_context("view"):
        assert QtModelProvider._bound_model_instance.get() == "project-a"
        assert provider.get_result_observation() == {
            "observed_model_instance_id": "project-a",
            "observed_model_revision": "state-a",
        }
        sdk.send_dict("SET-VIEW", {"direction": 1})
    assert wire.calls[-1][1]["expected_model_instance_id"] == "project-a"
    assert QtModelProvider._bound_model_instance.get() is None
    sdk.send_dict("UPDATE")
    assert wire.calls[-1] == ("UPDATE", {})


def test_operation_context_rejects_invalid_or_mismatched_instance(guarded_native):
    provider, snapshot, _, _ = guarded_native
    snapshot["model_state"]["model_instance_id"] = ""
    with pytest.raises(RuntimeError, match="MODEL_IDENTITY_UNAVAILABLE"):
        with provider.operation_context("model_write"):
            pass

    snapshot["model_state"]["model_instance_id"] = "project-a"
    with provider.operation_context("model_write"):
        snapshot["model_state"]["model_instance_id"] = "project-b"
        with pytest.raises(RuntimeError, match="MODEL_INSTANCE_MISMATCH"):
            with provider.operation_context("model_write"):
                pass


def test_operation_context_rejects_uncertain_revision_when_guarded(guarded_native):
    provider, snapshot, _, _ = guarded_native
    snapshot["model_state"]["pending_command_count"] = 2
    with pytest.raises(RuntimeError, match="MODEL_REVISION_UNCERTAIN"):
        with provider.operation_context("model_write", guard_revision=True):
            pass

    snapshot["model_state"]["pending_command_count"] = 0
    snapshot["model_state"]["model_revision_uncertain"] = True
    with pytest.raises(RuntimeError, match="MODEL_REVISION_UNCERTAIN"):
        with provider.operation_context("model_write", guard_revision=True):
            pass
