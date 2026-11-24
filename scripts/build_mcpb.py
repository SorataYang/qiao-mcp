"""Build the Claude Desktop MCP Bundle (.mcpb) from the working tree.

    uv run python scripts/build_mcpb.py             # validate, pack and smoke-test
    uv run python scripts/build_mcpb.py --no-smoke  # skip the stdio check

Default smoke requires no running QiaoTong. For a read-only check against an
explicit desktop, pass --bridge-url http://localhost:55125/pythonForQt/ and
--bridge-pid PID. This does not verify installation in Claude Desktop.
Use --catalog-only to verify exact bundle installation/startup without probing
any desktop when a user session is already running.

The manifest uses the uv server type: the bundle ships the source, pyproject.toml
and uv.lock, and the host installs the locked dependencies on first launch.
Requires Node (npx) for the pinned mcpb CLI. Output goes to dist/mcpb/.
"""

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from check_mcpb import bundle_sources, check_mcpb
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "packaging" / "mcpb" / "manifest.json"
MCPB_CLI = "@anthropic-ai/mcpb@2.1.2"


def require(condition: bool, detail: object) -> None:
    if not condition:
        raise RuntimeError(str(detail))


def run(*command: str) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def npx() -> str:
    executable = shutil.which("npx")
    if executable is None:
        sys.exit("npx not found: install Node.js to run the mcpb CLI")
    return executable


def stage_bundle(stage: Path) -> None:
    for name, source in bundle_sources(ROOT).items():
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def validate_bridge_target(url: str | None, pid: int | None) -> None:
    if url is None and pid is None:
        return
    if not url or type(pid) is not int or pid <= 0:
        raise ValueError("--bridge-url and a positive --bridge-pid must be supplied together")
    try:
        parsed = urlsplit(url)
        valid = (parsed.scheme in {"http", "https"} and parsed.hostname and parsed.port != 0
                 and not parsed.username and not parsed.password and not parsed.query
                 and not parsed.fragment and parsed.path.endswith("/pythonForQt/"))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("--bridge-url must be an HTTP(S) endpoint ending in /pythonForQt/, without credentials, query or fragment")


def verify_connection(data: dict, url: str | None, pid: int | None) -> dict | None:
    validate_bridge_target(url, pid)
    if url is None:
        require(data.get("connection_status") == "software_not_running" and data.get("connected") is False,
                "Disconnected smoke found a bridge. Close it or use --bridge-url URL --bridge-pid PID for an explicit read-only check.")
        return None
    require(data.get("connection_status") == "connected" and data.get("connected") is True,
            "Expected bridge is not connected")
    client, server = data.get("client") or {}, data.get("server") or {}
    require(client.get("active_url") == url and server.get("url") == url,
            "The SDK selected another URL; fallback discovery cannot verify the requested bridge")
    require(server.get("service") == "qiaotong-python-api"
            and type(server.get("process_id")) is int and server["process_id"] == pid,
            "Bridge process identity does not match --bridge-pid")
    state = server.get("model_state")
    require(isinstance(state, dict) and type(state.get("model_opened")) is bool,
            "Bridge did not report a usable model state")
    return state


