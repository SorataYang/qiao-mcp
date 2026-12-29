"""
Qiao-MCP Server — Minimal MCP bridge for QiaoTong (桥通) bridge structural analysis.
桥梁智能设计极简 MCP 桥接服务器

Exposes three core primitives inspired by blender-mcp:
1. Inspect state: connection diagnostics, lifecycle state, edit readiness, model summary
2. Visual verification: camera presets, model screenshots, result contour plots
3. Execute code: run `qtmodel` Python scripts in the active desktop or headless session
"""

import argparse
import logging
import os
import sys

# Ensure stdout/stderr use UTF-8 to prevent Mojibake under Windows MCP clients
if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

from mcp.server.mcpserver import MCPServer

from qiao_mcp import __version__
from qiao_mcp.headless import (
    HEADLESS_EXE_ENV,
    HEADLESS_LOG_DIR_ENV,
    HEADLESS_PORT_ENV,
    HEADLESS_REUSABLE_ENV,
    HEADLESS_SHOW_CONSOLE_ENV,
    HEADLESS_TIMEOUT_ENV,
    HeadlessConfig,
)
from qiao_mcp.providers import PROVIDER_ENV, create_provider
from qiao_mcp.resources import register_resources
from qiao_mcp.tools.catalog import register_tool_catalog

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("qiao-mcp")

# ── Initialize Provider ───────────────────────────────────────────────

provider = create_provider()

logger.info(
    "Initialized %s adapter (%s=%s); use check_qiaotong_connection to check connectivity",
    provider.get_software_name(),
    PROVIDER_ENV,
    provider.name,
)
if reason := provider.unavailable_reason():
    logger.warning("Backend adapter diagnostic: %s", reason)

# ── Build MCP Instructions ────────────────────────────────────────────

_INSTRUCTION_PREFIX = (
    f"You are an AI assistant for bridge structural design "
    f"using {provider.get_software_name()} via Qiao-MCP.\n\n"
    "Workflow loop (Inspect -> Execute -> Verify):\n"
    "1. Inspect state: start with `check_qiaotong_connection`, `get_model_status`, "
    "`get_model_edit_readiness`, and `get_model_summary` (or `bridge://model/*` resources) "
    "before making changes.\n"
    "2. Execute code: use `execute_qtmodel_code` to run `qtmodel` Python scripts with "
    "pre-injected `mdb`, `odb`, and `cdb` handles. Static AST safety checks are enabled "
    "by default (`QIAO_MCP_SAFE_MODE=1`).\n"
    "3. Visual verification: use `set_view_angle`, `save_model_screenshot`, and "
    "`plot_analysis_result` to visually inspect geometry, staging, and analysis contours.\n\n"
    "## Software-Specific Rules\n"
)


def _create_server() -> MCPServer:
    instructions = _INSTRUCTION_PREFIX + provider.get_llm_instructions()
    server = MCPServer("qiao-mcp", instructions=instructions, version=__version__)
    register_tool_catalog(server, provider)
    register_resources(server, provider)
    return server


# ── CLI Entry Point ───────────────────────────────────────────────────

def _parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="qiao-mcp",
        description="Qiao-MCP minimal bridge server for QiaoTong structural analysis.",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        default=False,
        help="Start a managed headless QiaoTong session lazily (equivalent to QIAOTONG_HEADLESS=1).",
    )
    parser.add_argument(
        "--headless-exe",
        default=None,
        help="Path to headless-capable Qiaotong.exe (overrides QIAOTONG_HEADLESS_EXE).",
    )
    parser.add_argument(
        "--headless-port",
        type=int,
        default=None,
        help="Localhost port for the headless session (1024-65535, excluding 55125-55585).",
    )
    parser.add_argument(
        "--headless-timeout",
        type=float,
        default=None,
        help="Headless startup timeout in seconds (default: 60).",
    )
    parser.add_argument(
        "--headless-log-dir",
        default=None,
        help="Directory for headless JSONL run logs.",
    )
    parser.add_argument(
        "--headless-show-console",
        action="store_true",
        default=False,
        help="Request an independent console window when supported by Qiaotong.exe.",
    )
    parser.add_argument(
        "--headless-reusable",
        action="store_true",
        default=False,
        help="Request reusable headless mode (strict=False) when supported by Qiaotong.exe.",
    )
    return parser.parse_args(argv)


def _apply_cli_headless(args: argparse.Namespace) -> None:
    options = {
        HEADLESS_EXE_ENV: args.headless_exe,
        HEADLESS_TIMEOUT_ENV: args.headless_timeout,
        HEADLESS_PORT_ENV: args.headless_port,
        HEADLESS_LOG_DIR_ENV: args.headless_log_dir,
        HEADLESS_SHOW_CONSOLE_ENV: "1" if args.headless_show_console else None,
        HEADLESS_REUSABLE_ENV: "1" if args.headless_reusable else None,
    }
    overrides = {key: str(value) for key, value in options.items() if value is not None}
    if not args.headless and not overrides:
        return
    config = HeadlessConfig.from_options({**os.environ, **overrides})
    configure = getattr(provider, "configure_headless", None)
    if not callable(configure):
        raise ValueError(
            f"Provider {provider.name!r} does not support --headless mode "
            "(当前后端不支持无界面模式)."
        )
    configure(config)
    logger.info(
        "Configured headless mode for %s (strict=%s)",
        provider.get_software_name(),
        config.strict,
    )


def main(argv: list[str] | None = None):
    """Run the Qiao-MCP server."""
    args = _parse_cli_args(argv)
    was_headless = provider.is_headless
    _apply_cli_headless(args)
    try:
        server = (
            _create_server()
            if __name__ == "__main__" or provider.is_headless != was_headless
            else mcp
        )
        server.run(transport="stdio")
    finally:
        provider.close()


if __name__ == "__main__":
    main()
else:
    mcp = _create_server()
