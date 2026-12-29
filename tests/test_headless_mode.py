"""Offline tests for environment/CLI-driven headless QiaoTong mode (Plan A)."""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from contextvars import ContextVar
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from conftest import ready_model_state, tool_fns
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from qiao_mcp.headless import (
    HEADLESS_ENV,
    HEADLESS_EXE_ENV,
    HEADLESS_LOG_DIR_ENV,
    HEADLESS_PORT_ENV,
    HEADLESS_REUSABLE_ENV,
    HEADLESS_SHOW_CONSOLE_ENV,
    HEADLESS_TIMEOUT_ENV,
    HeadlessConfig,
    HeadlessSessionManager,
)
from qiao_mcp.providers.qtmodel_provider import QtModelProvider
from qiao_mcp.resources import register_resources
from qiao_mcp.tools import register_modeling_tools
from qiao_mcp.tools.api_gateway import register_api_gateway_tools
from qiao_mcp.tools.checking import register_checking_tools
from qiao_mcp.tools.envelope import ToolError
from qiao_mcp.tools.jobs import register_job_tools

_TEST_HEADLESS_CTX: ContextVar[object | None] = ContextVar("test_headless_ctx", default=None)


class FakeHeadlessSession:
    """Mimics qtmodel's HeadlessSession thread affinity and ContextVar binding."""

    def __init__(self, config: HeadlessConfig) -> None:
        self.config = config
        self.thread = threading.current_thread()
        self.pid = 42424
        self.log_path = "C:/tmp/qtmodel-runs/run-1.jsonl"
        self.run_status = {"state": "ready", "phase": "就绪"}
        self.closed = False
        self.close_threads: list[threading.Thread] = []
        self._key = "secret-session-key"
        self._session_id = "secret-session-id"
        self._token = _TEST_HEADLESS_CTX.set(self)

    def assert_on_owner_thread(self) -> None:
        assert threading.current_thread() is self.thread, "Headless call ran on wrong thread"
        assert _TEST_HEADLESS_CTX.get() is self, "Headless ContextVar missing on worker thread"
        assert not self.closed

    def close(self) -> None:
        assert threading.current_thread() is self.thread, "close() must run on owning thread"
        self.close_threads.append(threading.current_thread())
        if not self.closed:
            self.closed = True
            _TEST_HEADLESS_CTX.reset(self._token)


# ── HeadlessConfig.from_env ────────────────────────────────────────────


@pytest.mark.parametrize("raw", [None, "", "0", "false", "FALSE", "no", "off", "  "])
def test_headless_config_disabled_by_default(raw):
    env = {} if raw is None else {HEADLESS_ENV: raw}
    assert HeadlessConfig.from_env(env) is None


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", "yes", "on", " True "])
def test_headless_config_enabled_defaults(raw):
    cfg = HeadlessConfig.from_env({HEADLESS_ENV: raw})
    assert cfg == HeadlessConfig(
        exe_path=None,
        timeout=60.0,
        port=None,
        log_dir=None,
        show_console=False,
        strict=True,
    )


def test_headless_config_parses_all_env_options():
    cfg = HeadlessConfig.from_env({
        HEADLESS_ENV: "1",
        HEADLESS_EXE_ENV: "C:/QiaoTong/Qiaotong.exe",
        HEADLESS_TIMEOUT_ENV: "120.5",
        HEADLESS_PORT_ENV: "18372",
        HEADLESS_LOG_DIR_ENV: "C:/logs/qt",
        HEADLESS_SHOW_CONSOLE_ENV: "true",
        HEADLESS_REUSABLE_ENV: "1",
    })
    assert cfg == HeadlessConfig(
        exe_path="C:/QiaoTong/Qiaotong.exe",
        timeout=120.5,
        port=18372,
        log_dir="C:/logs/qt",
        show_console=True,
        strict=False,
    )


