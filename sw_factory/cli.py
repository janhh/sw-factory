"""Command-line interface used by OpenCode agents and developers."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .state import FeatureStore, StateError


def build_parser(default_root: Path) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="factory.py", description="Manage file-based software-factory features."
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=default_root,
        help="Project containing .factory (defaults to the installed project root).",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    new = commands.add_parser("new", help="Create a feature in the planning state.")
    new.add_argument("--title", required=True, help="Short English feature title.")
    new.add_argument("--request", required=True, help="Original user request.")

    commands.add_parser("list", help="List all feature states as JSON.")

    show = commands.add_parser("show", help="Show one feature state as JSON.")
    show.add_argument("feature_id")

    transition = commands.add_parser("transition", help="Advance a normal workflow step.")
    transition.add_argument("feature_id")
    transition.add_argument("target")
    transition.add_argument("--role", choices=["factory", "planner", "builder", "reviewer", "none"])
    transition.add_argument("--summary")
    transition.add_argument("--test-summary")
    transition.add_argument("--review-summary")

    approve = commands.add_parser("approve", help="Approve the current human gate.")
    approve.add_argument("feature_id")
    approve.add_argument("--decision", default="", help="Optional approval note.")

    revise = commands.add_parser("revise", help="Request plan or delivery changes.")
    revise.add_argument("feature_id")
    revise.add_argument("--feedback", required=True)

    verification_request = commands.add_parser(
        "verification-request", help="Pause for trust in an exact verification profile version."
    )
    verification_request.add_argument("feature_id")
    verification_request.add_argument("profile")
    verification_request.add_argument("--hash", required=True, dest="expected_hash")

    verification_resolve = commands.add_parser(
        "verification-resolve", help="Apply the user's verification trust decision."
    )
    verification_resolve.add_argument("feature_id")
    verification_resolve.add_argument("decision", choices=["trust", "guarded", "block"])

    repair = commands.add_parser("repair", help="Return verification/review findings to the builder.")
    repair.add_argument("feature_id")
    repair.add_argument("--summary", required=True)
    repair.add_argument("--review-summary")

    block = commands.add_parser("block", help="Stop a feature with an actionable blocker.")
    block.add_argument("feature_id")
    block.add_argument("--reason", required=True)

    resume = commands.add_parser("resume", help="Resume a blocked feature at its previous step.")
    resume.add_argument("feature_id")

    dashboard = commands.add_parser("dashboard", help="Serve the read-only live dashboard.")
    dashboard.add_argument("--port", type=int, help="Local HTTP port (default: .factory/config.json).")
    return parser


def emit(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def main(argv: Sequence[str] | None = None, project_root: Path | None = None) -> int:
    default_root = (project_root or Path.cwd()).resolve()
    parser = build_parser(default_root)
    arguments = parser.parse_args(argv)
    store = FeatureStore(arguments.project_root)

    try:
        if arguments.command == "new":
            emit(store.create(arguments.title, arguments.request))
        elif arguments.command == "list":
            emit({"features": store.list()})
        elif arguments.command == "show":
            emit(store.get(arguments.feature_id))
        elif arguments.command == "transition":
            emit(
                store.transition(
                    arguments.feature_id,
                    arguments.target,
                    role=arguments.role,
                    summary=arguments.summary,
                    test_summary=arguments.test_summary,
                    review_summary=arguments.review_summary,
                )
            )
        elif arguments.command == "approve":
            emit(store.approve(arguments.feature_id, arguments.decision))
        elif arguments.command == "revise":
            emit(store.revise(arguments.feature_id, arguments.feedback))
        elif arguments.command == "verification-request":
            emit(
                store.request_verification_trust(
                    arguments.feature_id, arguments.profile, arguments.expected_hash
                )
            )
        elif arguments.command == "verification-resolve":
            emit(store.resolve_verification_trust(arguments.feature_id, arguments.decision))
        elif arguments.command == "repair":
            emit(store.repair(arguments.feature_id, arguments.summary, arguments.review_summary))
        elif arguments.command == "block":
            emit(store.block(arguments.feature_id, arguments.reason))
        elif arguments.command == "resume":
            emit(store.resume(arguments.feature_id))
        elif arguments.command == "dashboard":
            from .dashboard import serve

            port = arguments.port
            if port is None:
                port = store.config()["dashboard"]["port"]
            if not 0 <= port <= 65535:
                raise StateError("Dashboard port must be between 0 and 65535.")
            serve(store, port)
        else:  # pragma: no cover - argparse enforces the command choices.
            parser.error("Unknown command")
    except StateError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nDashboard stopped.", file=sys.stderr)
    return 0
