"""Verify an MCPB payload against the checkout before installing or publishing it."""

import argparse
import hashlib
import json
import stat
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_FILES = ["pyproject.toml", "uv.lock", ".python-version", "README.md", "LICENSE", "NOTICE"]


def bundle_sources(root: Path) -> dict[str, Path]:
    files = {name: root / name for name in BUNDLE_FILES}
    files["manifest.json"] = root / "packaging/mcpb/manifest.json"
    files.update({path.relative_to(root).as_posix(): path for path in (root / "src").rglob("*")
                  if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"})
    return files


def check_mcpb(bundle: Path, root: Path = ROOT, tag: str | None = None) -> dict:
    """Reject stale source, omitted lock/pin, unexpected files and unsafe ZIP entries."""
    manifest = json.loads((root / "packaging/mcpb/manifest.json").read_text(encoding="utf-8"))
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    if manifest["name"] != project["name"] or manifest["version"] != version:
        raise ValueError("Manifest name/version differs from pyproject.toml")
    if tag is not None and tag != f"v{version}":
        raise ValueError(f"Tag {tag!r} does not match project version v{version}")
    if bundle.name != f"qiao-mcp-{version}.mcpb":
        raise ValueError("Bundle filename does not match project version")
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    local = [package for package in lock["package"] if package["name"] == project["name"]]
    if len(local) != 1 or local[0]["version"] != version:
        raise ValueError("uv.lock project version differs from pyproject.toml")
    sources = bundle_sources(root)
    expected = {name: path.read_bytes() for name, path in sources.items()}
    with zipfile.ZipFile(bundle) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate ZIP entry")
        for entry in entries:
            path = Path(entry.filename)
            if (path.is_absolute() or ".." in path.parts or "\\" in entry.filename
                    or ":" in entry.filename or stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError(f"Unsafe ZIP entry: {entry.filename}")
        payload = {entry.filename: archive.read(entry) for entry in entries if not entry.is_dir()}
    if payload.keys() != expected.keys():
        raise ValueError(f"Bundle file list differs: missing={sorted(expected.keys() - payload.keys())}; "
                         f"unexpected={sorted(payload.keys() - expected.keys())}")
    changed = [name for name in expected if payload[name] != expected[name]]
    if changed:
        raise ValueError(f"Bundle files differ from checkout: {sorted(changed)}")
    return {
        "name": project["name"], "version": version, "tag": tag, "filename": bundle.name,
        "sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(), "files": len(payload),
        "python": (root / ".python-version").read_text(encoding="utf-8").strip(),
        "locked_qtmodel": next(package["version"] for package in lock["package"] if package["name"] == "qtmodel"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--project-dir", type=Path, default=ROOT)
    parser.add_argument("--tag")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = check_mcpb(args.bundle, args.project_dir, args.tag)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
