"""Persistent feature state and guarded workflow transitions."""

from __future__ import annotations

import json
import os
import re
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
FEATURE_ID = re.compile(r"^F\d{3,}$")
FEATURE_DIRECTORY = re.compile(r"^F(\d{3,})-")
ROLES = {"factory", "planner", "builder", "reviewer", "none"}
DEFAULT_ROLES = {
    "planning": "planner",
    "awaiting_plan_approval": "none",
    "implementing": "builder",
    "verifying": "builder",
    "awaiting_verification_trust": "none",
    "reviewing": "reviewer",
    "awaiting_final_approval": "none",
    "done": "none",
    "blocked": "none",
}
TRANSITIONS = {
    "planning": {"awaiting_plan_approval"},
    "implementing": {"verifying"},
    "verifying": {"reviewing"},
    "reviewing": {"awaiting_final_approval"},
}


class StateError(Exception):
    """A user-correctable feature or workflow error."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalize_id(value: str) -> str:
    feature_id = value.strip().upper()
    if not FEATURE_ID.fullmatch(feature_id):
        raise StateError("Feature ID must look like F001.")
    return feature_id


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")[:48].strip("-")
    return slug or "feature"


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise StateError(f"Missing file: {path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise StateError(f"Cannot read JSON from {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise StateError(f"Expected a JSON object in {path}.")
    return value


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
        ) as temporary:
            temporary_name = temporary.name
            json.dump(value, temporary, ensure_ascii=False, indent=2, sort_keys=True)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name and os.path.exists(temporary_name):
            os.unlink(temporary_name)


FEATURE_TEMPLATE = """# {id}: {title}

## Original request

{request}

## Scope

_To be completed by the planner._

## Out of scope

_To be completed by the planner._

## Acceptance criteria

- [ ] _To be completed by the planner._

## Implementation plan

_To be completed by the planner._

## Risks and open questions

_None recorded yet._

## Validation approach

_To be completed by the planner; reusable runner profiles are also listed in sibling verification.json._
"""

REPORT_TEMPLATE = """# Delivery report: {id}

## Implementation

_No implementation report yet._

## Verification

_No verification report yet._

## Review

_No review report yet._

## Human decisions

