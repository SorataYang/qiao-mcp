"""工具注解与图像返回测试。"""

import asyncio
import struct
import zlib

from conftest import tool_fns
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.utilities.types import Image as MCPServerImage

from qiao_mcp.tools.catalog import register_tool_catalog
from qiao_mcp.tools.envelope import _annotations_for
from qiao_mcp.tools.visualization import register_visualization_tools


def _png_1x1() -> bytes:
    """构造一张最小合法 PNG，避免依赖 Pillow。"""
    def chunk(typ, data):
        c = typ + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    idat = chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
    iend = chunk(b"IEND", b"")
    return sig + ihdr + idat + iend


_PNG_BYTES = _png_1x1()


def test_readonly_annotation():
    for name in (
        "check_qiaotong_connection",
        "get_model_status",
        "get_model_edit_readiness",
        "get_model_summary",
    ):
        a = _annotations_for(name)
        assert a.read_only_hint is True
        assert a.destructive_hint is False
        assert a.idempotent_hint is True


def test_destructive_annotation():
    for name in ("save_model_screenshot", "plot_analysis_result", "execute_qtmodel_code"):
        a = _annotations_for(name)
        assert a.destructive_hint is True, f"{name} 应标记为破坏性"
        assert a.read_only_hint is False


def test_view_angle_is_idempotent_and_non_destructive():
    a = _annotations_for("set_view_angle")
    assert a.read_only_hint is False
    assert a.destructive_hint is False
    assert a.idempotent_hint is True


def test_execute_qtmodel_code_is_open_world():
    a = _annotations_for("execute_qtmodel_code")
    assert a.open_world_hint is True
    assert a.destructive_hint is True


def test_annotations_applied_on_registered_tools(fake_provider):
    mcp = MCPServer("t")
    register_tool_catalog(mcp, fake_provider)
    tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
    assert len(tools) == 8
    assert tools["get_model_summary"].annotations.read_only_hint is True
    assert tools["execute_qtmodel_code"].annotations.open_world_hint is True
    assert tools["execute_qtmodel_code"].annotations.destructive_hint is True


def test_screenshot_returns_image_content(fake_provider, tmp_path, monkeypatch):
    out = tmp_path / "shot.png"
    monkeypatch.setattr(
        fake_provider, "save_model_image",
        lambda file_path: out.write_bytes(_PNG_BYTES),
    )
    fns = tool_fns(register_visualization_tools, fake_provider)
    result = fns["save_model_screenshot"](file_path=str(out), view_angle="current")
    assert isinstance(result, MCPServerImage), "默认应返回可预览的图像内容"


def test_screenshot_path_only_when_disabled(fake_provider, tmp_path, monkeypatch):
    out = tmp_path / "shot.png"
    monkeypatch.setattr(
        fake_provider, "save_model_image",
        lambda file_path: out.write_bytes(_PNG_BYTES),
    )
    fns = tool_fns(register_visualization_tools, fake_provider)
    result = fns["save_model_screenshot"](
        file_path=str(out), view_angle="current", return_image=False
    )
    assert isinstance(result, dict) and "saved to" in result["message"]
