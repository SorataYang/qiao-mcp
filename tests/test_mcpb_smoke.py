"""Connected packaging checks must bind to an explicit desktop and remain read-only."""

import asyncio
import copy
import json
import runpy
import sys
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
URL = "http://localhost:55125/pythonForQt/"
PID = 1234
STATE = {"model_opened": True, "model_instance_id": "fixture-instance", "model_revision": "fixture-revision"}
CONNECTED = {"connection_status": "connected", "connected": True,
             "client": {"active_url": URL}, "server": {"url": URL, "service": "qiaotong-python-api",
             "process_id": PID, "model_state": STATE}}


@pytest.fixture
def builder(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return runpy.run_path(str(ROOT / "scripts/build_mcpb.py"))


@pytest.mark.parametrize("url,pid", [
    (None, PID), (URL, None), (URL, 0), (URL, -1), (URL, True),
    ("file:///pythonForQt/", PID), ("http://localhost:99999/pythonForQt/", PID),
    ("http://localhost:0/pythonForQt/", PID), ("http://user:secret@localhost/pythonForQt/", PID),
    (URL + "?key=secret", PID), (URL + "#fragment", PID), ("http://localhost/", PID),
])
def test_invalid_or_partial_target_rejected(builder, url, pid):
    with pytest.raises(ValueError):
        builder["validate_bridge_target"](url, pid)


def test_disconnected_ci_keeps_its_strict_contract(builder):
    assert builder["verify_connection"]({"connection_status": "software_not_running", "connected": False}, None, None) is None
    with pytest.raises(RuntimeError, match="Disconnected smoke found a bridge"):
        builder["verify_connection"](CONNECTED, None, None)


@pytest.mark.parametrize("field,value", [
    ("connected", False), ("connection_status", "probe_failed"),
    ("client.active_url", "http://localhost:55126/pythonForQt/"),
    ("server.url", "http://localhost:55126/pythonForQt/"),
    ("server.process_id", PID + 1), ("server.process_id", True),
    ("server.service", "unrelated-service"), ("server.model_state", None),
    ("server.model_state.model_opened", "true"),
])
def test_discovery_fallback_wrong_process_and_unknown_state_rejected(builder, field, value):
    data = copy.deepcopy(CONNECTED)
    *parents, key = field.split(".")
    target = data
    for parent in parents:
        target = target[parent]
    target[key] = value
    with pytest.raises(RuntimeError):
        builder["verify_connection"](data, URL, PID)


def test_target_with_no_smoke_rejected_before_build(builder, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["build_mcpb.py", "--no-smoke", "--bridge-url", URL,
                                    "--bridge-pid", str(PID), "--output-dir", str(tmp_path / "output")])
    with pytest.raises(SystemExit) as error:
        builder["main"]()
    assert error.value.code == 2
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("change", [None, "catalog-only", "model-read", "model-after", "process-after", "url-after", "invalid-accepted",
                                    "source-install", "external-sdk"])
def test_readonly_smoke_preserves_identity_and_model_state(builder, monkeypatch, tmp_path, change):
    manifest = json.loads((ROOT / "packaging/mcpb/manifest.json").read_text(encoding="utf-8"))
    manifest["server"]["mcp_config"]["env"]["MCPB_TEST_PATH"] = "${__dirname}"
    bundle = tmp_path / "fixture.mcpb"
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
    smoke = builder["smoke_test"]
    globals_ = smoke.__globals__
    calls = []
    parameters = []
    workdir = tmp_path / "smoke"

    @asynccontextmanager
    async def stdio(params):
        parameters.append(params)
        yield None, None

    class Session:
        def __init__(self, *_args):
            self.probes = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def initialize(self):
            return SimpleNamespace(server_info=SimpleNamespace(version=manifest["version"]))

        async def list_tools(self):
            return SimpleNamespace(tools=[SimpleNamespace(name=tool["name"]) for tool in manifest["tools"]])

        async def call_tool(self, name, arguments):
            calls.append((name, arguments))
            if name == "search_operations":
                data = {"items": [{"operation": f"fixture-{i}"} for i in range(156)], "next_offset": None}
            elif name == "get_operation_schema":
                data = {"inputSchema": {}}
            elif arguments["operation"] == "check_qiaotong_connection":
                assert change != "catalog-only", "Catalog-only smoke must never probe a desktop"
                self.probes += 1
                data = copy.deepcopy(CONNECTED)
                if self.probes == 2:
                    if change == "model-after":
                        data["server"]["model_state"]["model_revision"] = "changed"
                    elif change == "process-after":
                        data["server"]["process_id"] += 1
                    elif change == "url-after":
                        data["client"]["active_url"] = URL.replace("55125", "55126")
            elif arguments["operation"] == "get_model_status":
                data = {"connected": True, "model_state": copy.deepcopy(STATE)}
                if change == "model-read":
                    data["model_state"]["model_instance_id"] = "switched"
            else:
                assert arguments == {"operation": "create_nodes", "arguments": {"unexpected": True}}
                return SimpleNamespace(is_error=change != "invalid-accepted", structured_content={})
            return SimpleNamespace(is_error=False, structured_content=data)

    monkeypatch.setitem(globals_, "stdio_client", stdio)
    monkeypatch.setitem(globals_, "ClientSession", Session)
    monkeypatch.setitem(globals_, "check_mcpb", lambda _path: {"python": "3.11", "locked_qtmodel": "2.9.3"})
    runtime = {"python": "3.11.16", "qtmodel": "2.9.3",
               "qtmodel_path": str(workdir / ".venv/lib/qtmodel/__init__.py"),
               "qiao_mcp_path": str(workdir / ".venv/lib/qiao_mcp/__init__.py")}
    if change == "source-install":
        runtime["qiao_mcp_path"] = str(workdir / "src/qiao_mcp/__init__.py")
    elif change == "external-sdk":
        runtime["qtmodel_path"] = str(ROOT.parent / "qtmodel-release/qtmodel/__init__.py")
    probes = []

    def probe(*args, **kwargs):
        probes.append(kwargs)
        return SimpleNamespace(stdout=json.dumps(runtime))

    monkeypatch.setattr(globals_["subprocess"], "run", probe)
    if change == "catalog-only":
        report = asyncio.run(smoke(bundle, workdir, manifest, catalog_only=True))
        assert report["mode"] == "catalog-only"
        assert report["connection"] is report["model_status"] is report["final_connection"] is None
        assert report["runtime"] == runtime
    elif change:
        with pytest.raises(RuntimeError):
            asyncio.run(smoke(bundle, workdir, manifest, URL, PID))
    else:
        report = asyncio.run(smoke(bundle, workdir, manifest, URL, PID))
        assert report["mode"] == "connected"
        assert report["host_installation_verified"] is False
        assert report["model_status"]["model_state"] == STATE
        assert report["connection"] == report["final_connection"] == CONNECTED
    assert parameters[0].env == {"QIAOTONG_HTTP_URL": URL, "MCPB_TEST_PATH": str(workdir)}
    assert parameters[0].args == [value.replace("${__dirname}", str(workdir))
                                  for value in manifest["server"]["mcp_config"]["args"]]
    if probes:
        assert all(probes[0]["env"].get(key) == value for key, value in parameters[0].env.items())
        assert "PYTHONPATH" not in probes[0]["env"]
    executed = [args for name, args in calls if name == "execute_operation"]
    assert all(args["operation"] in {"check_qiaotong_connection", "get_model_status", "create_nodes"} for args in executed)
    assert [args["arguments"] for args in executed if args["operation"] == "create_nodes"] == [{"unexpected": True}]


@pytest.mark.parametrize("extra", [["--no-smoke"], ["--bridge-url", URL, "--bridge-pid", str(PID)]])
def test_catalog_only_rejects_conflicting_modes_before_build(builder, monkeypatch, tmp_path, extra):
    monkeypatch.setattr(sys, "argv", ["build_mcpb.py", "--catalog-only", *extra,
                                    "--output-dir", str(tmp_path / "output")])
    with pytest.raises(SystemExit) as error:
        builder["main"]()
    assert error.value.code == 2
    assert not (tmp_path / "output").exists()
