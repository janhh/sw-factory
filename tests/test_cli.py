from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from sw_factory.cli import main
from sw_factory.verification import describe_profile


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def run_cli(self, *arguments: str) -> tuple[int, dict, dict | None]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = main(list(arguments), project_root=self.root)
        output = stdout.getvalue()
        error = stderr.getvalue()
        return result, json.loads(output) if output else {}, json.loads(error) if error else None

    def test_create_list_show_and_guarded_transition(self) -> None:
        code, created, error = self.run_cli(
            "new", "--title", "CLI feature", "--request", "Test the command line"
        )
        self.assertEqual(code, 0)
        self.assertIsNone(error)
        self.assertEqual(created["id"], "F001")

        code, listing, _ = self.run_cli("list")
        self.assertEqual(code, 0)
        self.assertEqual(len(listing["features"]), 1)
        code, shown, _ = self.run_cli("show", "f001")
        self.assertEqual(code, 0)
        self.assertEqual(shown["status"], "planning")

        code, _, error = self.run_cli("transition", "F001", "done")
        self.assertEqual(code, 2)
        self.assertIn("Cannot transition", error["error"])
        code, shown, _ = self.run_cli("show", "F001")
        self.assertEqual(shown["status"], "planning")

    def test_missing_feature_and_revision_feedback_have_useful_errors(self) -> None:
        code, _, error = self.run_cli("show", "F999")
        self.assertEqual(code, 2)
        self.assertIn("not found", error["error"])
        self.run_cli("new", "--title", "CLI feature", "--request", "Test errors")
        self.run_cli("transition", "F001", "awaiting_plan_approval")
        code, _, error = self.run_cli("revise", "F001", "--feedback", " ")
        self.assertEqual(code, 2)
        self.assertIn("feedback is required", error["error"])

    def test_invalid_verification_scope_returns_structured_error(self) -> None:
        self.run_cli("new", "--title", "Invalid scope", "--request", "Return JSON errors")
        directory = self.root / ".factory" / "features" / "F001-invalid-scope"
        (directory / "verification.json").write_text(
            json.dumps({"schema_version": 1, "profiles": [{"name": "static", "action": []}]}),
            encoding="utf-8",
        )
        self.run_cli("transition", "F001", "awaiting_plan_approval")
        code, output, error = self.run_cli("approve", "F001")
        self.assertEqual(code, 2)
        self.assertEqual(output, {})
        self.assertIn("action must be", error["error"])

    def test_verification_request_and_resolution_commands(self) -> None:
        self.run_cli("new", "--title", "CLI verification", "--request", "Test trust decisions")
        directory = self.root / ".factory" / "features" / "F001-cli-verification"
        (directory / "verification.json").write_text(
            json.dumps({"schema_version": 1, "profiles": [{"name": "static", "action": "use"}]}),
            encoding="utf-8",
        )
        script = self.root / "verification" / "scripts" / "check.py"
        script.parent.mkdir(parents=True)
        script.write_text("print('ok')\n", encoding="utf-8")
        (self.root / "verification" / "profiles.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "profiles": {
                        "static": {
                            "command": [sys.executable, "verification/scripts/check.py"],
                            "files": ["verification/scripts/check.py"],
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        self.run_cli("transition", "F001", "awaiting_plan_approval")
        self.run_cli("approve", "F001")
        fingerprint = describe_profile(self.root, "static")["sha256"]

        code, requested, error = self.run_cli(
            "verification-request", "F001", "static", "--hash", fingerprint
        )
        self.assertEqual(code, 0)
        self.assertIsNone(error)
        self.assertEqual(requested["status"], "awaiting_verification_trust")
        code, resolved, _ = self.run_cli("verification-resolve", "F001", "guarded")
        self.assertEqual(code, 0)
        self.assertEqual(resolved["status"], "implementing")
        self.assertIsNone(resolved["pending_verification"])


if __name__ == "__main__":
    unittest.main()
