#!/usr/bin/env python3
"""PreToolUse safety guardrail hook for the Antigravity software factory adapter.

This hook never returns auto_approve; allowed calls continue through normal
Antigravity permission checks.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path

SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")


def _emit(decision: str, reason: str | None = None) -> int:
    payload: dict[str, str] = {"decision": decision}
    if reason:
        payload["reason"] = reason
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return 0


def _is_env_secret(path_text: str) -> bool:
    name = Path(path_text).name
    if name == ".env.example":
        return False
    return name == ".env" or name.startswith(".env.")


def _relative_posix(raw_path: str, payload: dict) -> str | None:
    if not raw_path:
        return None
    candidate = Path(raw_path)
    roots: list[Path] = []
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd:
        roots.append(Path(cwd))
    for item in payload.get("workspacePaths") or []:
        if isinstance(item, str) and item:
            roots.append(Path(item))
    for root in roots:
        try:
            resolved_root = root.resolve()
            resolved_candidate = (candidate if candidate.is_absolute() else root / candidate).resolve()
            return resolved_candidate.relative_to(resolved_root).as_posix()
        except ValueError:
            continue
    return None


def _is_protected_write_path(rel_path: str) -> bool:
    if rel_path == ".factory/install.json":
        return True
    if rel_path.startswith(".factory/local/"):
        return True
    if rel_path.startswith(".factory/tools/"):
        return True
    if re.fullmatch(r"\.factory/features/[^/]+/(?:state\.json|events\.jsonl)", rel_path):
        return True
    return False


def _command_tokens(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def _check_command(command: str) -> tuple[str, str | None]:
    for segment in SEGMENT_SPLIT.split(command):
        tokens = _command_tokens(segment.strip())
        if not tokens:
            continue
        cmd = Path(tokens[0]).name
        rest = tokens[1:]
        if cmd == "sudo":
            return "deny", "Blocked by sw-factory policy: sudo is not permitted."
        if cmd == "git" and rest and rest[0] == "push":
            return "deny", "Blocked by sw-factory policy: git push is not permitted."
        if cmd == "rm":
            flags = "".join(tok[1:] for tok in rest if tok.startswith("-") and not tok.startswith("--"))
            has_recursive = "r" in flags or "R" in flags or "--recursive" in rest
            has_force = "f" in flags or "--force" in rest
            if has_recursive and has_force:
                return "deny", "Blocked by sw-factory policy: rm -rf is not permitted."
    return "allow", None


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return _emit("ask", "sw-factory hook could not parse tool payload.")

    tool_call = payload.get("toolCall") or {}
    name = tool_call.get("name", "")
    args = tool_call.get("args") or {}

    if name == "run_command":
        command = args.get("CommandLine")
        if isinstance(command, str):
            decision, reason = _check_command(command)
            return _emit(decision, reason)
        return _emit("allow")

    if name in {"read_file", "edit_file", "write_file"}:
        raw_path = args.get("Path")
        if not isinstance(raw_path, str):
            return _emit("allow")
        if _is_env_secret(raw_path):
            return _emit("deny", "Blocked by sw-factory policy: .env secret files are protected.")
        if name in {"edit_file", "write_file"}:
            rel_path = _relative_posix(raw_path, payload)
            if rel_path is not None and _is_protected_write_path(rel_path):
                return _emit(
                    "deny",
                    f"Blocked by sw-factory policy: direct edits to '{rel_path}' are not permitted. "
                    "Use python3 .factory/tools/factory.py for workflow state.",
                )
        return _emit("allow")

    return _emit("allow")


if __name__ == "__main__":
    raise SystemExit(main())