async def smoke_test(bundle: Path, workdir: Path, manifest: dict,
                     bridge_url: str | None = None, bridge_pid: int | None = None,
                     catalog_only: bool = False) -> dict:
    validate_bridge_target(bridge_url, bridge_pid)
    require(not catalog_only or bridge_url is None, "Catalog-only smoke cannot target a bridge")
    # Verify before extraction; each invocation uses a fresh retained directory.
    checked = check_mcpb(bundle)
    workdir.mkdir(parents=True)
    with zipfile.ZipFile(bundle) as archive:
        archive.extractall(workdir)
    config = manifest["server"]["mcp_config"]

    def resolve(value: str) -> str:
        return value.replace("${__dirname}", str(workdir)).replace(
            "${user_config.qiaotong_url}", bridge_url or manifest["user_config"]["qiaotong_url"]["default"])

    command = resolve(config["command"])
    args = [resolve(arg) for arg in config["args"]]
    # Exercise exactly the shipped configuration: extra test-only environment
    # overrides can hide startup failures in an actual extension host.
    env = {name: resolve(value) for name, value in config.get("env", {}).items()}
    params = StdioServerParameters(
        command=shutil.which(command) or command,
        args=args,
        # The SDK may scan fallback ports. Connected checks must verify its
        # actual URL/PID; disconnected CI must still reject any discovered bridge.
        env=env,
        cwd=workdir,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            initialized = await session.initialize()
            tools = {tool.name for tool in (await session.list_tools()).tools}
            connection, initial_state = None, None
            if not catalog_only:
                connection = await session.call_tool("execute_operation", {
                    "operation": "check_qiaotong_connection", "arguments": {},
                })
                require(not connection.is_error and bool(connection.structured_content), connection)
                initial_state = verify_connection(connection.structured_content, bridge_url, bridge_pid)
            operations = []
            offset = 0
            while offset is not None:
                page = await session.call_tool("search_operations", {"offset": offset, "limit": 50})
                require(not page.is_error and bool(page.structured_content), page)
                operations.extend(item["operation"] for item in page.structured_content["items"])
                offset = page.structured_content["next_offset"]
            schema = await session.call_tool("get_operation_schema", {"operation": "get_model_status"})
            rejected = await session.call_tool("execute_operation", {
                "operation": "create_nodes", "arguments": {"unexpected": True},
            })
            model_status, final_connection = None, None
            if bridge_url is not None:
                observed = await session.call_tool("execute_operation", {
                    "operation": "get_model_status", "arguments": {},
                })
                require(not observed.is_error and bool(observed.structured_content), observed)
                model_status = observed.structured_content
                require(model_status.get("connected") is True and model_status.get("model_state") == initial_state,
                        "Model state changed or is unavailable during the read-only smoke check")
                final = await session.call_tool("execute_operation", {
                    "operation": "check_qiaotong_connection", "arguments": {},
                })
                require(not final.is_error and bool(final.structured_content), final)
                final_connection = final.structured_content
                require(verify_connection(final_connection, bridge_url, bridge_pid) == initial_state,
                        "Bridge model state changed during the read-only smoke check")
    require(initialized.server_info.version == manifest["version"], initialized.server_info)
    require(tools == {tool["name"] for tool in manifest["tools"]}, tools)
    require(len(operations) == len(set(operations)) == 156, "Expected 156 unique operations")
    require(not schema.is_error and bool(schema.structured_content) and "inputSchema" in schema.structured_content, schema)
    require(rejected.is_error, "Invalid arguments must not reach model writes")
    python = workdir / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    runtime = subprocess.run([str(python), "-c", "import sys, qtmodel, qiao_mcp, importlib.metadata, json; "
        "print(json.dumps({'python': sys.version.split()[0], 'executable': sys.executable, "
        "'qtmodel': importlib.metadata.version('qtmodel'), 'qtmodel_path': qtmodel.__file__, "
        "'qiao_mcp_path': qiao_mcp.__file__}))"],
        cwd=workdir, env=get_default_environment() | env,
        check=True, capture_output=True, text=True, encoding="utf-8", timeout=30)
    installed = json.loads(runtime.stdout)
    require(installed["python"].startswith(checked["python"] + "."), installed)
    require(installed["qtmodel"] == checked["locked_qtmodel"], installed)
    require(Path(installed["qtmodel_path"]).resolve().is_relative_to((workdir / ".venv").resolve()), installed)
    require(Path(installed["qiao_mcp_path"]).resolve().is_relative_to((workdir / ".venv").resolve()),
            "MCPB must install qiao-mcp as a non-editable package inside its own environment")
    print(f"Smoke test passed: {sorted(tools)}")
    return {"runtime": installed, "tools": sorted(tools), "operations": len(operations),
            "launch": {"command": command, "args": args, "env": env},
            "connection": connection.structured_content if connection is not None else None,
            "invalid_arguments_rejected": True,
            "mode": "catalog-only" if catalog_only else "connected" if bridge_url is not None else "disconnected",
            "model_status": model_status, "final_connection": final_connection,
            "host_installation_verified": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-smoke", action="store_true", help="skip starting the packed server over stdio")
    parser.add_argument("--catalog-only", action="store_true",
                        help="verify exact bundle startup and catalog without probing a desktop")
    parser.add_argument("--tag", help="require this release tag to match the project version")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist/mcpb")
    parser.add_argument("--smoke-timeout", type=float, default=300, help="bound dependency installation and protocol check")
    parser.add_argument("--bridge-url", help="verify a running bridge at this exact URL using read-only operations")
    parser.add_argument("--bridge-pid", type=int, help="require this desktop process ID together with --bridge-url")
    options = parser.parse_args()
    try:
        validate_bridge_target(options.bridge_url, options.bridge_pid)
    except ValueError as error:
        parser.error(str(error))
    if options.no_smoke and options.bridge_url is not None:
        parser.error("--no-smoke cannot be combined with a bridge target")
    if options.catalog_only and (options.no_smoke or options.bridge_url is not None):
        parser.error("--catalog-only cannot be combined with --no-smoke or a bridge target")

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if manifest["version"] != version:
        sys.exit(f"{MANIFEST.relative_to(ROOT)} version {manifest['version']} != pyproject.toml {version}")
    if options.tag is not None and options.tag != f"v{version}":
        sys.exit(f"Tag {options.tag!r} does not match project version v{version}")
    if options.smoke_timeout <= 0:
        parser.error("--smoke-timeout must be positive")

    run("uv", "lock", "--check")
    output = options.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    # Invalidate an older success report if this rebuild fails partway through.
    (output / "verification.json").write_text('{"status": "building"}\n', encoding="utf-8")
    bundle = output / f"qiao-mcp-{version}.mcpb"
    # The only automatically removed directory is this invocation's owned stage.
    with tempfile.TemporaryDirectory(prefix="stage-", dir=output) as directory:
        stage = Path(directory).resolve()
        require(stage.parent == output, "Staging directory escaped the requested output")
        stage_bundle(stage)
        run(npx(), "-y", MCPB_CLI, "validate", str(stage / "manifest.json"))
        run(npx(), "-y", MCPB_CLI, "pack", str(stage), str(bundle))
    report = check_mcpb(bundle, tag=options.tag)
    report["platform"] = sys.platform
    if not options.no_smoke:
        report["smoke"] = asyncio.run(asyncio.wait_for(
            smoke_test(bundle, output / ("smoke-桥通 MCP-" + uuid4().hex), manifest,
                       options.bridge_url, options.bridge_pid, options.catalog_only), timeout=options.smoke_timeout))
    else:
        report["smoke"] = None
    (output / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / (bundle.name + ".sha256")).write_text(report["sha256"] + "  " + bundle.name + "\n", encoding="utf-8")
    print(f"Built {bundle}")


if __name__ == "__main__":
    main()
