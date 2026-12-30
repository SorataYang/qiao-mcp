"""Static Python AST safety guard for execute_qtmodel_code (inspired by blender-mcp SAFE_MODE)."""

from __future__ import annotations

import ast
import os
from collections.abc import Mapping

SAFE_MODE_ENV = "QIAO_MCP_SAFE_MODE"
CODE_EXEC_ENV = "QIAO_MCP_ENABLE_CODE_EXEC"

_FALSY_VALUES = frozenset({"0", "false", "no", "off"})
_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})

BLOCKED_MODULES = frozenset({
    "subprocess",
    "shutil",
    "socket",
    "http",
    "urllib",
    "requests",
    "httpx",
    "ftplib",
    "smtplib",
    "ctypes",
    "winreg",
    "webbrowser",
    "multiprocessing",
    "pty",
    "paramiko",
    "telnetlib",
    "importlib",
})

BLOCKED_BUILTINS = frozenset({
    "eval",
    "exec",
    "compile",
    "__import__",
    "breakpoint",
})

BLOCKED_ATTR_CALLS = frozenset({
    "system",
    "popen",
    "remove",
    "unlink",
    "rmdir",
    "removedirs",
    "rmtree",
    "spawnl",
    "spawnv",
    "spawnve",
    "execv",
    "execve",
    "execl",
})


def is_safe_mode_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True unless QIAO_MCP_SAFE_MODE is explicitly disabled (0/false/no/off)."""
    source = os.environ if env is None else env
    raw = source.get(SAFE_MODE_ENV)
    if raw is None:
        return True
    return raw.strip().lower() not in _FALSY_VALUES


def is_code_exec_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return False by default; require explicit opt-in via QIAO_MCP_ENABLE_CODE_EXEC=1."""
    source = os.environ if env is None else env
    raw = source.get(CODE_EXEC_ENV)
    if raw is None:
        return False
    return raw.strip().lower() in _TRUTHY_VALUES


def check_source(source: str) -> list[str]:
    """Statically inspect Python source and return a list of safety violations."""
    violations: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"SyntaxError at line {exc.lineno}: {exc.msg}"]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in BLOCKED_MODULES:
                    violations.append(f"Blocked import '{alias.name}' at line {node.lineno}")
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                root_mod = node.module.split(".")[0]
                if root_mod in BLOCKED_MODULES:
                    violations.append(f"Blocked import from '{node.module}' at line {node.lineno}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BLOCKED_BUILTINS:
                violations.append(f"Blocked builtin call '{node.func.id}()' at line {node.lineno}")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in BLOCKED_ATTR_CALLS:
                violations.append(f"Blocked attribute call '.{node.func.attr}()' at line {node.lineno}")

    return violations
