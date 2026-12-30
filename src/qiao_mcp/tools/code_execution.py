"""
MCP Tool for executing `qtmodel` Python code in the active QiaoTong session.
执行 qtmodel Python 代码工具（默认关闭，需显式开启 QIAO_MCP_ENABLE_CODE_EXEC=1，
并受模型状态守卫、工程实例绑定与 AST 静态安全护栏共同保护）
"""

from __future__ import annotations

import contextlib
import io
import json
import traceback
from typing import Any

from mcp.server.mcpserver import MCPServer

from qiao_mcp.ast_guard import (
    CODE_EXEC_ENV,
    SAFE_MODE_ENV,
    check_source,
    is_code_exec_enabled,
    is_safe_mode_enabled,
)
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
    def execute_qtmodel_code(
        code: str,
        expected_model_instance_id: str | None = None,
        expected_model_revision: str | None = None,
    ) -> CodeExecutionResult:
        """
        Execute Python code against the connected QiaoTong session (在当前桥通会话中执行 qtmodel 代码).

        DISABLED BY DEFAULT for safety: requires explicit opt-in via
        `QIAO_MCP_ENABLE_CODE_EXEC=1`. Subject to the `model_write` lifecycle
        guard, `model_instance_id` binding, and static AST checks
        (`QIAO_MCP_SAFE_MODE=1` by default).

        Supply `expected_model_instance_id` (and optionally `expected_model_revision`)
        from the user-approved target project so execution is rejected if the
        active QiaoTong project switched before dispatch.

        Args:
            code: Python source code to execute using pre-injected `mdb`, `odb`,
                  and `cdb` handles (待执行的 qtmodel Python 代码)
            expected_model_instance_id: Optional expected QiaoTong model instance ID
                to verify before executing (可选，校验目标工程实例标识)
            expected_model_revision: Optional expected model revision to verify
                before executing (可选，校验目标工程修订号)
        """
        if not is_code_exec_enabled():
            raise ToolError(
                f"CODE_EXEC_DISABLED: Arbitrary Python execution is disabled by default "
                f"(任意 Python 执行默认关闭；如需显式启用，请设置 {CODE_EXEC_ENV}=1)."
            )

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

        obs_fn = getattr(provider, "get_result_observation", None)
        observed = obs_fn() if callable(obs_fn) else {}
        actual_instance = observed.get("observed_model_instance_id")
        actual_revision = observed.get("observed_model_revision")

        if expected_model_instance_id is not None:
            if not actual_instance or actual_instance != expected_model_instance_id:
                raise ToolError(
                    "MODEL_INSTANCE_MISMATCH: Active QiaoTong project does not match the "
                    f"approved model_instance_id (expected={expected_model_instance_id!r}, "
                    f"actual={actual_instance!r}). Execution aborted "
                    "(目标工程已切换或实例标识不可验证，已拒绝执行)."
                )

        if expected_model_revision is not None:
            if not actual_revision or actual_revision != expected_model_revision:
                raise ToolError(
                    "MODEL_REVISION_MISMATCH: Active QiaoTong model revision changed after "
                    f"approval (expected={expected_model_revision!r}, "
                    f"actual={actual_revision!r}). Execution aborted "
                    "(工程修订号已变化，已拒绝执行)."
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
            model_instance_id=actual_instance,
            model_revision=actual_revision,
        )