_No decisions yet._
"""


class FeatureStore:
    def __init__(self, project_root: Path | str):
        self.root = Path(project_root).resolve()
        self.factory_dir = self.root / ".factory"
        self.features_dir = self.factory_dir / "features"

    @property
    def config_path(self) -> Path:
        return self.factory_dir / "config.json"

    def config(self) -> dict[str, Any]:
        defaults: dict[str, Any] = {
            "dashboard": {"port": 8765},
            "workflow": {"max_repair_rounds": 2},
        }
        if not self.config_path.exists():
            return defaults
        config = read_json(self.config_path)
        dashboard = config.get("dashboard", {})
        workflow = config.get("workflow", {})
        if isinstance(dashboard, dict):
            port = dashboard.get("port", 8765)
            if isinstance(port, int) and not isinstance(port, bool) and 0 <= port <= 65535:
                defaults["dashboard"]["port"] = port
        if isinstance(workflow, dict):
            maximum = workflow.get("max_repair_rounds", 2)
            if isinstance(maximum, int) and not isinstance(maximum, bool) and 0 <= maximum <= 20:
                defaults["workflow"]["max_repair_rounds"] = maximum
        return defaults

    def _next_id(self) -> str:
        highest = 0
        if self.features_dir.exists():
            for directory in self.features_dir.iterdir():
                match = FEATURE_DIRECTORY.match(directory.name)
                if directory.is_dir() and match:
                    highest = max(highest, int(match.group(1)))
        return f"F{highest + 1:03d}"

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def _append_event(
        self,
        directory: Path,
        feature_id: str,
        event: str,
        from_status: str | None,
        to_status: str,
        summary: str,
    ) -> None:
        entry = {
            "timestamp": utc_now(),
            "feature_id": feature_id,
            "event": event,
            "from": from_status,
            "to": to_status,
            "summary": summary,
        }
        with (directory / "events.jsonl").open("a", encoding="utf-8") as events:
            events.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")

    def _save(
        self,
        directory: Path,
        state: dict[str, Any],
        event: str,
        from_status: str | None,
        summary: str,
    ) -> dict[str, Any]:
        state["updated_at"] = utc_now()
        write_json_atomic(directory / "state.json", state)
        self._append_event(directory, state["id"], event, from_status, state["status"], summary)
        return state

    def create(self, title: str, request: str) -> dict[str, Any]:
        title = " ".join(title.split())
        request = request.strip()
        if not title:
            raise StateError("A feature title is required.")
        if not request:
            raise StateError("A feature request is required.")
        self.features_dir.mkdir(parents=True, exist_ok=True)
        feature_id = self._next_id()
        directory = self.features_dir / f"{feature_id}-{slugify(title)}"
        try:
            directory.mkdir()
        except FileExistsError as exc:
            raise StateError(f"Feature directory already exists: {directory}") from exc

        timestamp = utc_now()
        state: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "id": feature_id,
            "title": title,
            "status": "planning",
            "current_role": "planner",
            "created_at": timestamp,
            "updated_at": timestamp,
            "summary": "Feature created; planning is ready to start.",
            "test_summary": "Not verified yet.",
            "review_summary": "Not reviewed yet.",
            "blocker": None,
            "last_feedback": None,
            "resume_status": None,
            "resume_role": None,
            "verification_scope": None,
            "pending_verification": None,
            "revision_count": 0,
            "repair_count": 0,
            "feature_path": self._relative(directory / "feature.md"),
            "report_path": self._relative(directory / "report.md"),
        }
        (directory / "feature.md").write_text(
            FEATURE_TEMPLATE.format(id=feature_id, title=title, request=request), encoding="utf-8"
        )
        (directory / "report.md").write_text(REPORT_TEMPLATE.format(id=feature_id), encoding="utf-8")
        write_json_atomic(directory / "state.json", state)
        self._append_event(
            directory, feature_id, "created", None, "planning", state["summary"]
        )
        return state

    def directory_for(self, feature_id: str) -> Path:
        normalized = normalize_id(feature_id)
        matches = [path for path in self.features_dir.glob(f"{normalized}-*") if path.is_dir()]
        if len(matches) != 1:
            raise StateError(f"Feature {normalized} was not found or is ambiguous.")
        if not (matches[0] / "state.json").is_file():
            raise StateError(f"Feature {normalized} has no state.json file.")
        return matches[0]

    def get(self, feature_id: str) -> dict[str, Any]:
        directory = self.directory_for(feature_id)
        state = read_json(directory / "state.json")
        if state.get("id") != normalize_id(feature_id):
            raise StateError(f"Feature ID mismatch in {directory / 'state.json'}.")
        if state.get("status") not in DEFAULT_ROLES:
            raise StateError(f"Unknown feature status in {directory / 'state.json'}.")
        return state

    def list(self) -> list[dict[str, Any]]:
        features: list[dict[str, Any]] = []
        if not self.features_dir.exists():
            return features
        for state_path in sorted(self.features_dir.glob("F*-*/state.json")):
            state = read_json(state_path)
            if not isinstance(state.get("id"), str) or state.get("status") not in DEFAULT_ROLES:
                raise StateError(f"Invalid feature state in {state_path}.")
            features.append(state)
        features.sort(key=lambda item: item["id"])
        return features

    def installed_target(self) -> str:
        manifest_path = self.factory_dir / "install.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return "opencode"
        target = manifest.get("target") if isinstance(manifest, dict) else None
        if target in {"opencode", "antigravity"}:
            return target
        return "opencode"

    def snapshot(self) -> dict[str, Any]:
        features: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        if self.features_dir.exists():
            for state_path in sorted(self.features_dir.glob("F*-*/state.json")):
                try:
                    state = read_json(state_path)
                    feature_id = state.get("id")
                    if not isinstance(feature_id, str) or not FEATURE_ID.fullmatch(feature_id):
                        raise StateError("Invalid feature ID.")
                    if state.get("status") not in DEFAULT_ROLES:
                        raise StateError("Invalid feature status.")
                    features.append(state)
                except StateError as exc:
                    errors.append({"path": self._relative(state_path), "error": str(exc)})
        features.sort(key=lambda item: item["id"])
        return {
            "generated_at": utc_now(),
            "target": self.installed_target(),
            "features": features,
            "errors": errors,
        }

    def artifacts(self, feature_id: str) -> dict[str, str]:
        directory = self.directory_for(feature_id)
        state = self.get(feature_id)
        artifacts: dict[str, str] = {"id": state["id"], "title": state["title"]}
        for filename, name in (("feature.md", "feature"), ("report.md", "report")):
            path = directory / filename
            try:
                artifacts[name] = path.read_text(encoding="utf-8")
            except OSError as exc:
                artifacts[name] = f"Unable to read {path.name}: {exc}"
        return artifacts

    def fingerprint(self) -> tuple[tuple[str, int, int], ...]:
        entries: list[tuple[str, int, int]] = []
        if self.features_dir.exists():
            for directory in self.features_dir.glob("F*-*"):
                if not directory.is_dir():
                    continue
                for name in ("state.json", "feature.md", "report.md"):
                    path = directory / name
                    try:
                        stat = path.stat()
                    except OSError:
                        continue
                    entries.append((str(path), stat.st_mtime_ns, stat.st_size))
        return tuple(sorted(entries))

    def transition(
        self,
        feature_id: str,
        target: str,
        role: str | None = None,
        summary: str | None = None,
        test_summary: str | None = None,
        review_summary: str | None = None,
    ) -> dict[str, Any]:
        directory = self.directory_for(feature_id)
        state = self.get(feature_id)
        current = state["status"]
        if target not in DEFAULT_ROLES or target in {"blocked", "awaiting_verification_trust"}:
            raise StateError(f"Unknown or restricted target status: {target}")
        if target not in TRANSITIONS.get(current, set()):
            raise StateError(f"Cannot transition {state['id']} from {current} to {target}.")
        selected_role = role or DEFAULT_ROLES[target]
        if selected_role not in ROLES:
            raise StateError(f"Unknown role: {selected_role}")
        state["status"] = target
        state["current_role"] = None if selected_role == "none" else selected_role
        if summary:
            state["summary"] = summary.strip()
        else:
            state["summary"] = f"Moved from {current} to {target}."
        if test_summary:
            state["test_summary"] = test_summary.strip()
        if review_summary:
            state["review_summary"] = review_summary.strip()
        state["blocker"] = None
        state["resume_status"] = None
        state["resume_role"] = None
        return self._save(directory, state, "transition", current, state["summary"])

    def approve(self, feature_id: str, decision: str = "") -> dict[str, Any]:
        directory = self.directory_for(feature_id)
        state = self.get(feature_id)
        current = state["status"]
        if current == "awaiting_plan_approval":
            from .verification import describe_profile, load_verification_scope

            scope_path = directory / "verification.json"
            scope = (
                load_verification_scope(scope_path)
                if scope_path.exists()
                else {"schema_version": 1, "profiles": []}
            )
            for entry in scope["profiles"]:
                if entry["action"] == "use":
                    describe_profile(self.root, entry["name"])
            state["verification_scope"] = scope
            target = "implementing"
            summary = "Plan approved; implementation is ready to start."
            decision_text = "Plan approved."
        elif current == "awaiting_final_approval":
            target = "done"
            summary = "Final delivery approved; feature is complete."
            decision_text = "Final delivery approved."
        else:
            raise StateError(f"{state['id']} is not waiting for approval (status: {current}).")
        if decision.strip():
            decision_text += f" {decision.strip()}"
        state["status"] = target
        state["current_role"] = DEFAULT_ROLES[target]
        if target == "done":
            state["current_role"] = None
        state["summary"] = summary
        state["last_feedback"] = None
        self._append_decision(directory, decision_text)
        return self._save(directory, state, "approved", current, summary)

    def revise(self, feature_id: str, feedback: str) -> dict[str, Any]:
        feedback = feedback.strip()
        if not feedback:
            raise StateError("Revision feedback is required.")
        directory = self.directory_for(feature_id)
        state = self.get(feature_id)
        current = state["status"]
        if current in {"awaiting_plan_approval", "awaiting_verification_trust"}:
            target = "planning"
        elif current == "awaiting_final_approval":
            target = "implementing"
            state["repair_count"] = 0
        else:
            raise StateError(f"{state['id']} cannot be revised while in status {current}.")
        state["status"] = target
        state["current_role"] = DEFAULT_ROLES[target]
        state["summary"] = "Revision requested; see the latest human decision."
        state["last_feedback"] = feedback
        state["pending_verification"] = None
        if target == "planning":
            state["verification_scope"] = None
        state["revision_count"] = int(state.get("revision_count", 0)) + 1
        self._append_decision(directory, f"Revision requested: {feedback}")
        return self._save(directory, state, "revision_requested", current, feedback)

    def request_verification_trust(
        self, feature_id: str, profile_name: str, expected_hash: str
    ) -> dict[str, Any]:
        """Pause builder for a human decision about one exact profile version."""

        from .verification import VerificationTrust, describe_profile, profile_action

        directory = self.directory_for(feature_id)
        state = self.get(feature_id)
        current = state["status"]
        if current not in {"implementing", "verifying"}:
            raise StateError(f"{state['id']} cannot request verification trust while in status {current}.")
        descriptor = describe_profile(self.root, profile_name)
        if profile_action(state, descriptor["profile"]) is None:
            raise StateError(f"Verification profile {descriptor['profile']} is not in the approved plan scope.")
        if descriptor["sha256"] != expected_hash:
            raise StateError("Verification profile content changed after the runner request; rerun verify.py.")
        trust_decision = VerificationTrust(self.root).decision(state["id"], descriptor)
        if trust_decision["status"] == "trusted":
            raise StateError(f"Verification profile {descriptor['profile']} is already trusted at this hash.")
        reason = (
            "reconsideration"
            if trust_decision["status"] == "rejected"
            else trust_decision["reason"]
        )
        state["pending_verification"] = {
            "profile": descriptor["profile"],
            "description": descriptor["description"],
            "profile_path": descriptor["profile_path"],
            "sha256": descriptor["sha256"],
            "command": descriptor["command"],
            "files": descriptor["files"],
            "reason": reason,
            "requested_at": utc_now(),
            "resume_status": current,
        }
        state["status"] = "awaiting_verification_trust"
        state["current_role"] = None
        description = descriptor["description"] or "No profile description provided."
        state["summary"] = (
            f"Verification profile {descriptor['profile']} requires trust: {description} "
            f"Review {descriptor['profile_path']} and hashed files: {', '.join(descriptor['files'])}."
        )
        return self._save(directory, state, "verification_trust_requested", current, state["summary"])

    def resolve_verification_trust(self, feature_id: str, decision: str) -> dict[str, Any]:
        """Apply a human trust, guarded fallback, or block decision."""

        from .verification import VerificationTrust, describe_profile

        if decision not in {"trust", "guarded", "block"}:
            raise StateError("Verification decision must be trust, guarded, or block.")
        directory = self.directory_for(feature_id)
        state = self.get(feature_id)
        current = state["status"]
        if current != "awaiting_verification_trust":
            raise StateError(f"{state['id']} is not waiting for verification trust.")
        pending = state.get("pending_verification")
        if not isinstance(pending, dict):
            raise StateError(f"{state['id']} has no pending verification request.")
        target = pending.get("resume_status")
        if target not in {"implementing", "verifying"}:
            raise StateError("Pending verification request has no valid builder state to resume.")
        trust = VerificationTrust(self.root)
        name = pending.get("profile")
        fingerprint = pending.get("sha256")
        pending_descriptor = {"profile": name, "sha256": fingerprint}
        if decision == "trust":
            descriptor = describe_profile(self.root, name)
            if descriptor["sha256"] != fingerprint:
                raise StateError("Verification profile content changed while waiting; no trust was applied.")
            trust.trust(descriptor, state["id"])
            state["status"] = target
            state["current_role"] = "builder"
            state["summary"] = f"Verification profile {name} trusted; rerun it through verify.py."
            event = "verification_trusted"
            decision_text = f"Verification profile {name} trusted at SHA-256 {fingerprint}."
        elif decision == "guarded":
            trust.reject(state["id"], pending_descriptor, "guarded")
            state["status"] = target
            state["current_role"] = "builder"
            state["summary"] = (
                f"Automatic use of verification profile {name} rejected; "
                "continue with direct commands and normal shell approvals."
            )
            event = "verification_guarded"
            decision_text = f"Verification profile {name} rejected for automatic use; guarded commands selected."
        else:
            trust.reject(state["id"], pending_descriptor, "block")
            state["status"] = "blocked"
            state["current_role"] = None
            state["resume_status"] = target
            state["resume_role"] = "builder"
            state["blocker"] = f"Verification profile {name} was not trusted; human guidance is required."
            state["summary"] = state["blocker"]
            event = "verification_blocked"
            decision_text = f"Verification profile {name} rejected; feature blocked."

        if decision != "block":
            state["blocker"] = None
            state["resume_status"] = None
            state["resume_role"] = None
        state["pending_verification"] = None
        self._append_decision(directory, decision_text)
        return self._save(directory, state, event, current, state["summary"])

    def repair(
        self,
        feature_id: str,
        summary: str,
        review_summary: str | None = None,
    ) -> dict[str, Any]:
        directory = self.directory_for(feature_id)
        state = self.get(feature_id)
        current = state["status"]
        if current not in {"verifying", "reviewing"}:
            raise StateError(f"{state['id']} cannot enter a repair cycle from {current}.")
        maximum = self.config()["workflow"]["max_repair_rounds"]
        repairs = int(state.get("repair_count", 0))
        if review_summary:
            state["review_summary"] = review_summary.strip()
        if repairs >= maximum:
            state["status"] = "blocked"
            state["current_role"] = None
            state["resume_status"] = current
            state["resume_role"] = DEFAULT_ROLES[current]
            state["blocker"] = f"Repair limit reached ({maximum}); human guidance is required."
            state["summary"] = summary.strip() or state["blocker"]
            return self._save(directory, state, "repair_limit_reached", current, state["summary"])
        state["status"] = "implementing"
        state["current_role"] = "builder"
        state["repair_count"] = repairs + 1
        state["summary"] = summary.strip() or "Review findings returned to the builder."
        state["review_summary"] = "Repair in progress; a new review is required."
        return self._save(directory, state, "repair_started", current, state["summary"])

    def block(self, feature_id: str, reason: str) -> dict[str, Any]:
        reason = reason.strip()
        if not reason:
            raise StateError("A blocker reason is required.")
        directory = self.directory_for(feature_id)
        state = self.get(feature_id)
        current = state["status"]
        if current in {"blocked", "done"}:
            raise StateError(f"{state['id']} cannot be blocked from {current}.")
        state["status"] = "blocked"
        state["resume_status"] = current
        state["resume_role"] = state.get("current_role")
        state["current_role"] = None
        state["blocker"] = reason
        state["summary"] = reason
        return self._save(directory, state, "blocked", current, reason)

    def resume(self, feature_id: str) -> dict[str, Any]:
        directory = self.directory_for(feature_id)
        state = self.get(feature_id)
        if state["status"] != "blocked":
            raise StateError(f"{state['id']} is not blocked.")
        target = state.get("resume_status")
        if target not in DEFAULT_ROLES or target in {"blocked", "done"}:
            raise StateError(f"{state['id']} has no valid state to resume.")
        role = state.get("resume_role") or DEFAULT_ROLES[target]
        state["status"] = target
        state["current_role"] = None if role == "none" else role
        state["summary"] = f"Resumed at {target}; previous blocker: {state.get('blocker')}"
        state["blocker"] = None
        state["resume_status"] = None
        state["resume_role"] = None
        return self._save(directory, state, "resumed", "blocked", state["summary"])

    def _append_decision(self, directory: Path, text: str) -> None:
        with (directory / "report.md").open("a", encoding="utf-8") as report:
            report.write(f"\n- {utc_now()}: {text}\n")