@pytest.mark.parametrize("env", [
    {HEADLESS_ENV: "maybe"},
    {HEADLESS_ENV: "1", HEADLESS_TIMEOUT_ENV: "0"},
    {HEADLESS_ENV: "1", HEADLESS_TIMEOUT_ENV: "-5"},
    {HEADLESS_ENV: "1", HEADLESS_TIMEOUT_ENV: "nan"},
    {HEADLESS_ENV: "1", HEADLESS_TIMEOUT_ENV: "abc"},
    {HEADLESS_ENV: "1", HEADLESS_PORT_ENV: "80"},
    {HEADLESS_ENV: "1", HEADLESS_PORT_ENV: "55125"},
    {HEADLESS_ENV: "1", HEADLESS_PORT_ENV: "55585"},
    {HEADLESS_ENV: "1", HEADLESS_PORT_ENV: "70000"},
    {HEADLESS_ENV: "1", HEADLESS_PORT_ENV: "notaport"},
    {HEADLESS_ENV: "1", HEADLESS_REUSABLE_ENV: "2"},
])
def test_headless_config_rejects_invalid_values(env):
    with pytest.raises(ValueError):
        HeadlessConfig.from_env(env)


# ── HeadlessSessionManager lifecycle & thread affinity ─────────────────


def test_manager_is_lazy_reentrant_and_closes_on_owner_thread():
    created: list[FakeHeadlessSession] = []

    def factory(cfg: HeadlessConfig) -> FakeHeadlessSession:
        sess = FakeHeadlessSession(cfg)
        created.append(sess)
        return sess

    manager = HeadlessSessionManager(HeadlessConfig(port=18372), session_factory=factory)
    assert created == []
    assert manager.diagnostics()["started"] is False

    # First ensure_session spawns the worker thread and creates the session once.
    sess = manager.ensure_session()
    assert len(created) == 1
    assert manager.ensure_session() is sess
    assert sess.thread is not threading.current_thread()

    # Sync + nested re-entrant run stay on the exact same worker thread.
    def outer() -> str:
        sess.assert_on_owner_thread()
        return manager.run(inner)

    def inner() -> str:
        sess.assert_on_owner_thread()
        return "ok"

    assert manager.run(outer) == "ok"

    # Async run_async also executes on the exact same worker thread with ContextVar intact.
    async def check_async() -> str:
        def work() -> str:
            sess.assert_on_owner_thread()
            return "async-ok"

        return await manager.run_async(work)

    assert asyncio.run(check_async()) == "async-ok"

    # Diagnostics expose safe metadata and never leak secrets.
    diag = manager.diagnostics()
    assert diag["enabled"] is True
    assert diag["started"] is True
    assert diag["closed"] is False
    assert diag["pid"] == 42424
    assert diag["port"] == 18372
    assert "secret" not in json.dumps(diag)

    # Close runs on the owning thread and is idempotent.
    manager.close()
    manager.close()
    assert sess.closed is True
    assert sess.close_threads == [sess.thread]
    with pytest.raises(RuntimeError, match="HEADLESS_CLOSED"):
        manager.ensure_session()


def test_manager_reports_exited_session_without_restarting():
    created: list[FakeHeadlessSession] = []
    manager = HeadlessSessionManager(
        HeadlessConfig(),
        session_factory=lambda cfg: (created.append(FakeHeadlessSession(cfg)) or created[-1]),
    )
    try:
        sess = manager.ensure_session()
        manager.run(sess.close)
        with pytest.raises(RuntimeError, match="HEADLESS_DISCONNECTED"):
            manager.ensure_session()
        assert len(created) == 1
    finally:
        manager.close()


# ── QtModelProvider + envelope + async solves + resources + jobs ───────


def _make_headless_provider(session_factory):
    provider = QtModelProvider.__new__(QtModelProvider)
    provider._mdb = SimpleNamespace()
    provider._odb = SimpleNamespace()
    provider._cdb = SimpleNamespace()
    provider._available = True
    provider._unavailable_reason = ""
    provider._probe_cache = None
    provider._probe_at = 0.0
    provider._headless = HeadlessSessionManager(HeadlessConfig(), session_factory=session_factory)
    return provider


