"""Trusted, project-owned verification profiles and their local runner."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any, Sequence

from .state import FeatureStore, StateError, read_json, utc_now, write_json_atomic

PROFILE_NAME = re.compile(r"^[a-z][a-z0-9-]{0,47}$")
PROFILE_ACTIONS = {"use", "create_or_update"}
RUNNABLE_STATUSES = {"implementing", "verifying"}
UNHASHED_CODE_FLAGS = {"-c", "--command", "-e", "--eval", "-m", "--module", "-r", "--require"}
SCRIPT_SUFFIXES = {".py", ".pyw", ".js", ".mjs", ".cjs", ".sh", ".bash", ".ps1"}
OUTPUT_LIMIT = 4000
OUTPUT_READ_SIZE = 4096
TERMINATION_GRACE_SECONDS = 0.5


class VerificationError(StateError):
    """A profile, trust-store, or execution request is invalid."""


def _integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_profile_name(value: Any) -> str:
    if not isinstance(value, str) or not PROFILE_NAME.fullmatch(value):
        raise VerificationError(
            "Verification profile names must be 1-48 lowercase characters, "
            "start with a letter, and contain only letters, digits, and hyphens."
        )
    return value


def _string_list(value: Any, field: str, *, allow_empty: bool = False) -> list[str]:
    if not isinstance(value, list) or (not value and not allow_empty):
        raise VerificationError(f"{field} must be a non-empty array of strings.")
    if any(not isinstance(item, str) or not item or "\x00" in item for item in value):
        raise VerificationError(f"{field} must contain only non-empty strings without NUL bytes.")
    return list(value)


def _safe_project_file(root: Path, value: str) -> Path:
    if "\\" in value:
        raise VerificationError(f"Verification file paths must use forward slashes: {value}")
    relative = PurePosixPath(value)
    if (
        relative.is_absolute()
        or relative.as_posix() != value
        or any(part in {"", ".", ".."} for part in relative.parts)
    ):
        raise VerificationError(f"Verification file path must be canonical and project-relative: {value}")
    candidate = root.joinpath(*relative.parts)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise VerificationError(f"Verification files and their parent directories cannot be symlinks: {value}")
    if not candidate.is_file():
        raise VerificationError(f"Verification file is missing or is not a regular file: {value}")
    return candidate


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_command_files(root: Path, command: list[str], files: list[str], name: str) -> None:
    """Require an actual hashed script entrypoint and reject path-based bypasses."""

    options_terminated = False
    for argument in command[1:]:
        if argument == "--" and not options_terminated:
            options_terminated = True
            continue
        flag = argument.split("=", 1)[0]
        if not options_terminated and flag in UNHASHED_CODE_FLAGS:
            raise VerificationError(
                f"Verification profile {name} must execute a hashed script file, not inline code or a module loader."
            )
    entrypoints: list[str] = []
    options_terminated = False
    for index, argument in enumerate(command):
        if index > 0 and argument == "--" and not options_terminated:
            options_terminated = True
            continue
        if "://" in argument or (index > 0 and not options_terminated and argument.startswith("-")):
            continue
        candidate = Path(argument)
        if candidate.is_absolute():
            if index == 0:
                try:
                    candidate.relative_to(root)
                except ValueError:
                    continue
                raise VerificationError(
                    f"Verification profile {name} must use a project-relative executable listed in files."
                )
            raise VerificationError(
                f"Verification profile {name} cannot use absolute file operand: {argument}"
            )
        looks_like_file = (
            "/" in argument
            or (root / argument).exists()
            or PurePosixPath(argument).suffix.lower() in SCRIPT_SUFFIXES
        )
        if not looks_like_file:
            continue
        if argument not in files:
            raise VerificationError(
                f"Project file {argument} used by verification profile {name} command must be listed in files."
            )
        entrypoints.append(argument)
    if not entrypoints:
        raise VerificationError(
            f"Verification profile {name} command must reference at least one hashed script file."
        )


def describe_profile(project_root: Path | str, profile_name: str) -> dict[str, Any]:
    """Load, validate, and fingerprint one project-owned verification profile."""

    root = Path(project_root).resolve()
    name = validate_profile_name(profile_name)
    profiles_path = _safe_project_file(root, "verification/profiles.json")
    document = read_json(profiles_path)
    if set(document) != {"schema_version", "profiles"}:
        raise VerificationError("verification/profiles.json must contain only schema_version and profiles.")
    if document.get("schema_version") != 1 or not _integer(document.get("schema_version")):
        raise VerificationError("Unsupported verification profile schema_version; expected 1.")
    profiles = document.get("profiles")
    if not isinstance(profiles, dict):
        raise VerificationError("verification/profiles.json profiles must be an object.")
    if name not in profiles:
        raise VerificationError(f"Unknown verification profile: {name}")
    profile = profiles[name]
    if not isinstance(profile, dict):
        raise VerificationError(f"Verification profile {name} must be an object.")
    if set(profile) - {"description", "command", "files", "timeout_seconds"}:
        raise VerificationError(f"Verification profile {name} contains unknown fields.")
    if not {"command", "files"} <= set(profile):
        raise VerificationError(f"Verification profile {name} requires command and files.")
    description = profile.get("description", "")
    if not isinstance(description, str):
        raise VerificationError(f"Verification profile {name} description must be a string.")
    command = _string_list(profile.get("command"), f"Verification profile {name} command")
    files = _string_list(profile.get("files"), f"Verification profile {name} files")
    if len(set(files)) != len(files):
        raise VerificationError(f"Verification profile {name} files cannot contain duplicates.")
    timeout = profile.get("timeout_seconds", 120)
    if not _integer(timeout) or not 1 <= timeout <= 3600:
        raise VerificationError(f"Verification profile {name} timeout_seconds must be between 1 and 3600.")

    file_hashes: list[dict[str, str]] = []
    for value in sorted(files):
        path = _safe_project_file(root, value)
        file_hashes.append({"path": value, "sha256": _file_sha256(path)})
    _validate_command_files(root, command, files, name)
    normalized = {
        "description": description,
        "command": command,
        "files": sorted(files),
        "timeout_seconds": timeout,
    }
    fingerprint = hashlib.sha256()
    canonical = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    fingerprint.update(canonical.encode("utf-8"))
    fingerprint.update(b"\x00")
    for entry in file_hashes:
        fingerprint.update(entry["path"].encode("utf-8"))
        fingerprint.update(b"\x00")
        fingerprint.update(entry["sha256"].encode("ascii"))
        fingerprint.update(b"\x00")
    return {
        "profile": name,
        "profile_path": "verification/profiles.json",
        **normalized,
        "file_hashes": file_hashes,
        "sha256": fingerprint.hexdigest(),
    }


def validate_verification_scope(value: Any) -> dict[str, Any]:
    """Validate the planner-owned machine-readable verification scope."""

    if not isinstance(value, dict) or set(value) != {"schema_version", "profiles"}:
        raise VerificationError("verification.json must contain only schema_version and profiles.")
    if value.get("schema_version") != 1 or not _integer(value.get("schema_version")):
        raise VerificationError("Unsupported verification scope schema_version; expected 1.")
    profiles = value.get("profiles")
    if not isinstance(profiles, list):
        raise VerificationError("verification.json profiles must be an array.")
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in profiles:
        if not isinstance(entry, dict) or set(entry) != {"name", "action"}:
            raise VerificationError("Each verification scope entry must contain only name and action.")
        name = validate_profile_name(entry.get("name"))
        action = entry.get("action")
        if not isinstance(action, str) or action not in PROFILE_ACTIONS:
            raise VerificationError("Verification profile action must be use or create_or_update.")
        if name in seen:
            raise VerificationError(f"Verification scope contains duplicate profile: {name}")
        seen.add(name)
        normalized.append({"name": name, "action": action})
    return {"schema_version": 1, "profiles": normalized}


def load_verification_scope(path: Path) -> dict[str, Any]:
    return validate_verification_scope(read_json(path))


def profile_action(state: dict[str, Any], profile_name: str) -> str | None:
    scope = state.get("verification_scope")
    if scope is None:
        return None
    normalized = validate_verification_scope(scope)
    for entry in normalized["profiles"]:
        if entry["name"] == profile_name:
            return entry["action"]
    return None


class VerificationTrust:
    """Local, agent-protected trust decisions for exact profile versions."""

    def __init__(self, project_root: Path | str):
        self.root = Path(project_root).resolve()
        self.path = self.root / ".factory" / "local" / "verification-approvals.json"

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": 1, "profiles": {}, "rejections": []}
        value = read_json(self.path)
        if value.get("schema_version") != 1 or not _integer(value.get("schema_version")):
            raise VerificationError("Unsupported verification trust-store schema_version; expected 1.")
        if not isinstance(value.get("profiles"), dict) or not isinstance(value.get("rejections"), list):
            raise VerificationError("Verification trust store requires profiles and rejections.")
        return value

    def decision(self, feature_id: str, descriptor: dict[str, Any]) -> dict[str, str]:
        value = self._load()
        name = descriptor["profile"]
        fingerprint = descriptor["sha256"]
        for rejection in reversed(value["rejections"]):
            if not isinstance(rejection, dict):
                raise VerificationError("Verification trust-store rejections must be objects.")
            if (
                rejection.get("feature_id") == feature_id
                and rejection.get("profile") == name
                and rejection.get("sha256") == fingerprint
            ):
                return {
                    "status": "rejected",
                    "reason": str(rejection.get("decision", "rejected")),
                }
        trusted = value["profiles"].get(name)
        if isinstance(trusted, dict) and trusted.get("sha256") == fingerprint:
            if trusted.get("decision") != "trusted":
                raise VerificationError(f"Invalid trusted decision for verification profile {name}.")
            return {"status": "trusted", "reason": "trusted"}
        reason = "content_changed" if name in value["profiles"] else "new_profile"
        return {"status": "required", "reason": reason}

    def trust(self, descriptor: dict[str, Any], feature_id: str | None = None) -> None:
        value = self._load()
        value["profiles"][descriptor["profile"]] = {
            "sha256": descriptor["sha256"],
            "decision": "trusted",
            "decided_at": utc_now(),
        }
        if feature_id is not None:
            value["rejections"] = [
                rejection
                for rejection in value["rejections"]
                if not isinstance(rejection, dict)
                or not (
                    rejection.get("feature_id") == feature_id
                    and rejection.get("profile") == descriptor["profile"]
                    and rejection.get("sha256") == descriptor["sha256"]
                )
            ]
        write_json_atomic(self.path, value)

    def reject(self, feature_id: str, descriptor: dict[str, Any], decision: str) -> None:
        if decision not in {"guarded", "block"}:
            raise VerificationError("Verification rejection must be guarded or block.")
        value = self._load()
        value["rejections"].append(
            {
                "feature_id": feature_id,
                "profile": descriptor["profile"],
                "sha256": descriptor["sha256"],
                "decision": decision,
                "decided_at": utc_now(),
            }
        )
        write_json_atomic(self.path, value)


def _drain_output(stream: Any, captured: dict[str, Any]) -> None:
    """Drain one pipe continuously while retaining at most OUTPUT_LIMIT bytes."""

    try:
        while True:
            chunk = stream.read(OUTPUT_READ_SIZE)
            if not chunk:
                break
            remaining = OUTPUT_LIMIT - len(captured["data"])
            if remaining > 0:
                captured["data"].extend(chunk[:remaining])
            if len(chunk) > remaining:
                captured["truncated"] = True
    except (OSError, ValueError):
        pass
    finally:
        stream.close()


def _decode_output(captured: dict[str, Any]) -> tuple[str, bool]:
    return bytes(captured["data"]).decode("utf-8", errors="replace"), bool(captured["truncated"])


def _signal_process_group(process: subprocess.Popen[Any], *, force: bool) -> None:
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
        elif force:
            process.kill()
        else:
            process.terminate()
    except ProcessLookupError:
        pass


def _execute_profile(root: Path, descriptor: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    popen_options: dict[str, Any] = {}
    if os.name == "posix":
        popen_options["start_new_session"] = True
    elif os.name == "nt":  # pragma: no cover - POSIX process groups are tested.
        popen_options["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        process = subprocess.Popen(
            descriptor["command"],
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            **popen_options,
        )
    except FileNotFoundError:
        return {
            "status": "error",
            "reason": "executable_not_found",
            "error": f"Executable not found: {descriptor['command'][0]}",
        }
    except OSError as exc:
        return {"status": "error", "reason": "process_start_failed", "error": str(exc)}

    captured = [
        {"data": bytearray(), "truncated": False},
        {"data": bytearray(), "truncated": False},
    ]
    readers = [
        threading.Thread(target=_drain_output, args=(process.stdout, captured[0]), daemon=True),
        threading.Thread(target=_drain_output, args=(process.stderr, captured[1]), daemon=True),
    ]
    timed_out = False
    try:
        for reader in readers:
            reader.start()
        try:
            return_code = process.wait(timeout=descriptor["timeout_seconds"])
        except subprocess.TimeoutExpired:
            timed_out = True
            _signal_process_group(process, force=False)
            deadline = time.monotonic() + TERMINATION_GRACE_SECONDS
            try:
                return_code = process.wait(timeout=TERMINATION_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                return_code = None
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            _signal_process_group(process, force=True)
            if return_code is None:
                return_code = process.wait()
        else:
            # Verification commands must not leave background servers or browsers behind.
            _signal_process_group(process, force=True)
        for reader in readers:
            reader.join(timeout=TERMINATION_GRACE_SECONDS)
        for index, (reader, stream) in enumerate(zip(readers, (process.stdout, process.stderr))):
            if reader.is_alive():  # A descendant kept a pipe open after the direct process exited.
                captured[index]["truncated"] = True
                stream.close()
                reader.join(timeout=TERMINATION_GRACE_SECONDS)
    except BaseException:
        # Ctrl-C and unexpected runner errors must not detach a live profile.
        _signal_process_group(process, force=True)
        process.wait()
        for reader in readers:
            if reader.ident is not None:
                reader.join(timeout=TERMINATION_GRACE_SECONDS)
        raise

    stdout, stdout_truncated = _decode_output(captured[0])
    stderr, stderr_truncated = _decode_output(captured[1])
    result = {
        "status": "timeout" if timed_out else ("passed" if return_code == 0 else "failed"),
        "reason": "timeout" if timed_out else "command_completed",
        "exit_code": None if timed_out else return_code,
        "duration_ms": round((time.monotonic() - started) * 1000),
        "stdout": stdout,
        "stderr": stderr,
        "output_truncated": stdout_truncated or stderr_truncated,
    }
    return result


class VerificationRunner:
    def __init__(self, project_root: Path | str):
        self.root = Path(project_root).resolve()
        self.store = FeatureStore(self.root)
        self.trust = VerificationTrust(self.root)

    def run(self, feature_id: str, profile_name: str) -> dict[str, Any]:
        state = self.store.get(feature_id)
        name = validate_profile_name(profile_name)
        descriptor = describe_profile(self.root, name)
        result: dict[str, Any] = {"feature_id": state["id"], **descriptor}
        if state["status"] not in RUNNABLE_STATUSES:
            raise VerificationError(
                f"Verification profiles can only run while implementing or verifying; current status: {state['status']}."
            )
        action = profile_action(state, name)
        if action is None:
            return {**result, "status": "not_in_plan", "reason": "profile_not_approved"}
        decision = self.trust.decision(state["id"], descriptor)
        if decision["status"] == "required":
            return {**result, "status": "trust_required", "reason": decision["reason"]}
        if decision["status"] == "rejected":
            return {**result, "status": "trust_rejected", "reason": decision["reason"]}

        return {**result, **_execute_profile(self.root, descriptor)}


def emit(value: Any, *, error: bool = False) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True), file=sys.stderr if error else sys.stdout)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="verify.py", description="Run a trusted project verification profile.")
    parser.add_argument("feature_id")
    parser.add_argument("profile")
    return parser


def main(argv: Sequence[str] | None = None, project_root: Path | None = None) -> int:
    default_root = (project_root or Path.cwd()).resolve()
    arguments = build_parser().parse_args(argv)
    try:
        result = VerificationRunner(default_root).run(arguments.feature_id, arguments.profile)
    except StateError as exc:
        emit({"status": "error", "error": str(exc)}, error=True)
        return 2
    emit(result)
    return {
        "passed": 0,
        "failed": 1,
        "error": 2,
        "timeout": 2,
        "trust_required": 3,
        "trust_rejected": 4,
        "not_in_plan": 5,
    }[result["status"]]


if __name__ == "__main__":  # pragma: no cover - installed projects use verify.py.
    raise SystemExit(main())
