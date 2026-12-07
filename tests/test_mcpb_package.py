"""MCPB release verification must reject stale or nonportable payloads."""

import runpy
import stat
import tomllib
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_mcpb.py"
CHECKER = runpy.run_path(str(SCRIPT))


@pytest.fixture
def bundle(tmp_path):
    root = SCRIPT.parents[1]
    files = {name: path.read_bytes() for name, path in CHECKER["bundle_sources"](root).items()}
    version = tomllib.loads(files["pyproject.toml"].decode())["project"]["version"]
    path = tmp_path / f"qiao-mcp-{version}.mcpb"

    def write(payload=None, extra=None):
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in (files if payload is None else payload).items():
                archive.writestr(name, data)
            if extra is not None:
                archive.writestr(*extra)
        return path

    return root, files, write


def test_source_lock_and_python_pin_match_exactly(bundle):
    root, files, write = bundle
    version = tomllib.loads(files["pyproject.toml"].decode())["project"]["version"]
    report = CHECKER["check_mcpb"](write(), root, f"v{version}")
    assert report["python"] == files[".python-version"].decode().strip()
    lock = tomllib.loads(files["uv.lock"].decode())
    assert report["locked_qtmodel"] == next(p["version"] for p in lock["package"] if p["name"] == "qtmodel")
    assert len(report["sha256"]) == 64


@pytest.mark.parametrize("name", ["uv.lock", ".python-version", "src/qiao_mcp/server.py", "manifest.json"])
@pytest.mark.parametrize("change", ["missing", "stale"])
def test_changed_or_missing_shipped_files_rejected(bundle, name, change):
    root, files, write = bundle
    if change == "missing":
        del files[name]
    else:
        files[name] += b"\n# stale artifact\n"
    with pytest.raises(ValueError, match="differs|differ"):
        CHECKER["check_mcpb"](write(), root)


@pytest.mark.parametrize("name", [".env", "src/qiao_mcp/__pycache__/server.pyc", "../escape", "C:/escape", "src\\escape"])
def test_unexpected_or_unsafe_files_rejected(bundle, name):
    root, _, write = bundle
    with pytest.raises(ValueError, match="file list differs|Unsafe ZIP"):
        CHECKER["check_mcpb"](write(extra=(name, b"unexpected")), root)


def test_duplicate_and_link_entries_rejected(bundle):
    root, _, write = bundle
    with pytest.warns(UserWarning, match="Duplicate"):
        path = write(extra=("manifest.json", b"{}"))
    with pytest.raises(ValueError, match="Duplicate ZIP"):
        CHECKER["check_mcpb"](path, root)
    link = zipfile.ZipInfo("source-link")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError, match="Unsafe ZIP"):
        CHECKER["check_mcpb"](write(extra=(link, b"../outside")), root)


def test_tag_and_filename_mismatch_rejected(bundle):
    root, _, write = bundle
    path = write()
    with pytest.raises(ValueError, match="Tag"):
        CHECKER["check_mcpb"](path, root, "v0.0.0-invalid")
    renamed = path.with_name("qiao-mcp-wrong-version.mcpb")
    path.rename(renamed)
    with pytest.raises(ValueError, match="filename"):
        CHECKER["check_mcpb"](renamed, root)