def test_provider_headless_connection_status_and_startup_failure(monkeypatch):
    from qtmodel.core.qt_server import QtServer

    sessions: list[FakeHeadlessSession] = []
    provider = _make_headless_provider(
        lambda cfg: (sessions.append(FakeHeadlessSession(cfg)) or sessions[-1])
    )
    try:
        assert provider.is_headless is True
        assert sessions == []  # Lazy: not launched until first backend call.

        def fake_status():
            sessions[0].assert_on_owner_thread()
            return {
                "status": "connected",
                "connected": True,
                "compatible": True,
                "client": {"qtmodel_version": "2.10.1"},
                "server": {"headless": True, "process_id": 42424},
            }

        monkeypatch.setattr(QtServer, "get_connection_status", staticmethod(fake_status))
        status = provider.get_connection_status()
        assert status["connected"] is True
        assert status["client"]["headless"]["pid"] == 42424
        assert "Headless Mode" in provider.get_llm_instructions()
    finally:
        provider.close()

    # Startup failure returns a structured disconnected status instead of raising.
    failing = _make_headless_provider(
        lambda cfg: (_ for _ in ()).throw(RuntimeError("HEADLESS_NOT_SUPPORTED: old exe"))
    )
    try:
        result = failing.get_connection_status()
        assert result["status"] == "headless_start_failed"
        assert result["connected"] is False
        assert "HEADLESS_NOT_SUPPORTED" in result["message"]
        assert result["client"]["headless"]["started"] is False
        assert failing.is_available() is False
    finally:
        failing.close()


def test_headless_missing_state_api_blocks_writes_without_probing_desktop(monkeypatch):
    from qtmodel.core.qt_server import QtServer

    monkeypatch.delattr(QtServer, "get_model_state", raising=False)
    probe = Mock(side_effect=AssertionError("unexpected desktop probe"))
    monkeypatch.setattr(QtServer, "get_connection_status", probe)
    factory = Mock(side_effect=RuntimeError("unsupported SDK"))
    provider = _make_headless_provider(factory)
    provider._mdb.add_nodes = Mock()
    provider._mdb.update_model = Mock()
    # Keep the actual state probe instead of tool_fns' default ready snapshot.
    monkeypatch.setattr(provider, "get_model_state", provider.get_model_state)
    try:
        tools = tool_fns(register_modeling_tools, provider)
        with pytest.raises(ToolError, match="HEADLESS_SDK_UNSUPPORTED"):
            tools["create_nodes"](node_data=[[0.0, 0.0, 0.0]])
        with pytest.raises(RuntimeError, match="HEADLESS_SDK_UNSUPPORTED"):
            provider.ensure_operation_allowed("lifecycle")
        assert provider.get_model_state()["connected"] is False
        provider._mdb.add_nodes.assert_not_called()
        provider._mdb.update_model.assert_not_called()
        factory.assert_not_called()
        probe.assert_not_called()
    finally:
        provider.close()


@pytest.mark.parametrize("direct", [False, True])
def test_capabilities_start_and_use_the_headless_session_on_first_call(direct):
    factory = Mock(side_effect=FakeHeadlessSession)
    provider = _make_headless_provider(factory)

    def capabilities():
        session = _TEST_HEADLESS_CTX.get()
        assert isinstance(session, FakeHeadlessSession)
        session.assert_on_owner_thread()
        return {"ready": True}

    provider._mdb.get_capabilities = capabilities
    try:
        tools = tool_fns(register_api_gateway_tools, provider)
        tools["list_qtmodel_api"](api_object="mdb", pattern="get_capabilities")
        factory.assert_not_called()
        if direct:
            assert provider.call_api("mdb", "get_capabilities") == {"ready": True}
        else:
            result = tools["call_qtmodel_api"](api_object="mdb", method="get_capabilities")
            assert result["status"] == "success"
        factory.assert_called_once()
    finally:
        provider.close()


@pytest.mark.parametrize("failure", ["unsupported", "failed", "closed"])
def test_capabilities_never_fall_back_to_desktop(monkeypatch, failure):
    import qtmodel

    starter = Mock(side_effect=RuntimeError("HEADLESS_START_FAILED"))
    if failure == "closed":
        starter = Mock(return_value=SimpleNamespace(closed=True))
    monkeypatch.setattr(qtmodel, "start_headless", None if failure == "unsupported" else starter, raising=False)
    monkeypatch.setattr(qtmodel, "headless_session", None, raising=False)
    provider = _make_headless_provider(None)
    provider._mdb.get_capabilities = Mock(return_value={"ready": True})
    try:
        tools = tool_fns(register_api_gateway_tools, provider)
        with pytest.raises(ToolError, match="HEADLESS_"):
            tools["call_qtmodel_api"](api_object="mdb", method="get_capabilities")
        provider._mdb.get_capabilities.assert_not_called()
    finally:
        provider.close()


