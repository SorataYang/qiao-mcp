"""
MCP Tool for executing `qtmodel` Python code directly in the active QiaoTong session.
执行 qtmodel Python 代码工具（对标 execute_blender_code，默认启用 AST 安全护栏）
"""

from __future__ import annotations

import contextlib
import io
import json
import traceback
from typing import Any

from mcp.server.mcpserver import MCPServer

from qiao_mcp.ast_guard import SAFE_MODE_ENV, check_source, is_safe_mode_enabled
from qiao_mcp.providers import BridgeProvider
from qiao_mcp.tools.envelope import ToolError, ToolInputError
from qiao_mcp.tools.schemas import CodeExecutionResult


def _to_json_safe(value: Any, provider: BridgeProvider) -> Any:
    normalizer = getattr(provider, "_normalize_result", None)
    normalized = normalizer(value) if callable(normalizer) else value
    try:
        json.dumps(normalized, ensure_ascii=False, allow_nan=False)
        return normalized
    except (TypeError, ValueError):
        return repr(value)


def register_code_execution_tools(mcp: MCPServer, provider: BridgeProvider) -> None:
    """Register the `execute_qtmodel_code` tool."""

    @mcp.tool()
    def execute_qtmodel_code(code: str) -> CodeExecutionResult:
        """
        Execute Python code against the connected QiaoTong session (在当前桥通会话中执行 qtmodel 代码).

        Pre-injected variables in the execution namespace:
        - `mdb`: QiaoTong model database (`qtmodel.mdb`)
        - `odb`: QiaoTong output/view database (`qtmodel.odb`)
        - `cdb`: QiaoTong code-checking database (`qtmodel.cdb`)

        Use `print(...)` to return textual output, or assign a JSON-serializable
        value to `result` to return structured data. Commit batched `mdb` edits
        with `mdb.update_model()` once after your changes, then verify visually
        with `save_model_screenshot` or `plot_analysis_result`.

        Static AST safety checks are enabled by default (`QIAO_MCP_SAFE_MODE=1`)
        to block dangerous system, network, and file-deletion calls.

        Args:
            code: Python source code to execute using the pre-injected `mdb`, `odb`,
                  and `cdb` handles (待执行的 qtmodel Python 代码)
        """
        if not isinstance(code, str) or not code.strip():
            raise ToolInputError("code must be a non-empty Python snippet (code 不能为空)")

        safe_mode = is_safe_mode_enabled()
        if safe_mode:
            violations = check_source(code)
            if violations:
                bullet_list = "\n".join(f"- {item}" for item in violations)
                raise ToolInputError(
                    f"AST safety check blocked code execution ({SAFE_MODE_ENV}=1):\n{bullet_list}"
                )

        get_ns = getattr(provider, "get_execution_namespace", None)
        try:
            injected = dict(get_ns()) if callable(get_ns) else {}
        except Exception as exc:
            raise ToolError(f"Failed to prepare qtmodel execution session (准备执行会话失败): {exc}") from exc

        namespace: dict[str, Any] = {"__name__": "__qiao_mcp__", **injected}
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()

        try:
            compiled = compile(code, "<qiao_mcp>", "exec")
            with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
                exec(compiled, namespace)
        except Exception as exc:
            captured_out = stdout_buf.getvalue()
            captured_err = stderr_buf.getvalue()
            tb = traceback.format_exc()
            parts = [f"Error executing qtmodel code ({type(exc).__name__}: {exc})", tb.rstrip()]
            if captured_out:
                parts.append(f"stdout:\n{captured_out.rstrip()}")
            if captured_err:
                parts.append(f"stderr:\n{captured_err.rstrip()}")
            raise ToolError("\n\n".join(parts)) from exc

        stdout_text = stdout_buf.getvalue()
        stderr_text = stderr_buf.getvalue()
        combined_stdout = stdout_text if not stderr_text else (
            f"{stdout_text}\n[stderr]\n{stderr_text}" if stdout_text else f"[stderr]\n{stderr_text}"
        )

        has_result = "result" in namespace
        result_value = _to_json_safe(namespace["result"], provider) if has_result else None

        if combined_stdout.strip():
            message = combined_stdout.rstrip()
        elif has_result:
            message = f"Code executed successfully; result={result_value!r}"
        else:
            message = "Code executed successfully (代码执行成功)"

        return CodeExecutionResult(
            status="success",
            message=message,
            stdout=combined_stdout,
            result=result_value,
            safe_mode=safe_mode,
        )
