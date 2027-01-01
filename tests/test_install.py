from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from fnmatch import fnmatchcase
from pathlib import Path

from install import InstallError, install
from sw_factory.state import FeatureStore

SOURCE_ROOT = Path(__file__).resolve().parents[1]


class InstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.target = Path(self.temporary.name) / "project"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_new_install_requires_explicit_target(self) -> None:
        with self.assertRaisesRegex(InstallError, "--target is required"):
            install(self.target, SOURCE_ROOT)
        with self.assertRaisesRegex(InstallError, "Unsupported target"):
            install(self.target, SOURCE_ROOT, target="unknown")
        self.assertFalse(self.target.exists())

    def test_install_opencode_preserves_project_files_and_cli_works_outside_cwd(self) -> None:
        self.target.mkdir()
        agents = self.target / "AGENTS.md"
        agents.write_text("Existing project rules\n", encoding="utf-8")
        opencode = self.target / "opencode.json"
        opencode.write_text('{"agents":{"existing":{}}}\n', encoding="utf-8")

        actions = install(self.target, SOURCE_ROOT, target="opencode")
        self.assertIn(".opencode/agents/factory.md", actions["created"])
        self.assertEqual(agents.read_text(encoding="utf-8"), "Existing project rules\n")
        self.assertEqual(json.loads(opencode.read_text())["agents"], {"existing": {}})
        self.assertTrue((self.target / ".factory/tools/sw_factory/static/index.html").is_file())
        self.assertTrue((self.target / ".factory/tools/verify.py").is_file())
        self.assertFalse((self.target / ".agents").exists())

        manifest = json.loads((self.target / ".factory/install.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(manifest["target"], "opencode")
        self.assertIn(".opencode/agents/factory.md", manifest["file_hashes"])
        self.assertNotIn(".factory/config.json", manifest["file_hashes"])
        expected_hash = hashlib.sha256(
            (self.target / ".opencode/agents/factory.md").read_bytes()
        ).hexdigest()
        self.assertEqual(manifest["file_hashes"][".opencode/agents/factory.md"], expected_hash)

        store = FeatureStore(self.target)
        store.create("Test installed CLI", "Original request")
        result = subprocess.run(
            ["python3", str(self.target / ".factory/tools/factory.py"), "list"],
            cwd="/",
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["features"][0]["id"], "F001")

    def test_install_antigravity_creates_only_agents_adapter(self) -> None:
        actions = install(self.target, SOURCE_ROOT, target="antigravity")
        self.assertIn(".agents/agents/factory.md", actions["created"])
        self.assertIn(".agents/skills/factory-new/SKILL.md", actions["created"])
        self.assertIn(".agents/hooks.json", actions["created"])
        self.assertIn(".agents/hooks/factory_guard.py", actions["created"])
        self.assertIn(".agents/rules/factory-antigravity.md", actions["created"])
        self.assertFalse(any("__pycache__" in path or path.endswith((".pyc", ".pyo")) for path in actions["created"]))
        self.assertFalse((self.target / ".opencode").exists())

        manifest = json.loads((self.target / ".factory/install.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["target"], "antigravity")
        self.assertIn(".agents/agents/builder.md", manifest["file_hashes"])

    def test_self_install_is_rejected_before_any_write(self) -> None:
        source = Path(self.temporary.name) / "sw-factory"
        source.mkdir()
        with self.assertRaisesRegex(InstallError, "source directory itself"):
            install(source / ".", source, target="opencode")
        self.assertFalse((source / ".factory").exists())
        self.assertFalse((source / ".opencode").exists())

    def test_preflight_conflict_does_not_partially_install(self) -> None:
        conflict = self.target / ".opencode/agents/factory.md"
        conflict.parent.mkdir(parents=True)
        conflict.write_text("User-owned agent\n", encoding="utf-8")
        with self.assertRaises(InstallError):
            install(self.target, SOURCE_ROOT, target="opencode")
        self.assertEqual(conflict.read_text(encoding="utf-8"), "User-owned agent\n")
        self.assertFalse((self.target / ".factory/config.json").exists())
        self.assertFalse((self.target / ".opencode/commands/factory/new.md").exists())

    def test_upgrade_preserves_config_features_and_project_rules(self) -> None:
        install(self.target, SOURCE_ROOT, target="opencode")
        config = self.target / ".factory/config.json"
        custom_config = '{"dashboard":{"port":9000},"workflow":{"max_repair_rounds":1}}\n'
        config.write_text(custom_config, encoding="utf-8")
        store = FeatureStore(self.target)
        feature = store.create("Keep this feature", "Original request")
        feature_path = self.target / feature["feature_path"]
        feature_path.write_text("Customized plan\n", encoding="utf-8")
        agents = self.target / "AGENTS.md"
        agents.write_text("Host rules\n", encoding="utf-8")
        profiles = self.target / "verification" / "profiles.json"
        profiles.parent.mkdir()
        profiles.write_text("project-owned profiles\n", encoding="utf-8")
        approvals = self.target / ".factory" / "local" / "verification-approvals.json"
        approvals.parent.mkdir()
        approvals.write_text("local trust\n", encoding="utf-8")

        actions = install(self.target, SOURCE_ROOT, upgrade=True)
        self.assertIn(".factory/config.json", actions["preserved"])
        self.assertEqual(config.read_text(encoding="utf-8"), custom_config)
        self.assertEqual(feature_path.read_text(encoding="utf-8"), "Customized plan\n")
        self.assertEqual(store.get(feature["id"])["title"], "Keep this feature")
        self.assertEqual(agents.read_text(encoding="utf-8"), "Host rules\n")
        self.assertEqual(profiles.read_text(encoding="utf-8"), "project-owned profiles\n")
        self.assertEqual(approvals.read_text(encoding="utf-8"), "local trust\n")

    def test_switch_target_round_trip_cleans_obsolete_adapter_and_keeps_unmanaged_files(self) -> None:
        install(self.target, SOURCE_ROOT, target="opencode")
        root_opencode = self.target / "opencode.json"
        root_opencode.write_text('{"agents":{"curator":{}}}\n', encoding="utf-8")

        switched = install(self.target, SOURCE_ROOT, upgrade=True, target="antigravity")
        self.assertTrue(any(path.startswith(".opencode/") for path in switched["removed"]))
        self.assertTrue(any(path.startswith(".agents/") for path in switched["created"]))
        self.assertFalse((self.target / ".opencode").exists())
        self.assertTrue((self.target / ".agents/agents/factory.md").is_file())
        self.assertEqual(json.loads(root_opencode.read_text())["agents"], {"curator": {}})

        back = install(self.target, SOURCE_ROOT, upgrade=True, target="opencode")
        self.assertTrue(any(path.startswith(".agents/") for path in back["removed"]))
        self.assertTrue(any(path.startswith(".opencode/") for path in back["created"]))
        self.assertFalse((self.target / ".agents").exists())
        self.assertTrue((self.target / ".opencode/agents/factory.md").is_file())

    def test_legacy_v1_manifest_upgrades_and_switches_cleanly(self) -> None:
        old_agent = self.target / ".opencode/agents/factory.md"
        old_agent.parent.mkdir(parents=True)
        old_agent.write_text("Old v1 factory agent\n", encoding="utf-8")
        old_config = self.target / ".factory/config.json"
        old_config.parent.mkdir(parents=True)
        old_config.write_text('{"dashboard":{"port":9001}}\n', encoding="utf-8")
        legacy_manifest = {
            "schema_version": 1,
            "factory_version": "0.2.1",
            "updated_at": "2026-12-30T11:47:39Z",
            "files": [".opencode/agents/factory.md", ".factory/config.json"],
        }
        (self.target / ".factory/install.json").write_text(
            json.dumps(legacy_manifest), encoding="utf-8"
        )

        # Without --target, legacy manifest assumes opencode.
        dry = install(self.target, SOURCE_ROOT, upgrade=True, dry_run=True)
        self.assertIn(".opencode/agents/factory.md", dry["updated"])
        self.assertEqual(old_agent.read_text(encoding="utf-8"), "Old v1 factory agent\n")

        # Switching to antigravity removes the old v1 opencode file and starts SHA-256 tracking.
        switched = install(self.target, SOURCE_ROOT, upgrade=True, target="antigravity")
        self.assertIn(".opencode/agents/factory.md", switched["removed"])
        self.assertFalse((self.target / ".opencode").exists())
        self.assertEqual(old_config.read_text(encoding="utf-8"), '{"dashboard":{"port":9001}}\n')
        manifest = json.loads((self.target / ".factory/install.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(manifest["target"], "antigravity")
        self.assertIsInstance(manifest["file_hashes"], dict)
        self.assertIn(".agents/agents/factory.md", manifest["file_hashes"])

    def test_dry_run_does_not_write_or_delete_files(self) -> None:
        dry_new = install(self.target, SOURCE_ROOT, target="antigravity", dry_run=True)
        self.assertIn(".agents/agents/factory.md", dry_new["created"])
        self.assertFalse(self.target.exists())

        install(self.target, SOURCE_ROOT, target="opencode")
        dry_switch = install(self.target, SOURCE_ROOT, upgrade=True, target="antigravity", dry_run=True)
        self.assertTrue(any(path.startswith(".opencode/") for path in dry_switch["removed"]))
        self.assertTrue(any(path.startswith(".agents/") for path in dry_switch["created"]))
        self.assertTrue((self.target / ".opencode/agents/factory.md").is_file())
        self.assertFalse((self.target / ".agents").exists())
        manifest = json.loads((self.target / ".factory/install.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["target"], "opencode")

    def test_sha256_blocks_overwrite_and_removal_of_locally_modified_files_without_force(self) -> None:
        install(self.target, SOURCE_ROOT, target="opencode")
        builder = self.target / ".opencode/agents/builder.md"
        builder.write_text(builder.read_text(encoding="utf-8") + "\n# local edit\n", encoding="utf-8")

        # Upgrade on same target detects local modification.
        with self.assertRaisesRegex(InstallError, "local modifications"):
            install(self.target, SOURCE_ROOT, upgrade=True)
        self.assertIn("# local edit", builder.read_text(encoding="utf-8"))

        # Switching target also refuses to delete the locally modified file.
        with self.assertRaisesRegex(InstallError, "local modifications"):
            install(self.target, SOURCE_ROOT, upgrade=True, target="antigravity")
        self.assertTrue(builder.is_file())
        self.assertFalse((self.target / ".agents").exists())

        # Explicit --force proceeds with the switch.
        actions = install(self.target, SOURCE_ROOT, upgrade=True, target="antigravity", force=True)
        self.assertIn(".opencode/agents/builder.md", actions["removed"])
        self.assertFalse(builder.exists())
        self.assertTrue((self.target / ".agents/agents/builder.md").is_file())

    def test_reinstall_requires_upgrade(self) -> None:
        install(self.target, SOURCE_ROOT, target="opencode")
        with self.assertRaises(InstallError):
            install(self.target, SOURCE_ROOT, target="opencode")

    def test_installed_verification_runner_and_trust_gate_work_outside_cwd(self) -> None:
        install(self.target, SOURCE_ROOT, target="antigravity")
        script = self.target / "verification" / "scripts" / "check.py"
        script.parent.mkdir(parents=True)
        script.write_text("print('installed runner ok')\n", encoding="utf-8")
        (self.target / "verification" / "profiles.json").write_text(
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
        store = FeatureStore(self.target)
        feature = store.create("Installed verification", "Run a trusted profile")
        directory = store.directory_for(feature["id"])
        (directory / "verification.json").write_text(
            json.dumps({"schema_version": 1, "profiles": [{"name": "static", "action": "use"}]}),
            encoding="utf-8",
        )
        store.transition(feature["id"], "awaiting_plan_approval")
        store.approve(feature["id"])
        command = ["python3", str(self.target / ".factory/tools/verify.py"), feature["id"], "static"]

        pending = subprocess.run(command, cwd="/", text=True, capture_output=True, check=False)
        self.assertEqual(pending.returncode, 3, pending.stderr)
        payload = json.loads(pending.stdout)
        self.assertEqual(payload["status"], "trust_required")
        store.request_verification_trust(feature["id"], "static", payload["sha256"])
        store.resolve_verification_trust(feature["id"], "trust")
        completed = subprocess.run(command, cwd="/", text=True, capture_output=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["status"], "passed")
        self.assertIn("local/verification-approvals.json", (self.target / ".factory/.gitignore").read_text())

    def test_builder_can_only_auto_run_the_verification_entrypoint(self) -> None:
        config = json.loads((SOURCE_ROOT / "template/opencode/.opencode/opencode.json").read_text())
        rules = [rule for rule in config["permissions"] if rule["action"] == "shell"]
        builder = (SOURCE_ROOT / "template/opencode/.opencode/agents/builder.md").read_text(encoding="utf-8")
        current = None
        for line in builder.splitlines():
            stripped = line.strip()
            if stripped == "- action: shell":
                current = {"action": "shell"}
            elif current is not None and stripped.startswith("resource: "):
                current["resource"] = stripped.removeprefix("resource: ").strip('"')
            elif current is not None and stripped.startswith("effect: "):
                current["effect"] = stripped.removeprefix("effect: ")
                rules.append(current)
                current = None

        def effect(command: str) -> str:
            result = "allow"
            for rule in rules:
                if fnmatchcase(command, rule["resource"]):
                    result = rule["effect"]
            return result

        self.assertEqual(effect("python3 .factory/tools/verify.py F001 static"), "allow")
        self.assertEqual(effect("git status --short"), "allow")
        self.assertEqual(effect("git diff --check"), "allow")
        self.assertEqual(effect("python3 .factory/tools/factory.py show F001"), "deny")
        self.assertEqual(effect("git push origin main"), "deny")
        for bypass in (
            "python3 -c 'from sw_factory.state import FeatureStore'",
            "/usr/bin/python3 .factory/tools/factory.py show F001",
            "python3 ./.factory/tools/factory.py show F001",
            "bash .factory/tools/factory.py",
        ):
            with self.subTest(bypass=bypass):
                self.assertEqual(effect(bypass), "ask")

    def test_trust_prompt_requires_profile_and_file_context_for_both_targets(self) -> None:
        for base in ("template/opencode/.opencode/agents", "template/antigravity/.agents/agents"):
            factory = (SOURCE_ROOT / base / "factory.md").read_text(encoding="utf-8")
            builder = (SOURCE_ROOT / base / "builder.md").read_text(encoding="utf-8")
            self.assertIn("profile name and description", factory, base)
            self.assertIn("profile_path", factory, base)
            self.assertIn("every hashed script/helper path", factory, base)
            self.assertIn("review those files before trust", factory, base)
            self.assertIn("description, profile_path, files, command, hash, and reason", builder, base)

    def test_only_dedicated_temp_area_has_external_read_write_exemption(self) -> None:
        config = json.loads((SOURCE_ROOT / "template/opencode/.opencode/opencode.json").read_text())
        permissions = config["permissions"]
        temporary_rules = [rule for rule in permissions if rule["resource"] == "/tmp/opencode/*"]
        self.assertEqual(
            {(rule["action"], rule["effect"]) for rule in temporary_rules},
            {("external_directory", "allow"), ("read", "allow"), ("edit", "allow")},
        )
        self.assertFalse(any(rule["resource"] in {"/tmp", "/tmp/*"} for rule in permissions))
        temporary_read = next(rule for rule in temporary_rules if rule["action"] == "read")
        env_deny = next(
            rule
            for rule in permissions
            if rule["action"] == "read" and rule["resource"] == "*.env" and rule["effect"] == "deny"
        )
        self.assertGreater(permissions.index(env_deny), permissions.index(temporary_read))

    def test_all_opencode_and_antigravity_templates_are_valid(self) -> None:
        config = json.loads((SOURCE_ROOT / "template/opencode/.opencode/opencode.json").read_text())
        self.assertEqual(config["default_agent"], "factory")
        for name in ("factory", "planner", "builder", "reviewer"):
            content = (SOURCE_ROOT / f"template/opencode/.opencode/agents/{name}.md").read_text()
            self.assertTrue(content.startswith("---\n"))
            self.assertIn("model: ollama/", content)
            self.assertNotIn("maxSteps:", content)
        for name in ("new", "approve", "verification", "revise", "resume", "status"):
            content = (SOURCE_ROOT / f"template/opencode/.opencode/commands/factory/{name}.md").read_text()
            self.assertIn("agent: factory", content)

        hooks = json.loads((SOURCE_ROOT / "template/antigravity/.agents/hooks.json").read_text())
        self.assertIn("sw-factory-guard", hooks)
        for name in ("factory", "planner", "builder", "reviewer"):
            content = (SOURCE_ROOT / f"template/antigravity/.agents/agents/{name}.md").read_text()
            self.assertTrue(content.startswith("---\n"))
            self.assertIn(f"name: {name}\n", content)
            self.assertRegex(content, r"(?m)^model: (inherit|flash_lite|flash|pro)$")
        rule = (SOURCE_ROOT / "template/antigravity/.agents/rules/factory-antigravity.md").read_text()
        self.assertRegex(rule, r"(?m)^trigger: (always_on|model_decision|glob|manual)$")
        factory_agy = (SOURCE_ROOT / "template/antigravity/.agents/agents/factory.md").read_text()
        self.assertIn("mainAgent: true", factory_agy)
        reviewer_agy = (SOURCE_ROOT / "template/antigravity/.agents/agents/reviewer.md").read_text()
        self.assertNotIn("- edit_file", reviewer_agy)
        self.assertNotIn("- write_file", reviewer_agy)
        self.assertNotIn("- invoke_subagent", reviewer_agy)
        for name in ("new", "approve", "verification", "revise", "resume", "status"):
            skill = (SOURCE_ROOT / f"template/antigravity/.agents/skills/factory-{name}/SKILL.md").read_text()
            self.assertIn(f"name: factory-{name}\n", skill)
            self.assertIn("description:", skill)

    def test_antigravity_guard_hook_blocks_unsafe_actions(self) -> None:
        hook = SOURCE_ROOT / "template/antigravity/.agents/hooks/factory_guard.py"

        def check(tool_name: str, args: dict) -> dict:
            payload = {
                "cwd": str(self.target),
                "workspacePaths": [str(self.target)],
                "toolCall": {"name": tool_name, "args": args},
            }
            result = subprocess.run(
                [sys.executable, str(hook)],
                input=json.dumps(payload),
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        self.assertEqual(check("run_command", {"CommandLine": "git push origin main"})["decision"], "deny")
        self.assertEqual(check("run_command", {"CommandLine": "sudo ls"})["decision"], "deny")
        self.assertEqual(check("run_command", {"CommandLine": "rm -rf /tmp/foo"})["decision"], "deny")
        self.assertEqual(check("run_command", {"CommandLine": "git status && git diff"})["decision"], "allow")
        self.assertEqual(check("read_file", {"Path": str(self.target / ".env")})["decision"], "deny")
        self.assertEqual(check("read_file", {"Path": str(self.target / ".env.example")})["decision"], "allow")
        for protected in (
            ".factory/install.json",
            ".factory/local/verification-approvals.json",
            ".factory/tools/verify.py",
            ".factory/features/F001-demo/state.json",
            ".factory/features/F001-demo/events.jsonl",
        ):
            with self.subTest(protected=protected):
                self.assertEqual(
                    check("edit_file", {"Path": str(self.target / protected)})["decision"], "deny"
                )
        self.assertEqual(
            check("edit_file", {"Path": str(self.target / ".factory/features/F001-demo/report.md")})["decision"],
            "allow",
        )

    def test_model_references_agree_across_agents_config_and_readme(self) -> None:
        def opencode_model(name: str) -> str:
            content = (SOURCE_ROOT / f"template/opencode/.opencode/agents/{name}.md").read_text(encoding="utf-8")
            match = re.search(r"^model: (ollama/\S+)$", content, re.MULTILINE)
            self.assertIsNotNone(match, name)
            return match.group(1)

        def antigravity_model(name: str) -> str:
            content = (SOURCE_ROOT / f"template/antigravity/.agents/agents/{name}.md").read_text(encoding="utf-8")
            match = re.search(r"^model: (inherit|flash_lite|flash|pro)$", content, re.MULTILINE)
            self.assertIsNotNone(match, name)
            return match.group(1)

        readme = (SOURCE_ROOT / "README.md").read_text(encoding="utf-8")
        for name in ("factory", "planner", "builder", "reviewer"):
            self.assertRegex(
                readme,
                rf"(?m)^\| `{name}` \| `{re.escape(opencode_model(name))}` \| `{re.escape(antigravity_model(name))}` \|",
                name,
            )
        config = json.loads((SOURCE_ROOT / "template/opencode/.opencode/opencode.json").read_text())
        self.assertEqual(config["default_agent"], "factory")
        self.assertEqual(config["model"], opencode_model("factory").split("#")[0])


if __name__ == "__main__":
    unittest.main()
