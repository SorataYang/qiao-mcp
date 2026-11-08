"""Build the Claude Desktop MCP Bundle (.mcpb) from the working tree.

    uv run python scripts/build_mcpb.py             # validate, pack and smoke-test
    uv run python scripts/build_mcpb.py --no-smoke  # skip the stdio check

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
from uuid import uuid4

from check_mcpb import bundle_sources, check_mcpb
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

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


async def smoke_test(bundle: Path, workdir: Path, manifest: dict) -> dict:
    # Verify before extraction; each invocation uses a fresh retained directory.
    checked = check_mcpb(bundle)
    workdir.mkdir(parents=True)
    with zipfile.ZipFile(bundle) as archive:
        archive.extractall(workdir)
    config = manifest["server"]["mcp_config"]
    args = [arg.replace("${__dirname}", str(workdir)) for arg in config["args"]]
    params = StdioServerParameters(
        command=shutil.which(config["command"]) or config["command"],
        args=args,
        # The SDK still scans local fallback ports. This diagnostic only reads;
        # finding a real bridge fails the disconnected smoke assertion below.
        env={"QIAOTONG_HTTP_URL": "http://localhost:1/pythonForQt/",
             "QIAO_MCP_CATALOG_LAYOUT": "discovery", "BRIDGE_PROVIDER": "qtmodel",
             "PYTHONIOENCODING": "utf-8", "UV_PROJECT_ENVIRONMENT": str(workdir / ".venv")},
        cwd=workdir,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            initialized = await session.initialize()
            tools = {tool.name for tool in (await session.list_tools()).tools}
            connection = await session.call_tool("execute_operation", {
                "operation": "check_qiaotong_connection", "arguments": {},
            })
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
    require(initialized.server_info.version == manifest["version"], initialized.server_info)
    require(tools == {tool["name"] for tool in manifest["tools"]}, tools)
    require(not connection.is_error and bool(connection.structured_content), connection)
    require(connection.structured_content["connection_status"] == "software_not_running", connection)
    require(connection.structured_content["connected"] is False, connection)
    require(len(operations) == len(set(operations)) == 156, "Expected 156 unique operations")
    require(not schema.is_error and bool(schema.structured_content) and "inputSchema" in schema.structured_content, schema)
    require(rejected.is_error, "Invalid arguments must not reach model writes")
    python = workdir / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    runtime = subprocess.run([str(python), "-c", "import sys, qtmodel, importlib.metadata, json; "
        "print(json.dumps({'python': sys.version.split()[0], 'executable': sys.executable, "
        "'qtmodel': importlib.metadata.version('qtmodel'), 'qtmodel_path': qtmodel.__file__}))"],
        cwd=workdir, check=True, capture_output=True, text=True, encoding="utf-8", timeout=30)
    installed = json.loads(runtime.stdout)
    require(installed["python"].startswith(checked["python"] + "."), installed)
    require(installed["qtmodel"] == checked["locked_qtmodel"], installed)
    require(Path(installed["qtmodel_path"]).resolve().is_relative_to((workdir / ".venv").resolve()), installed)
    print(f"Smoke test passed: {sorted(tools)}")
    return {"runtime": installed, "tools": sorted(tools), "operations": len(operations),
            "connection": connection.structured_content, "invalid_arguments_rejected": True,
            "host_installation_verified": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-smoke", action="store_true", help="skip starting the packed server over stdio")
    parser.add_argument("--tag", help="require this release tag to match the project version")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist/mcpb")
    parser.add_argument("--smoke-timeout", type=float, default=300, help="bound dependency installation and protocol check")
    options = parser.parse_args()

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
            smoke_test(bundle, output / ("smoke-" + uuid4().hex), manifest), timeout=options.smoke_timeout))
    else:
        report["smoke"] = None
    (output / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / (bundle.name + ".sha256")).write_text(report["sha256"] + "  " + bundle.name + "\n", encoding="utf-8")
    print(f"Built {bundle}")


if __name__ == "__main__":
    main()