def test_sync_and_async_tools_run_on_headless_owner_thread(monkeypatch):
    sessions: list[FakeHeadlessSession] = []
    provider = _make_headless_provider(
        lambda cfg: (sessions.append(FakeHeadlessSession(cfg)) or sessions[-1])
    )
    try:
        def fake_state():
            provider._ensure_headless_ready()
            sessions[0].assert_on_owner_thread()
            return ready_model_state()

        provider.get_model_state = fake_state

        # Sync tool: operation_context + tool body both execute on the owner thread.
        def add_nodes(**kwargs):
            sessions[0].assert_on_owner_thread()

        provider._mdb.add_nodes = add_nodes
        provider._mdb.update_model = lambda: sessions[0].assert_on_owner_thread()
        modeling = tool_fns(register_modeling_tools, provider)
        res = modeling["create_nodes"](node_data=[[0.0, 0.0, 0.0]])
        assert res["status"] == "success"
        assert len(sessions) == 1

        # Async run_analysis: deferred operation_context + solve run on the owner thread.
        solve_threads: list[threading.Thread] = []

        def fake_do_solve(**kwargs):
            sessions[0].assert_on_owner_thread()
            solve_threads.append(threading.current_thread())
            return {"state": "succeeded", "ok": True, "is_running": False}

        provider._mdb.do_solve = fake_do_solve
        ctx = SimpleNamespace(report_progress=Mock())
        out = asyncio.run(modeling["run_analysis"](ctx=ctx, read_timeout=30))
        assert out["status"] == "success"
        assert solve_threads == [sessions[0].thread]

        # Async run_concrete_check: deferred operation_context + check run on the owner thread.
        check_threads: list[threading.Thread] = []

        def fake_solve_check(**kwargs):
            sessions[0].assert_on_owner_thread()
            check_threads.append(threading.current_thread())
            return {"state": "succeeded", "ok": True, "is_running": False}

        provider.solve_concrete_check = fake_solve_check
        checking = tool_fns(register_checking_tools, provider)
        check_out = asyncio.run(checking["run_concrete_check"](ctx=ctx, name="C1", max_wait_seconds=30))
        assert check_out["status"] == "success"
        assert check_threads == [sessions[0].thread]

        # Guard rejection still blocks async tools in headless mode on the owner thread.
        blocked_state = ready_model_state()
        blocked_state["model_state"]["capabilities"]["run_analysis"] = False
        provider.get_model_state = lambda: (
            sessions[0].assert_on_owner_thread() or blocked_state
        )
        with pytest.raises(ToolError, match="run_analysis"):
            asyncio.run(modeling["run_analysis"](ctx=ctx, read_timeout=30))
    finally:
        provider.close()


def test_resources_and_jobs_run_on_headless_owner_thread(monkeypatch, tmp_path):
    sessions: list[FakeHeadlessSession] = []
    provider = _make_headless_provider(
        lambda cfg: (sessions.append(FakeHeadlessSession(cfg)) or sessions[-1])
    )
    try:
        provider._headless.ensure_session()
        provider.get_model_state = lambda: (
            sessions[0].assert_on_owner_thread() or ready_model_state()
        )
        provider.get_model_summary = lambda: (
            sessions[0].assert_on_owner_thread() or {"node_count": 3}
        )

        # Resources execute on the headless worker thread.
        registered_resources: dict[str, object] = {}

        class MiniMCP:
            def resource(self, uri: str):
                def wrap(fn):
                    registered_resources[uri] = fn
                    return fn
                return wrap

        register_resources(MiniMCP(), provider)  # type: ignore[arg-type]
        summary_json = asyncio.run(registered_resources["bridge://model/summary"]())  # type: ignore[operator]
        assert json.loads(summary_json) == {"node_count": 3}

        # Durable jobs execute start_job / refresh_job on the headless worker thread.
        monkeypatch.setenv("QIAO_MCP_JOB_DB", str(tmp_path / "jobs.sqlite3"))
        job_threads: list[threading.Thread] = []

        def fake_start(store, prov, request_id, params):
            sessions[0].assert_on_owner_thread()
            job_threads.append(threading.current_thread())
            return {
                "job_id": "job-1",
                "request_id": request_id,
                "parameters": params,
                "model_instance_id": "inst-1",
                "submitted_model_revision": "r1",
                "state": "running",
                "created_at": 1.0,
                "updated_at": 1.0,
                "backend_started_at": "2026-12-25T00:00:00Z",
                "result": None,
                "error": None,
            }

        monkeypatch.setattr("qiao_mcp.tools.jobs.start_job", fake_start)
        job_tools = tool_fns(register_job_tools, provider)
        job_res = asyncio.run(job_tools["start_analysis_job"](request_id="req-headless-1"))
        assert job_res["status"] == "success"
        assert job_res["job"]["job_id"] == "job-1"
        assert job_threads == [sessions[0].thread]
    finally:
        provider.close()


