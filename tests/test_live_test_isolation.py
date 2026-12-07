"""Ensure the optional desktop test cannot initialize a discovered user model."""
from unittest.mock import Mock

import pytest
from test_end_to_end import skip_if_unavailable


def test_default_regression_does_not_discover_a_desktop(monkeypatch, tmp_path):
    from qtmodel.core.qt_server import QtServer

    monkeypatch.delenv("QIAO_MCP_RUN_LIVE_TESTS", raising=False)
    probe = Mock(side_effect=AssertionError("must not probe"))
    monkeypatch.setattr(QtServer, "get_connection_status", probe)
    with pytest.raises(pytest.skip.Exception):
        next(skip_if_unavailable.__wrapped__(tmp_path))
    probe.assert_not_called()


@pytest.mark.parametrize("opened,process_id,endpoint", [
    (True, 42, "http://localhost:55126/pythonForQt/"),
    (False, 43, "http://localhost:55126/pythonForQt/"),
    (False, 42, "http://localhost:55125/pythonForQt/"),
])
def test_live_test_rejects_an_open_model_or_wrong_target(monkeypatch, tmp_path, opened, process_id, endpoint):
    import qtmodel
    from qtmodel.core.qt_server import QtServer

    monkeypatch.setenv("QIAO_MCP_RUN_LIVE_TESTS", "1")
    monkeypatch.setenv("QIAOTONG_HTTP_URL", "http://localhost:55126/pythonForQt/")
    monkeypatch.setenv("QIAO_MCP_TEST_PROCESS_ID", "42")
    monkeypatch.setattr(QtServer, "get_connection_status", lambda: {
        "connected": True,
        "server": {"process_id": process_id, "server_path": endpoint,
                   "model_instance_guard": 1, "model_state": {"model_opened": opened}},
    })
    initialize = Mock()
    monkeypatch.setattr(qtmodel.mdb, "initial", initialize)
    with pytest.raises(AssertionError):
        next(skip_if_unavailable.__wrapped__(tmp_path))
    initialize.assert_not_called()
