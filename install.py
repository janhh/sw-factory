#!/usr/bin/env python3
"""Install or upgrade the software factory in a new or existing project."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from sw_factory import __version__

SUPPORTED_TARGETS = ("opencode", "antigravity")
LEGACY_DEFAULT_TARGET = "opencode"
PRESERVED_ON_UPGRADE = {".factory/config.json"}
MANIFEST = ".factory/install.json"
MANIFEST_SCHEMA_VERSION = 2


class InstallError(Exception):
    pass


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_target(target: str | None, *, required: bool = False) -> str | None:
    if target is None:
        if required:
            choices = ", ".join(SUPPORTED_TARGETS)
            raise InstallError(f"--target is required for a new installation ({choices}).")
        return None
    if target not in SUPPORTED_TARGETS:
        choices = ", ".join(SUPPORTED_TARGETS)
        raise InstallError(f"Unsupported target '{target}'. Choose one of: {choices}.")
    return target


def source_files(source_root: Path, target: str) -> dict[str, Path]:
    validate_target(target, required=True)
    files: dict[str, Path] = {}
    for template in (
        source_root / "template" / "common",
        source_root / "template" / target,
    ):
        if not template.is_dir():
            continue
        for source in sorted(template.rglob("*")):
            if not source.is_file() or "__pycache__" in source.parts or source.suffix in {".pyc", ".pyo"}:
                continue
            files[source.relative_to(template).as_posix()] = source
    package = source_root / "sw_factory"
    for source in sorted(package.rglob("*")):
        if not source.is_file() or "__pycache__" in source.parts or source.suffix in {".pyc", ".pyo"}:
            continue
        relative = source.relative_to(package).as_posix()
        files[f".factory/tools/sw_factory/{relative}"] = source
    return files


def load_manifest(target_dir: Path) -> dict:
    path = target_dir / MANIFEST
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InstallError("No factory installation was found; run without --upgrade first.") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise InstallError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        raise InstallError(f"Invalid installation manifest: {path}")
    if not all(isinstance(item, str) for item in manifest["files"]):
        raise InstallError(f"Invalid managed file list in manifest: {path}")

    raw_target = manifest.get("target")
    if raw_target is None:
        manifest_target = LEGACY_DEFAULT_TARGET
    else:
        if not isinstance(raw_target, str) or raw_target not in SUPPORTED_TARGETS:
            raise InstallError(f"Invalid target '{raw_target}' in manifest: {path}")
        manifest_target = raw_target

    raw_hashes = manifest.get("file_hashes")
    if raw_hashes is None:
        file_hashes: dict[str, str] | None = None
    elif isinstance(raw_hashes, dict) and all(
        isinstance(key, str) and isinstance(value, str) for key, value in raw_hashes.items()
    ):
        file_hashes = dict(raw_hashes)
    else:
        raise InstallError(f"Invalid file_hashes in manifest: {path}")

    return {
        "schema_version": manifest.get("schema_version", 1),
        "factory_version": manifest.get("factory_version"),
        "target": manifest_target,
        "files": list(manifest["files"]),
        "file_hashes": file_hashes,
    }


def _remove_empty_parents(path: Path, stop_at: Path) -> None:
    parent = path.parent
    while parent != stop_at and stop_at in parent.parents:
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def install(
    target_dir: Path,
    source_root: Path,
    *,
    target: str | None = None,
    upgrade: bool = False,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, list[str]]:
    source_root = source_root.resolve()
    target_dir = target_dir.resolve()
    if target_dir == source_root:
        raise InstallError(
            "Refusing to install into the sw-factory source directory itself. "
            "Change to the intended project directory before running the installer."
        )
    if target_dir.exists() and not target_dir.is_dir():
        raise InstallError(f"Target is not a directory: {target_dir}")
    if (target_dir / MANIFEST).exists() and not upgrade:
        raise InstallError("The factory is already installed; use --upgrade to update managed files.")

    if upgrade:
        old_manifest = load_manifest(target_dir)
        selected_target = validate_target(target) if target is not None else old_manifest["target"]
        previously_managed = set(old_manifest["files"])
        previous_hashes: dict[str, str] | None = old_manifest["file_hashes"]
    else:
        selected_target = validate_target(target, required=True)
        previously_managed = set()
        previous_hashes = None

    assert selected_target is not None
    files = source_files(source_root, selected_target)
    if not files:
        raise InstallError(f"No installation files found under {source_root} for target '{selected_target}'.")

    actions: dict[str, list[str]] = {
        "created": [],
        "updated": [],
        "removed": [],
        "unchanged": [],
        "preserved": [],
    }
    pending_writes: list[tuple[str, Path, Path, str, bytes]] = []
    pending_removals: list[tuple[str, Path]] = []
    new_hashes: dict[str, str] = {}
    conflicts: list[str] = []

    for relative, source in sorted(files.items()):
        destination = target_dir / relative
        if upgrade and relative in PRESERVED_ON_UPGRADE:
            actions["preserved"].append(relative)
            continue
        if destination.is_symlink() or (destination.exists() and not destination.is_file()):
            conflicts.append(f"{relative} (exists and is not a regular file)")
            continue
        content = source.read_bytes()
        source_hash = sha256_bytes(content)
        if relative not in PRESERVED_ON_UPGRADE:
            new_hashes[relative] = source_hash
        if destination.exists():
            disk_hash = sha256_bytes(destination.read_bytes())
            if disk_hash == source_hash:
                actions["unchanged"].append(relative)
                continue
            if not upgrade or relative not in previously_managed:
                if not force:
                    conflicts.append(f"{relative} (would overwrite an existing file)")
                    continue
            else:
                manifest_hash = previous_hashes.get(relative) if previous_hashes is not None else None
                if manifest_hash is not None and disk_hash != manifest_hash and not force:
                    conflicts.append(
                        f"{relative} (has local modifications; keep them or re-run with --force)"
                    )
                    continue
            action = "updated"
        else:
            action = "created"
        pending_writes.append((relative, source, destination, action, content))

    if upgrade:
        obsolete = sorted(previously_managed - set(files) - PRESERVED_ON_UPGRADE)
        for relative in obsolete:
            destination = target_dir / relative
            if destination.is_symlink():
                conflicts.append(f"{relative} (is a symlink; refusing to remove automatically)")
                continue
            if not destination.exists():
                continue
            if not destination.is_file():
                conflicts.append(f"{relative} (exists and is not a regular file; cannot remove)")
                continue
            if previous_hashes is not None:
                manifest_hash = previous_hashes.get(relative)
                disk_hash = sha256_bytes(destination.read_bytes())
                if manifest_hash is not None and disk_hash != manifest_hash and not force:
                    conflicts.append(
                        f"{relative} (has local modifications; cannot remove without --force)"
                    )
                    continue
            pending_removals.append((relative, destination))

    if conflicts:
        details = "\n".join(f"  - {item}" for item in conflicts)
        raise InstallError(f"Installation stopped to avoid overwriting or removing files:\n{details}")

    if dry_run:
        for relative, _source, _destination, action, _content in pending_writes:
            actions[action].append(relative)
        for relative, _destination in pending_removals:
            actions["removed"].append(relative)
        return actions

    target_dir.mkdir(parents=True, exist_ok=True)
    for relative, source, destination, action, content in pending_writes:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        shutil.copymode(source, destination)
        actions[action].append(relative)

    for relative, destination in pending_removals:
        destination.unlink()
        _remove_empty_parents(destination, target_dir)
        actions["removed"].append(relative)

    manifest_path = target_dir / MANIFEST
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "factory_version": __version__,
        "target": selected_target,
        "updated_at": timestamp(),
        "files": sorted(files),
        "file_hashes": dict(sorted(new_hashes.items())),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return actions


def _print_actions(actions: dict[str, list[str]], *, verbose: bool) -> None:
    if not verbose:
        return
    for name in ("created", "updated", "removed", "preserved"):
        paths = actions[name]
        if not paths:
            continue
        print(f"  {name}:")
        for path in paths:
            print(f"    - {path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target_dir", metavar="project_dir", type=Path, help="Project directory to install into.")
    parser.add_argument(
        "--target",
        choices=SUPPORTED_TARGETS,
        help="Agent runtime adapter to install (required for new installs; optional on --upgrade).",
    )
    parser.add_argument(
        "--upgrade",
        action="store_true",
        help="Update managed files while preserving features and .factory/config.json. Pass --target to switch adapters.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned changes without writing or removing any files.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite or remove conflicting or locally modified managed files.",
    )
    arguments = parser.parse_args(argv)
    source_root = Path(__file__).resolve().parent
    resolved_dir = arguments.target_dir.resolve()

    previous_target: str | None = None
    if arguments.upgrade:
        try:
            previous_target = load_manifest(resolved_dir)["target"]
        except (InstallError, OSError):
            previous_target = None

    try:
        actions = install(
            arguments.target_dir,
            source_root,
            target=arguments.target,
            upgrade=arguments.upgrade,
            dry_run=arguments.dry_run,
            force=arguments.force,
        )
    except (InstallError, OSError) as exc:
        print(f"Installation failed: {exc}", file=sys.stderr)
        return 2

    effective_target = arguments.target or previous_target or LEGACY_DEFAULT_TARGET
    summary = ", ".join(f"{name}: {len(paths)}" for name, paths in actions.items())
    prefix = "DRY RUN — " if arguments.dry_run else ""
    switch_note = ""
    if previous_target and previous_target != effective_target:
        switch_note = f" (switched {previous_target} -> {effective_target})"
    print(
        f"{prefix}Software Factory {__version__} [{effective_target}]{switch_note} "
        f"for {resolved_dir} ({summary})."
    )
    _print_actions(actions, verbose=arguments.dry_run or bool(switch_note))

    if arguments.dry_run:
        print("No files were written or removed.")
        return 0

    print("Managed adapter files are tracked with SHA-256 hashes; local edits block overwrite/removal unless --force is used.")
    print("\nNext steps:")
    print(f"  cd {resolved_dir}")
    if effective_target == "antigravity":
        print("  agy --agent factory")
        print("  /factory-new Describe the first feature")
    else:
        print("  opencode")
        print("  /factory new Describe the first feature")
    print("\nOptional live dashboard:")
    print("  python3 .factory/tools/factory.py dashboard")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
