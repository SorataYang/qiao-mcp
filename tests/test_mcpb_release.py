"""Synthetic CI artifacts test the release gate, not real platform execution."""

import copy
import json
import runpy
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def release_artifacts(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    checker = runpy.run_path(str(ROOT / "scripts/check_mcpb.py"))
    release = runpy.run_path(str(ROOT / "scripts/check_mcpb_release.py"))
    manifest = json.loads((ROOT / "packaging/mcpb/manifest.json").read_text(encoding="utf-8"))
    artifacts, output = tmp_path / "artifacts", tmp_path / "release"
    tag = "v" + manifest["version"]
    for label, platform in release["PLATFORMS"].items():
        directory = artifacts / f"mcpb-{label}"
        directory.mkdir(parents=True)
        bundle = directory / f"qiao-mcp-{manifest['version']}.mcpb"
        with zipfile.ZipFile(bundle, "w") as archive:
            for name, source in checker["bundle_sources"](ROOT).items():
                archive.writestr(name, source.read_bytes())
        report = checker["check_mcpb"](bundle, ROOT, tag)
        report.update(platform=platform, smoke={
            "mode": "disconnected",
            "tools": sorted(t["name"] for t in manifest["tools"]), "operations": 156,
            "invalid_arguments_rejected": True, "host_installation_verified": False,
            "connection": {"connection_status": "software_not_running", "connected": False},
            "runtime": {"python": report["python"] + ".0", "qtmodel": report["locked_qtmodel"]},
        })
        (directory / "verification.json").write_text(json.dumps(report), encoding="utf-8")
        (directory / (bundle.name + ".sha256")).write_text(report["sha256"] + "  " + bundle.name + "\n", encoding="utf-8")
    return artifacts, output, tag, release["prepare_release"]


def test_publish_exact_verified_archive_without_rebuilding(release_artifacts):
    artifacts, output, tag, prepare = release_artifacts
    report = prepare(artifacts, output, tag)
    source = next((artifacts / "mcpb-linux").glob("*.mcpb"))
    assert (output / source.name).read_bytes() == source.read_bytes()
    assert sorted(report["platforms"]) == ["linux", "macos", "windows"]
    assert report["host_installation_verified"] is False
    assert len(list(output.iterdir())) == 3


@pytest.mark.parametrize("field,value", [
    ("tag", "v0.0.0-invalid"), ("sha256", "0" * 64), ("platform", "darwin"),
    ("smoke", None), ("smoke.operations", 155), ("smoke.tools", []),
    ("smoke.mode", "connected"), ("smoke.mode", None),
    ("smoke.invalid_arguments_rejected", False), ("smoke.host_installation_verified", True),
    ("smoke.connection.connected", True), ("smoke.connection.connection_status", "connected"),
    ("smoke.runtime.python", "3.13.0"), ("smoke.runtime.qtmodel", "0.0.0"),
])
def test_incomplete_or_mismatched_report_cannot_publish(release_artifacts, field, value):
    artifacts, output, tag, prepare = release_artifacts
    path = artifacts / "mcpb-windows/verification.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    target = report
    *parents, key = field.split(".")
    for parent in parents:
        target = target[parent]
    target[key] = copy.deepcopy(value)
    path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError):
        prepare(artifacts, output, tag)
    assert not output.exists()


@pytest.mark.parametrize("problem", ["missing-platform", "missing-report", "checksum", "stale-source"])
def test_missing_or_modified_artifact_cannot_publish(release_artifacts, problem):
    artifacts, output, tag, prepare = release_artifacts
    directory = artifacts / "mcpb-macos"
    bundle = next(directory.glob("*.mcpb"))
    if problem == "missing-platform":
        directory.rename(directory.with_name("not-a-platform"))
    elif problem == "missing-report":
        (directory / "verification.json").unlink()
    elif problem == "checksum":
        bundle.with_suffix(".mcpb.sha256").write_text("stale checksum", encoding="utf-8")
    else:
        with zipfile.ZipFile(bundle) as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
        files["src/qiao_mcp/server.py"] += b"\n# stale source\n"
        with zipfile.ZipFile(bundle, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
    with pytest.raises((ValueError, FileNotFoundError)):
        prepare(artifacts, output, tag)
    assert not output.exists()
