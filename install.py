#!/usr/bin/env python3
"""Install the software factory into a new or existing project."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from sw_factory import __version__

PRESERVED_ON_UPGRADE = {".factory/config.json"}
MANIFEST = ".factory/install.json"


class InstallError(Exception):
    pass


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def source_files(source_root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    template = source_root / "template"
    package = source_root / "sw_factory"
    for source in sorted(template.rglob("*")):
        if source.is_file():
            files[source.relative_to(template).as_posix()] = source
    for source in sorted(package.rglob("*")):
        if not source.is_file() or "__pycache__" in source.parts or source.suffix in {".pyc", ".pyo"}:
            continue
        relative = source.relative_to(package).as_posix()
        files[f".factory/tools/sw_factory/{relative}"] = source
    return files


def load_manifest(target: Path) -> dict:
    path = target / MANIFEST
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InstallError("No factory installation was found; run without --upgrade first.") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise InstallError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        raise InstallError(f"Invalid installation manifest: {path}")
    return manifest


def install(target: Path, source_root: Path, upgrade: bool = False) -> dict[str, list[str]]:
    source_root = source_root.resolve()
    target = target.resolve()
    if target == source_root:
        raise InstallError(
            "Refusing to install into the sw-factory source directory itself. "
            "Change to the intended project directory before running the installer."
        )
    if target.exists() and not target.is_dir():
        raise InstallError(f"Target is not a directory: {target}")
    if (target / MANIFEST).exists() and not upgrade:
        raise InstallError("The factory is already installed; use --upgrade to update managed files.")

    old_manifest = load_manifest(target) if upgrade else None
    previously_managed = set(old_manifest["files"]) if old_manifest else set()
    files = source_files(source_root)
    if not files:
        raise InstallError(f"No installation files found under {source_root}.")

    actions: dict[str, list[str]] = {"created": [], "updated": [], "unchanged": [], "preserved": []}
    pending: list[tuple[str, Path, Path, str]] = []
    conflicts: list[str] = []
    for relative, source in files.items():
        destination = target / relative
        if upgrade and relative in PRESERVED_ON_UPGRADE:
            actions["preserved"].append(relative)
            continue
        if destination.exists() and not destination.is_file():
            conflicts.append(f"{relative} (exists and is not a regular file)")
            continue
        content = source.read_bytes()
        if destination.exists():
            if destination.read_bytes() == content:
                actions["unchanged"].append(relative)
                continue
            if not upgrade or relative not in previously_managed:
                conflicts.append(f"{relative} (would overwrite an existing file)")
                continue
            action = "updated"
        else:
            action = "created"
        pending.append((relative, source, destination, action))

    if conflicts:
        details = "\n".join(f"  - {item}" for item in conflicts)
        raise InstallError(f"Installation stopped to avoid overwriting files:\n{details}")

    target.mkdir(parents=True, exist_ok=True)
    for relative, source, destination, action in pending:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        actions[action].append(relative)

    manifest_path = target / MANIFEST
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": 1,
        "factory_version": __version__,
        "updated_at": timestamp(),
        "files": sorted(files),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return actions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="Project directory to install into.")
    parser.add_argument(
        "--upgrade",
        action="store_true",
        help="Update managed files while preserving features and .factory/config.json.",
    )
    arguments = parser.parse_args(argv)
    source_root = Path(__file__).resolve().parent
    try:
        actions = install(arguments.target, source_root, upgrade=arguments.upgrade)
    except (InstallError, OSError) as exc:
        print(f"Installation failed: {exc}", file=sys.stderr)
        return 2

    summary = ", ".join(f"{name}: {len(paths)}" for name, paths in actions.items())
    print(f"Software Factory {__version__} installed in {arguments.target.resolve()} ({summary}).")
    print("Managed OpenCode files are replaced on upgrade; keep customizations in version control.")
    print("\nNext steps:")
    print(f"  cd {arguments.target.resolve()}")
    print("  opencode")
    print("  /factory new Describe the first feature")
    print("\nOptional live dashboard:")
    print("  python3 .factory/tools/factory.py dashboard")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
