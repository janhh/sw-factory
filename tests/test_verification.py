from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from sw_factory.state import FeatureStore, StateError
from sw_factory.verification import (
    VerificationRunner,
    VerificationTrust,
    describe_profile,
    main as verification_main,
)

SOURCE_ROOT = Path(__file__).resolve().parents[1]


class VerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.scripts = self.root / "verification" / "scripts"
        self.scripts.mkdir(parents=True)
        self.store = FeatureStore(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def write_script(self, content: str = 'print("verification ok")\n', name: str = "check.py") -> str:
        relative = f"verification/scripts/{name}"
        (self.root / relative).write_text(content, encoding="utf-8")
        return relative

    def write_profile(
        self,
        script: str,
        *,
        name: str = "static",
        timeout: int = 5,
        files: list[str] | None = None,
    ) -> None:
        document = {
            "schema_version": 1,
            "profiles": {
                name: {
                    "description": "Test verification",
                    "command": [sys.executable, script],
                    "files": files or [script],
                    "timeout_seconds": timeout,
                }
            },
        }
        (self.root / "verification" / "profiles.json").write_text(
            json.dumps(document), encoding="utf-8"
        )

    def create_feature(self, *profiles: str) -> str:
        state = self.store.create("Verification feature", "Verify the change")
        feature_id = state["id"]
        directory = self.store.directory_for(feature_id)
        scope = {
            "schema_version": 1,
            "profiles": [{"name": name, "action": "use"} for name in profiles],
        }
        (directory / "verification.json").write_text(json.dumps(scope), encoding="utf-8")
        self.store.transition(feature_id, "awaiting_plan_approval")
        self.store.approve(feature_id)
        return feature_id

    def trust(self, name: str = "static") -> None:
        VerificationTrust(self.root).trust(describe_profile(self.root, name))

    def test_untrusted_profile_returns_hash_without_executing(self) -> None:
        script = self.write_script('from pathlib import Path\nPath("ran.txt").write_text("ran")\n')
        self.write_profile(script)
        feature_id = self.create_feature("static")

        first = VerificationRunner(self.root).run(feature_id, "static")
        second = VerificationRunner(self.root).run(feature_id, "static")

        self.assertEqual(first["status"], "trust_required")
        self.assertEqual(first["reason"], "new_profile")
        self.assertEqual(first["profile_path"], "verification/profiles.json")
        self.assertEqual(first["files"], [script])
        self.assertEqual(len(first["sha256"]), 64)
        self.assertEqual(first["sha256"], second["sha256"])
        self.assertFalse((self.root / "ran.txt").exists())

    def test_trust_gate_resumes_builder_and_runs_exact_version(self) -> None:
        script = self.write_script('from pathlib import Path\nPath("ran.txt").write_text("ran")\nprint("ok")\n')
        self.write_profile(script)
        feature_id = self.create_feature("static")
        pending = VerificationRunner(self.root).run(feature_id, "static")

        with self.assertRaises(StateError):
            self.store.request_verification_trust(feature_id, "static", "0" * 64)
        requested = self.store.request_verification_trust(feature_id, "static", pending["sha256"])
        self.assertEqual(requested["status"], "awaiting_verification_trust")
        self.assertIsNone(requested["current_role"])
        self.assertEqual(requested["pending_verification"]["profile"], "static")
        self.assertEqual(requested["pending_verification"]["description"], "Test verification")
        self.assertEqual(requested["pending_verification"]["profile_path"], "verification/profiles.json")
        self.assertEqual(requested["pending_verification"]["files"], [script])
        self.assertEqual(requested["pending_verification"]["command"], [sys.executable, script])
        self.assertIn(script, requested["summary"])

        resolved = self.store.resolve_verification_trust(feature_id, "trust")
        self.assertEqual(resolved["status"], "implementing")
        self.assertEqual(resolved["current_role"], "builder")
        self.assertIsNone(resolved["pending_verification"])
        result = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["stdout"], "ok\n")
        self.assertEqual((self.root / "ran.txt").read_text(encoding="utf-8"), "ran")
        self.assertTrue(VerificationTrust(self.root).path.is_file())
        self.assertIn("trusted at SHA-256", self.store.artifacts(feature_id)["report"])

    def test_content_and_profile_changes_invalidate_trust(self) -> None:
        script = self.write_script()
        self.write_profile(script)
        feature_id = self.create_feature("static")
        self.trust()
        original = describe_profile(self.root, "static")["sha256"]

        (self.root / script).write_text('print("changed")\n', encoding="utf-8")
        changed = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(changed["status"], "trust_required")
        self.assertEqual(changed["reason"], "content_changed")
        self.assertNotEqual(changed["sha256"], original)

        self.write_profile(script, timeout=6)
        profile_change = describe_profile(self.root, "static")
        self.assertNotEqual(profile_change["sha256"], changed["sha256"])

        helper = self.write_script("VALUE = 1\n", name="helper.py")
        self.write_profile(script, files=[script, helper])
        with_helper = describe_profile(self.root, "static")["sha256"]
        (self.root / helper).write_text("VALUE = 2\n", encoding="utf-8")
        self.assertNotEqual(describe_profile(self.root, "static")["sha256"], with_helper)

    def test_changed_content_cannot_be_trusted_while_waiting(self) -> None:
        script = self.write_script()
        self.write_profile(script)
        feature_id = self.create_feature("static")
        pending = VerificationRunner(self.root).run(feature_id, "static")
        self.store.request_verification_trust(feature_id, "static", pending["sha256"])
        (self.root / script).write_text('print("new content")\n', encoding="utf-8")

        with self.assertRaisesRegex(StateError, "changed while waiting"):
            self.store.resolve_verification_trust(feature_id, "trust")
        self.assertEqual(self.store.get(feature_id)["status"], "awaiting_verification_trust")
        self.assertFalse(VerificationTrust(self.root).path.exists())

        guarded = self.store.resolve_verification_trust(feature_id, "guarded")
        self.assertEqual(guarded["status"], "implementing")
        self.assertIsNone(guarded["pending_verification"])

    def test_missing_content_can_still_be_blocked(self) -> None:
        script = self.write_script()
        self.write_profile(script)
        feature_id = self.create_feature("static")
        pending = VerificationRunner(self.root).run(feature_id, "static")
        self.store.request_verification_trust(feature_id, "static", pending["sha256"])
        (self.root / script).unlink()

        blocked = self.store.resolve_verification_trust(feature_id, "block")
        self.assertEqual(blocked["status"], "blocked")
        self.assertIsNone(blocked["pending_verification"])

    def test_guarded_fallback_is_feature_scoped_and_never_executes_profile(self) -> None:
        script = self.write_script('from pathlib import Path\nPath("ran.txt").write_text("ran")\n')
        self.write_profile(script)
        feature_id = self.create_feature("static")
        pending = VerificationRunner(self.root).run(feature_id, "static")
        self.store.request_verification_trust(feature_id, "static", pending["sha256"])
        resolved = self.store.resolve_verification_trust(feature_id, "guarded")

        self.assertEqual(resolved["status"], "implementing")
        rejected = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(rejected["status"], "trust_rejected")
        self.assertEqual(rejected["reason"], "guarded")
        self.assertFalse((self.root / "ran.txt").exists())
        stored = json.loads(VerificationTrust(self.root).path.read_text(encoding="utf-8"))
        self.assertEqual(stored["profiles"], {})
        self.assertEqual(stored["rejections"][0]["decision"], "guarded")

        other_feature = self.create_feature("static")
        other = VerificationRunner(self.root).run(other_feature, "static")
        self.assertEqual(other["status"], "trust_required")
        self.store.request_verification_trust(other_feature, "static", other["sha256"])
        self.store.resolve_verification_trust(other_feature, "trust")
        self.assertEqual(VerificationRunner(self.root).run(other_feature, "static")["status"], "passed")
        self.assertEqual(VerificationRunner(self.root).run(feature_id, "static")["status"], "trust_rejected")

        reconsidered = self.store.request_verification_trust(feature_id, "static", other["sha256"])
        self.assertEqual(reconsidered["pending_verification"]["reason"], "reconsideration")
        self.store.resolve_verification_trust(feature_id, "trust")
        self.assertEqual(VerificationRunner(self.root).run(feature_id, "static")["status"], "passed")

    def test_block_and_revision_leave_the_trust_gate_safely(self) -> None:
        script = self.write_script()
        self.write_profile(script)
        blocked_feature = self.create_feature("static")
        pending = VerificationRunner(self.root).run(blocked_feature, "static")
        self.store.request_verification_trust(blocked_feature, "static", pending["sha256"])
        blocked = self.store.resolve_verification_trust(blocked_feature, "block")
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["resume_status"], "implementing")
        self.store.resume(blocked_feature)
        rejected = VerificationRunner(self.root).run(blocked_feature, "static")
        self.assertEqual(rejected["status"], "trust_rejected")

        revised_feature = self.create_feature("static")
        pending = VerificationRunner(self.root).run(revised_feature, "static")
        self.store.request_verification_trust(revised_feature, "static", pending["sha256"])
        revised = self.store.revise(revised_feature, "Use a different verification approach")
        self.assertEqual(revised["status"], "planning")
        self.assertIsNone(revised["verification_scope"])
        self.assertIsNone(revised["pending_verification"])

    def test_profile_must_be_in_approved_plan_scope(self) -> None:
        script = self.write_script('from pathlib import Path\nPath("ran.txt").write_text("ran")\n')
        self.write_profile(script)
        feature_id = self.create_feature()
        result = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(result["status"], "not_in_plan")
        self.assertFalse((self.root / "ran.txt").exists())
        with self.assertRaisesRegex(StateError, "not in the approved plan"):
            self.store.request_verification_trust(feature_id, "static", result["sha256"])

    def test_invalid_scope_blocks_plan_approval(self) -> None:
        state = self.store.create("Invalid scope", "Do not approve invalid JSON")
        feature_id = state["id"]
        directory = self.store.directory_for(feature_id)
        (directory / "verification.json").write_text(
            json.dumps({"schema_version": 1, "profiles": [{"name": "static", "action": "use"}, {"name": "static", "action": "use"}]}),
            encoding="utf-8",
        )
        self.store.transition(feature_id, "awaiting_plan_approval")
        with self.assertRaisesRegex(StateError, "duplicate"):
            self.store.approve(feature_id)
        self.assertEqual(self.store.get(feature_id)["status"], "awaiting_plan_approval")
        for action in ([], {}, 1, None):
            with self.subTest(action=action):
                (directory / "verification.json").write_text(
                    json.dumps({"schema_version": 1, "profiles": [{"name": "static", "action": action}]}),
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(StateError, "action must be"):
                    self.store.approve(feature_id)
                self.assertEqual(self.store.get(feature_id)["status"], "awaiting_plan_approval")

    def test_plan_use_requires_an_existing_profile_but_create_allows_one(self) -> None:
        state = self.store.create("Profile availability", "Validate profiles during planning")
        feature_id = state["id"]
        directory = self.store.directory_for(feature_id)
        path = directory / "verification.json"
        path.write_text(
            json.dumps({"schema_version": 1, "profiles": [{"name": "missing", "action": "use"}]}),
            encoding="utf-8",
        )
        self.store.transition(feature_id, "awaiting_plan_approval")
        with self.assertRaisesRegex(StateError, "profiles.json|regular file"):
            self.store.approve(feature_id)
        self.assertEqual(self.store.get(feature_id)["status"], "awaiting_plan_approval")

        path.write_text(
            json.dumps(
                {"schema_version": 1, "profiles": [{"name": "missing", "action": "create_or_update"}]}
            ),
            encoding="utf-8",
        )
        approved = self.store.approve(feature_id)
        self.assertEqual(approved["status"], "implementing")
        self.assertEqual(approved["verification_scope"]["profiles"][0]["action"], "create_or_update")

    def test_unsafe_files_and_unknown_profile_fields_are_rejected(self) -> None:
        script = self.write_script()
        self.write_profile(script, files=["../outside.py"])
        with self.assertRaisesRegex(StateError, "project-relative"):
            describe_profile(self.root, "static")

        self.write_profile(script, files=["verification"])
        with self.assertRaisesRegex(StateError, "regular file"):
            describe_profile(self.root, "static")

        (self.root / "real.py").write_text("print('unsafe')\n", encoding="utf-8")
        (self.root / "verification" / "scripts" / "linked.py").symlink_to(self.root / "real.py")
        self.write_profile(script, files=["verification/scripts/linked.py"])
        with self.assertRaisesRegex(StateError, "cannot be symlinks"):
            describe_profile(self.root, "static")

        helper = self.write_script("print('helper')\n", name="helper.py")
        self.write_profile(script, files=[helper])
        with self.assertRaisesRegex(StateError, "must be listed in files"):
            describe_profile(self.root, "static")

        document = json.loads((self.root / "verification" / "profiles.json").read_text(encoding="utf-8"))
        document["profiles"]["static"]["shell"] = True
        (self.root / "verification" / "profiles.json").write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaisesRegex(StateError, "unknown fields"):
            describe_profile(self.root, "static")

    def test_command_entrypoints_cannot_bypass_the_hash(self) -> None:
        root_script = self.root / "check.py"
        root_script.write_text("print('v1')\n", encoding="utf-8")
        self.write_profile("check.py")
        feature_id = self.create_feature("static")
        self.trust()
        first = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(first["status"], "passed")
        root_script.write_text("print('v2')\n", encoding="utf-8")
        changed = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(changed["status"], "trust_required")
        self.assertNotEqual(changed["sha256"], first["sha256"])

        self.write_profile(str(root_script), files=["check.py"])
        with self.assertRaisesRegex(StateError, "absolute file operand"):
            describe_profile(self.root, "static")

        module_script = self.write_script()
        document = json.loads((self.root / "verification" / "profiles.json").read_text(encoding="utf-8"))
        for command in (
            [sys.executable, "-m", "verification.scripts.check"],
            [sys.executable, "-c", "print('unhashed')"],
            [sys.executable, "--eval", "print('unhashed')"],
        ):
            with self.subTest(command=command):
                document["profiles"]["static"]["command"] = command
                document["profiles"]["static"]["files"] = [module_script]
                (self.root / "verification" / "profiles.json").write_text(
                    json.dumps(document), encoding="utf-8"
                )
                with self.assertRaisesRegex(StateError, "hashed script file"):
                    describe_profile(self.root, "static")

        document["profiles"]["static"]["command"] = [sys.executable, "--version"]
        (self.root / "verification" / "profiles.json").write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaisesRegex(StateError, "at least one hashed script"):
            describe_profile(self.root, "static")

    def test_option_terminator_cannot_hide_a_dash_prefixed_script(self) -> None:
        (self.root / "check.py").write_text("print('argument')\n", encoding="utf-8")
        (self.root / "-script.py").write_text("print('v1')\n", encoding="utf-8")
        self.write_profile("check.py")
        path = self.root / "verification" / "profiles.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["profiles"]["static"]["command"] = [
            sys.executable,
            "--",
            "-script.py",
            "check.py",
        ]
        path.write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaisesRegex(StateError, "-script.py.*must be listed"):
            describe_profile(self.root, "static")

        document["profiles"]["static"]["files"] = ["check.py", "-script.py"]
        path.write_text(json.dumps(document), encoding="utf-8")
        feature_id = self.create_feature("static")
        self.trust()
        first = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(first["status"], "passed")
        (self.root / "-script.py").write_text("print('v2')\n", encoding="utf-8")
        changed = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(changed["status"], "trust_required")
        self.assertNotEqual(changed["sha256"], first["sha256"])

    def test_failed_command_timeout_and_output_limit_are_reported(self) -> None:
        script = self.write_script('import sys\nprint("failed")\nsys.exit(7)\n')
        self.write_profile(script)
        feature_id = self.create_feature("static")
        self.trust()
        failed = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["exit_code"], 7)

        self.write_script('print("x" * 1000000)\n')
        self.write_profile(script)
        self.trust()
        output = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(output["status"], "passed")
        self.assertEqual(len(output["stdout"]), 4000)
        self.assertTrue(output["output_truncated"])

        self.write_script("import time\nprint('before timeout', flush=True)\ntime.sleep(2)\n")
        self.write_profile(script, timeout=1)
        self.trust()
        timed_out = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(timed_out["status"], "timeout")
        self.assertIsNone(timed_out["exit_code"])
        self.assertEqual(timed_out["stdout"], "before timeout\n")

    @unittest.skipUnless(os.name == "posix", "POSIX process groups are required")
    def test_timeout_kills_descendants_that_ignore_sigterm(self) -> None:
        script = self.write_script(
            "import subprocess, sys, time\n"
            "child_code = \"import signal,time; from pathlib import Path; "
            "signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(2); "
            "Path('child-ran.txt').write_text('ran')\"\n"
            "subprocess.Popen([sys.executable, '-c', child_code])\n"
            "print('child started', flush=True)\n"
            "time.sleep(10)\n"
        )
        self.write_profile(script, timeout=1)
        feature_id = self.create_feature("static")
        self.trust()

        timed_out = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(timed_out["status"], "timeout")
        self.assertEqual(timed_out["stdout"], "child started\n")
        time.sleep(1.2)
        self.assertFalse((self.root / "child-ran.txt").exists())

    @unittest.skipUnless(os.name == "posix", "POSIX process groups are required")
    def test_successful_profile_cleans_up_background_descendants(self) -> None:
        script = self.write_script(
            "import subprocess, sys\n"
            "child_code = \"import time; from pathlib import Path; time.sleep(1); "
            "Path('late-child.txt').write_text('ran')\"\n"
            "subprocess.Popen([sys.executable, '-c', child_code])\n"
            "print('parent done', flush=True)\n"
        )
        self.write_profile(script)
        feature_id = self.create_feature("static")
        self.trust()

        result = VerificationRunner(self.root).run(feature_id, "static")
        self.assertEqual(result["status"], "passed")
        time.sleep(1.2)
        self.assertFalse((self.root / "late-child.txt").exists())

    @unittest.skipUnless(os.name == "posix", "POSIX signals and process groups are required")
    def test_interrupting_runner_kills_profile_and_descendants(self) -> None:
        script = self.write_script(
            "import os, subprocess, sys, time\n"
            "from pathlib import Path\n"
            "Path('profile-pid.txt').write_text(str(os.getpid()))\n"
            "child_code = \"import time; from pathlib import Path; "
            "Path('child-started.txt').write_text('started'); time.sleep(2); "
            "Path('interrupt-completed.txt').write_text('done')\"\n"
            "subprocess.Popen([sys.executable, '-c', child_code])\n"
            "time.sleep(10)\n"
        )
        self.write_profile(script)
        feature_id = self.create_feature("static")
        self.trust()
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(SOURCE_ROOT) + os.pathsep + environment.get("PYTHONPATH", "")
        runner = subprocess.Popen(
            [sys.executable, "-m", "sw_factory.verification", feature_id, "static"],
            cwd=self.root,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 5
            while not (self.root / "child-started.txt").exists():
                if runner.poll() is not None:
                    stdout, stderr = runner.communicate()
                    self.fail(f"Runner exited before profile start: {runner.returncode}\n{stdout}\n{stderr}")
                if time.monotonic() >= deadline:
                    self.fail("Timed out waiting for the profile descendant to start")
                time.sleep(0.02)
            runner.send_signal(signal.SIGINT)
            runner.communicate(timeout=5)
            self.assertNotEqual(runner.returncode, 0)
            time.sleep(2.2)
            self.assertFalse((self.root / "interrupt-completed.txt").exists())
        finally:
            if runner.poll() is None:
                runner.kill()
                runner.communicate()
            pid_path = self.root / "profile-pid.txt"
            if pid_path.exists():
                try:
                    os.killpg(int(pid_path.read_text(encoding="utf-8")), signal.SIGKILL)
                except (ProcessLookupError, ValueError):
                    pass

    def test_verify_cli_has_stable_policy_exit_codes(self) -> None:
        script = self.write_script()
        self.write_profile(script)
        feature_id = self.create_feature("static")
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = verification_main([feature_id, "static"], project_root=self.root)
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "trust_required")

        self.trust()
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = verification_main([feature_id, "static"], project_root=self.root)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "passed")

        stderr = io.StringIO()
        with self.assertRaises(SystemExit) as context, redirect_stderr(stderr):
            verification_main([feature_id, "static", "extra"], project_root=self.root)
        self.assertEqual(context.exception.code, 2)
        self.assertIn("unrecognized arguments", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
