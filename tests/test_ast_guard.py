"""Unit tests for the static Python AST safety guard (`qiao_mcp.ast_guard`)."""

import pytest

from qiao_mcp.ast_guard import SAFE_MODE_ENV, check_source, is_safe_mode_enabled


@pytest.mark.parametrize("raw,expected", [
    (None, True),
    ("", True),
    ("1", True),
    ("true", True),
    ("TRUE", True),
    ("0", False),
    ("false", False),
    ("FALSE", False),
    ("no", False),
    ("off", False),
    (" Off ", False),
])
def test_is_safe_mode_enabled(raw, expected):
    env = {} if raw is None else {SAFE_MODE_ENV: raw}
    assert is_safe_mode_enabled(env) is expected


def test_safe_qtmodel_script_passes():
    code = """
import math
import json

mdb.add_nodes([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]])
mdb.update_model()
nodes = mdb.get_node_data()
print(json.dumps({"count": len(nodes)}))
result = {"count": len(nodes), "span": math.hypot(10.0, 0.0)}
"""
    assert check_source(code) == []


@pytest.mark.parametrize("snippet,expected_fragment", [
    ("import subprocess\nsubprocess.run(['dir'])", "Blocked import 'subprocess'"),
    ("from shutil import rmtree\nrmtree('/tmp/x')", "Blocked import from 'shutil'"),
    ("import urllib.request", "Blocked import 'urllib.request'"),
    ("import requests", "Blocked import 'requests'"),
    ("import socket", "Blocked import 'socket'"),
    ("import ctypes", "Blocked import 'ctypes'"),
    ("import importlib", "Blocked import 'importlib'"),
    ("eval('1 + 1')", "Blocked builtin call 'eval()'"),
    ("exec('x = 1')", "Blocked builtin call 'exec()'"),
    ("compile('x = 1', '<x>', 'exec')", "Blocked builtin call 'compile()'"),
    ("__import__('os')", "Blocked builtin call '__import__()'"),
    ("import os\nos.system('whoami')", "Blocked attribute call '.system()'"),
    ("import os\nos.remove('a.bfmd')", "Blocked attribute call '.remove()'"),
    ("from pathlib import Path\nPath('a.bfmd').unlink()", "Blocked attribute call '.unlink()'"),
    ("def broken(:", "SyntaxError"),
])
def test_dangerous_or_invalid_snippets_are_blocked(snippet, expected_fragment):
    violations = check_source(snippet)
    assert violations, f"Expected violation for: {snippet}"
    assert any(expected_fragment in v for v in violations), violations
