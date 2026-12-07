"""Prepare release attachments only after all three MCPB reports are verified."""

import argparse
import json
import shutil
from pathlib import Path

from check_mcpb import ROOT, check_mcpb

PLATFORMS = {"linux": "linux", "windows": "win32", "macos": "darwin"}


def prepare_release(artifacts: Path, output: Path, tag: str, root: Path = ROOT) -> dict:
    manifest = json.loads((root / "packaging/mcpb/manifest.json").read_text(encoding="utf-8"))
    tools = sorted(tool["name"] for tool in manifest["tools"])
    reports = {}
    bundles = {}
    # Validate everything before copying a single release attachment.
    for label, platform in PLATFORMS.items():
        directory = artifacts / f"mcpb-{label}"
        candidates = list(directory.glob("*.mcpb"))
        if len(candidates) != 1:
            raise ValueError(f"{label}: expected exactly one MCPB")
        bundle = candidates[0]
        checked = check_mcpb(bundle, root, tag)
        report = json.loads((directory / "verification.json").read_text(encoding="utf-8"))
        if any(report.get(key) != value for key, value in checked.items()):
            raise ValueError(f"{label}: verification report differs from verified payload/tag")
        if report.get("platform") != platform:
            raise ValueError(f"{label}: report platform mismatch")
        checksum = (directory / (bundle.name + ".sha256")).read_text(encoding="utf-8")
        if checksum != checked["sha256"] + "  " + bundle.name + "\n":
            raise ValueError(f"{label}: checksum file mismatch")
        smoke = report.get("smoke") or {}
        connection = smoke.get("connection", {})
        runtime = smoke.get("runtime", {})
        if not (smoke.get("tools") == tools and smoke.get("operations") == 156
                and smoke.get("mode") == "disconnected"
                and smoke.get("invalid_arguments_rejected") is True
                and smoke.get("host_installation_verified") is False
                and connection.get("connection_status") == "software_not_running"
                and connection.get("connected") is False
                and runtime.get("qtmodel") == checked["locked_qtmodel"]
                and runtime.get("python", "").startswith(checked["python"] + ".")):
            raise ValueError(f"{label}: missing or incomplete successful MCP smoke report")
        reports[label] = report
        bundles[label] = bundle

    # All three archives contain the same checkout bytes. ZIP timestamps can
    # differ; publish the verified Linux archive without rebuilding it.
    selected = bundles["linux"]
    output.mkdir(parents=True, exist_ok=False)
    shutil.copy2(selected, output / selected.name)
    shutil.copy2(selected.with_suffix(".mcpb.sha256"), output / (selected.name + ".sha256"))
    summary = {"tag": tag, "selected_platform": "linux", "platforms": reports,
               "host_installation_verified": False}
    (output / "verification.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    prepare_release(args.artifacts, args.output_dir, args.tag)
    print(f"Verified all platforms; prepared attachments in {args.output_dir}")


if __name__ == "__main__":
    main()
