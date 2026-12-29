"""共享测试设施：假 qtmodel 数据库对象与脱离真实连接的 provider。"""

import base64

import pytest

from qiao_mcp.providers.qtmodel_provider import QtModelProvider
from qiao_mcp.registration import OperationServer as MCPServer

PNG_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jG9s"
    "AAAAASUVORK5CYII="
)
PNG_BYTES = base64.b64decode(PNG_BASE64, validate=True)


def ready_model_state():
    """Stable open/base fixture state for provider-level tool unit tests."""
    return {
        "status": "model_state",
        "connected": True,
        "compatible": True,
        "model_state_schema": 1,
        "model_state": {
            "model_opened": True,
            "phase": "preprocessing",
            "application_stage": "PreStage",
            "stage_name": "基本",
            "is_base_stage": True,
            "is_solving": False,
            "has_result_data": False,
            "capabilities": {
                "read_model": True,
                "modify_model": True,
                "modify_stage_data": True,
                "query_results": True,
                "check_model": True,
                "run_check": True,
                "run_analysis": True,
                "view_model": True,
            },
        },
    }


class FakeDb:
    """记录全部方法调用的假 mdb/odb/cdb。"""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return record

    def last(self, name):
        matched = [c for c in self.calls if c[0] == name]
        assert matched, f"no call to {name}"
        return matched[-1]

    def count(self, name):
        return sum(1 for c in self.calls if c[0] == name)


@pytest.fixture
def fake_provider():
    """跳过 __init__ 的 import 探测，注入假数据库对象。"""
    p = QtModelProvider.__new__(QtModelProvider)
    p._available = True
    p._unavailable_reason = ""
    p._mdb = FakeDb()
    p._odb = FakeDb()
    p._cdb = FakeDb()
    p.get_model_state = ready_model_state
    p.get_connection_status = lambda: {
        "status": "connected", "connected": True,
        "server": {"construction_stage_definition": 1},
    }
    return p


@pytest.fixture
def stage_readback(monkeypatch):
    """Supply a known stage when a test concerns update payloads, not readback."""
    def install(provider, name, sub_steps=()):
        monkeypatch.setattr(provider._mdb, "get_stage_names", lambda: [name], raising=False)
        monkeypatch.setattr(provider._mdb, "get_construction_stage_definition", lambda stage_id: {
            "schema": 1, "stage_id": stage_id, "name": name, "sub_steps": list(sub_steps),
        }, raising=False)
    return install


@pytest.fixture
def qtmodel_wire(fake_provider, monkeypatch):
    """Run real SDK constructors and MDB/ODB fallbacks without a connection."""
    import json

    import qtmodel
    from qtmodel.core.qt_server import QtServer

    requests = []

    def record(command="", header="", read_timeout=600):
        requests.append((header, json.loads(command) if command else None))
        return ""

    fake_provider._sdk_send_command = QtServer.send_command
    monkeypatch.setattr(QtServer, "send_command", staticmethod(record))
    # SDK 2.9.5 also probes capabilities before serializing stage sub-steps.
    # This fixture exercises a supported wire contract entirely in memory.
    monkeypatch.setattr(QtServer, "get_connection_status", staticmethod(lambda: {
        "status": "connected", "connected": True, "compatible": True,
        "server": {"construction_stage_definition": 1},
    }))
    fake_provider._mdb = qtmodel.mdb
    fake_provider._odb = qtmodel.odb
    fake_provider._cdb = qtmodel.cdb
    fake_provider.get_connection_status = lambda: QtServer.get_connection_status()
    return fake_provider, requests


@pytest.fixture(scope="session")
def reviewed_qtmodel_version():
    """Use reviewed package contracts and reject stale editable metadata."""
    from importlib.metadata import version

    import qtmodel
    from packaging.version import Version

    installed = Version(version("qtmodel"))
    assert str(installed) in {
        "2.9.3", "2.9.5", "2.9.6", "2.9.7", "2.9.8", "2.9.9", "2.9.10", "2.9.11", "2.10.1",
    }, (
        f"Unreviewed qtmodel test contract: {installed}"
    )
    assert Version(qtmodel.__version__) == installed, "SDK source and installed metadata must agree"
    return installed


@pytest.fixture(scope="session")
def legacy_qtmodel(reviewed_qtmodel_version):
    """The stage/runtime contract changed after the reviewed 2.9.3 release."""
    return str(reviewed_qtmodel_version) == "2.9.3"


@pytest.fixture(scope="session")
def snapshot_qtmodel(reviewed_qtmodel_version):
    """Full settings, tracking and axle markers first shipped in 2.9.7."""
    from packaging.version import Version
    return reviewed_qtmodel_version >= Version("2.9.7")


@pytest.fixture(scope="session")
def stage_delete_requires_definition(reviewed_qtmodel_version):
    """2.9.5/2.9.6 gated deletion; 2.9.7 restored the independent desktop route."""
    return str(reviewed_qtmodel_version) in {"2.9.5", "2.9.6"}


def tool_fns(register, provider, wrap=True):
    """注册工具到临时 MCPServer 实例并返回 {工具名: 可调用函数}。

    wrap=True（默认）返回经 envelope 包装的函数，与生产一致：
    成功返回 dict，失败/校验抛 ToolError/ToolInputError。
    """
    from qiao_mcp.tools.envelope import register_tools_with_envelope

    # Existing unit tests use in-memory qtmodel facades and intentionally do
    # not connect to a running bridge. Give those facades a deterministic open
    # base-stage snapshot unless a test supplied its own state method.
    if isinstance(provider, QtModelProvider) and "get_model_state" not in vars(provider):
        provider.get_model_state = ready_model_state

    mcp = MCPServer("test")
    if wrap:
        register_tools_with_envelope(mcp, register, provider)
    else:
        register(mcp, provider)
    return {t.name: t.fn for t in mcp.registered_tools.values()}


def tool_text(result):
    """从 envelope 结果中取出可读文本，便于断言。

    成功工具返回 dict（{status, message?, ...}）；此函数把它拍平成字符串。
    """
    if isinstance(result, dict):
        parts = [str(v) for k, v in result.items() if k != "status"]
        return " ".join(parts) if parts else str(result)
    return str(result)


def run_async_tool(fn, **kwargs):
    """Invoke an async handler with the Context normally supplied by MCPServer."""
    import asyncio

    from mcp.server.mcpserver import Context

    return asyncio.run(fn(ctx=Context(), **kwargs))
