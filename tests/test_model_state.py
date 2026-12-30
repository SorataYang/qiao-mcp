"""Model lifecycle state and MCP operation guard tests."""

import pytest
from conftest import ready_model_state, tool_fns

from qiao_mcp.providers.qtmodel_provider import QtModelProvider
from qiao_mcp.tools.envelope import ToolError, _operation_for
from qiao_mcp.tools.status import register_status_tools
from qiao_mcp.tools.visualization import register_visualization_tools


def state_with(**updates):
    result = ready_model_state()
    model = result["model_state"]
    for key, value in updates.items():
        if key == "capabilities":
            model["capabilities"].update(value)
        else:
            model[key] = value
    return result


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("check_qiaotong_connection", "connection"),
        ("get_model_status", "connection"),
        ("get_model_edit_readiness", "connection"),
        ("get_model_summary", "model_read"),
        ("save_model_screenshot", "view"),
        ("set_view_angle", "view"),
        ("plot_analysis_result", "result_read"),
        ("execute_qtmodel_code", "model_write"),
    ],
)
def test_tool_operation_classification(name, expected):
    assert _operation_for(name) == expected


def test_get_model_status_returns_structured_snapshot(fake_provider):
    fns = tool_fns(register_status_tools, fake_provider)
    result = fns["get_model_status"]()
    assert result["status"] == "model_state"
    assert result["model_state"]["is_base_stage"] is True
    assert result["model_state"]["capabilities"]["modify_model"] is True


def test_model_summary_is_blocked_without_open_model(fake_provider):
    fake_provider.get_model_state = lambda: state_with(
        model_opened=False,
        phase="start_page",
        stage_name=None,
        is_base_stage=False,
        capabilities={"read_model": False},
    )
    fns = tool_fns(register_status_tools, fake_provider)

    with pytest.raises(ToolError, match="model_read"):
        fns["get_model_summary"]()

    assert fake_provider._mdb.calls == []


def test_view_tool_requires_view_capability(fake_provider):
    fake_provider.get_model_state = lambda: state_with(
        capabilities={"view_model": False}
    )
    fns = tool_fns(register_visualization_tools, fake_provider)

    with pytest.raises(ToolError, match="view_model"):
        fns["set_view_angle"](angle_preset="iso")

    assert fake_provider._odb.calls == []


def test_plot_result_requires_result_capability(fake_provider):
    fake_provider.get_model_state = lambda: state_with(
        capabilities={"query_results": False}
    )
    fns = tool_fns(register_visualization_tools, fake_provider)

    with pytest.raises(ToolError, match="query_results"):
        fns["plot_analysis_result"](result_type="displacement")


def test_lifecycle_is_blocked_while_solving(fake_provider):
    fake_provider.get_model_state = lambda: state_with(
        phase="solving",
        is_solving=True,
    )
    with pytest.raises(RuntimeError, match="正在求解"):
        fake_provider.ensure_operation_allowed("lifecycle")


def test_lifecycle_requires_known_state(fake_provider):
    fake_provider.get_model_state = lambda: {
        "status": "state_unknown",
        "message": "状态不可用",
        "action": "升级桥通",
    }
    with pytest.raises(RuntimeError, match="状态不可用"):
        fake_provider.ensure_operation_allowed("lifecycle")


def test_guard_unavailable_allows_operations(fake_provider):
    """qtmodel 缺少 get_model_state 时在桌面模式放行。"""
    fake_provider.get_model_state = lambda: {
        "status": "guard_unavailable",
        "connected": True,
        "message": "当前安装的 qtmodel 2.8.2 不提供模型状态查询 API，已跳过状态守卫。",
        "action": "如需状态感知保护，请安装带 get_model_state 的 qtmodel 构建并同步升级桥通。",
    }
    fake_provider.ensure_operation_allowed("model_write")
    fake_provider.ensure_operation_allowed("lifecycle")


def test_real_provider_degrades_when_api_absent(monkeypatch):
    from qtmodel.core.qt_server import QtServer

    monkeypatch.delattr(QtServer, "get_model_state", raising=False)
    provider = QtModelProvider.__new__(QtModelProvider)
    provider._available = True
    provider._unavailable_reason = ""

    assert provider.get_model_state()["status"] == "guard_unavailable"
    provider.ensure_operation_allowed("model_write")
    provider.ensure_operation_allowed("lifecycle")


def test_real_provider_fails_closed_when_bridge_state_missing(monkeypatch):
    from qtmodel.core.qt_server import QtServer

    monkeypatch.setattr(
        QtServer,
        "get_model_state",
        classmethod(
            lambda cls: {
                "status": "state_unknown",
                "message": "桥通服务未提供模型状态快照。",
                "action": "请升级桥通软件以支持状态感知。",
            }
        ),
        raising=False,
    )
    provider = QtModelProvider.__new__(QtModelProvider)
    provider._available = True
    provider._unavailable_reason = ""

    assert provider.get_model_state()["status"] == "state_unknown"
    with pytest.raises(RuntimeError, match="模型状态不可用"):
        provider.ensure_operation_allowed("model_write")


def test_real_provider_enforces_upstream_snapshot_when_api_present(monkeypatch):
    from qtmodel.core.qt_server import QtServer

    snapshot = ready_model_state()
    snapshot["model_state"]["capabilities"]["modify_model"] = False
    monkeypatch.setattr(
        QtServer, "get_model_state", classmethod(lambda cls: snapshot), raising=False
    )
    provider = QtModelProvider.__new__(QtModelProvider)
    provider._available = True
    provider._unavailable_reason = ""

    assert provider.get_model_state()["status"] == "model_state"
    provider.ensure_operation_allowed("model_read")
    with pytest.raises(RuntimeError, match="capability=modify_model"):
        provider.ensure_operation_allowed("model_write")


def test_real_qtserver_state_translation_drives_guard(monkeypatch):
    from qtmodel.core.qt_server import QtServer

    if not hasattr(QtServer, "get_model_state"):
        pytest.skip("installed qtmodel predates QtServer.get_model_state")
    handshake = {
        "status": "connected",
        "connected": True,
        "compatible": True,
        "client": {"qtmodel_version": "test"},
        "server": {"service": "qiaotong-python-api"},
    }
    monkeypatch.setattr(
        QtServer, "get_connection_status", classmethod(lambda cls: dict(handshake))
    )
    provider = QtModelProvider.__new__(QtModelProvider)
    provider._available = True
    provider._unavailable_reason = ""

    assert provider.get_model_state()["status"] == "state_unknown"
    with pytest.raises(RuntimeError, match="模型状态不可用"):
        provider.ensure_operation_allowed("model_read")

    handshake["server"] = {
        "service": "qiaotong-python-api",
        "model_state": ready_model_state()["model_state"],
    }
    assert provider.get_model_state()["status"] == "model_state"
    provider.ensure_operation_allowed("model_write")