def test_server_cli_parses_headless_options(monkeypatch):
    from qiao_mcp import server

    args = server._parse_cli_args([
        "--headless",
        "--headless-exe", "C:/QiaoTong/Qiaotong.exe",
        "--headless-port", "19000",
        "--headless-timeout", "90",
        "--headless-log-dir", "C:/logs",
        "--headless-show-console",
        "--headless-reusable",
    ])
    captured: list[HeadlessConfig] = []
    dummy = SimpleNamespace(
        name="qtmodel",
        get_software_name=lambda: "QiaoTong (桥通)",
        configure_headless=lambda cfg: captured.append(cfg),
    )
    monkeypatch.setattr(server, "provider", dummy)
    monkeypatch.delenv(HEADLESS_ENV, raising=False)
    server._apply_cli_headless(args)
    assert captured == [
        HeadlessConfig(
            exe_path="C:/QiaoTong/Qiaotong.exe",
            timeout=90.0,
            port=19000,
            log_dir="C:/logs",
            show_console=True,
            strict=False,
        )
    ]


@pytest.mark.parametrize("enabled", [None, "0", "1"])
def test_headless_cli_inherits_env_and_explicit_options_win(monkeypatch, enabled):
    from qiao_mcp import server

    if enabled is None:
        monkeypatch.delenv(HEADLESS_ENV, raising=False)
    else:
        monkeypatch.setenv(HEADLESS_ENV, enabled)
    monkeypatch.setenv(HEADLESS_EXE_ENV, "C:/custom/Qiaotong.exe")
    monkeypatch.setenv(HEADLESS_TIMEOUT_ENV, "163")
    monkeypatch.setenv(HEADLESS_PORT_ENV, "18372")
    monkeypatch.setenv(HEADLESS_LOG_DIR_ENV, "C:/custom/logs")
    monkeypatch.setenv(HEADLESS_SHOW_CONSOLE_ENV, "1")
    monkeypatch.setenv(HEADLESS_REUSABLE_ENV, "true")
    provider = QtModelProvider(headless=False)
    monkeypatch.setattr(server, "provider", provider)
    try:
        server._apply_cli_headless(server._parse_cli_args(["--headless"]))
        assert provider._headless.config == HeadlessConfig(
            exe_path="C:/custom/Qiaotong.exe", timeout=163, port=18372,
            log_dir="C:/custom/logs", show_console=True, strict=False,
        )
        server._apply_cli_headless(server._parse_cli_args([
            "--headless-exe", "C:/other/Qiaotong.exe", "--headless-timeout", "91",
        ]))
        assert provider._headless.config == HeadlessConfig(
            exe_path="C:/other/Qiaotong.exe", timeout=91, port=18372,
            log_dir="C:/custom/logs", show_console=True, strict=False,
        )
        assert not provider._headless.diagnostics()["started"]
    finally:
        provider.close()


def test_headless_cli_and_env_send_identical_initialize_instructions():
    async def instructions(*flags, enabled):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "qiao_mcp.server", *flags],
            env={HEADLESS_ENV: enabled, HEADLESS_EXE_ENV: "C:/missing/Qiaotong.exe"},
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                return (await session.initialize()).instructions

    async def check():
        desktop = await instructions(enabled="0")
        env = await instructions(enabled="1")
        cli = await instructions("--headless", enabled="0")
        assert "Headless Mode" not in desktop
        assert "Headless Mode" in env and "show_view=False" in env
        assert cli == env

    asyncio.run(asyncio.wait_for(check(), timeout=45))
