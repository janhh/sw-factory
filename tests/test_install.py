from __future__ import annotations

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

    def test_install_preserves_project_files_and_installed_cli_works_outside_cwd(self) -> None:
        self.target.mkdir()
        agents = self.target / "AGENTS.md"
        agents.write_text("Existing project rules\n", encoding="utf-8")
        opencode = self.target / "opencode.json"
        opencode.write_text('{"agents":{"existing":{}}}\n', encoding="utf-8")

        actions = install(self.target, SOURCE_ROOT)
        self.assertIn(".opencode/agents/factory.md", actions["created"])
        self.assertEqual(agents.read_text(encoding="utf-8"), "Existing project rules\n")
        self.assertEqual(json.loads(opencode.read_text())["agents"], {"existing": {}})
        self.assertTrue((self.target / ".factory/tools/sw_factory/static/index.html").is_file())
        self.assertTrue((self.target / ".factory/tools/verify.py").is_file())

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

    def test_self_install_is_rejected_before_any_write(self) -> None:
        source = Path(self.temporary.name) / "sw-factory"
        source.mkdir()
        with self.assertRaisesRegex(InstallError, "source directory itself"):
            install(source / ".", source)
        self.assertFalse((source / ".factory").exists())
        self.assertFalse((source / ".opencode").exists())

    def test_preflight_conflict_does_not_partially_install(self) -> None:
        conflict = self.target / ".opencode/agents/factory.md"
        conflict.parent.mkdir(parents=True)
        conflict.write_text("User-owned agent\n", encoding="utf-8")
        with self.assertRaises(InstallError):
            install(self.target, SOURCE_ROOT)
        self.assertEqual(conflict.read_text(encoding="utf-8"), "User-owned agent\n")
        self.assertFalse((self.target / ".factory/config.json").exists())
        self.assertFalse((self.target / ".opencode/commands/factory/new.md").exists())

    def test_upgrade_preserves_config_features_and_project_rules(self) -> None:
        install(self.target, SOURCE_ROOT)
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

    def test_reinstall_requires_upgrade(self) -> None:
        install(self.target, SOURCE_ROOT)
        with self.assertRaises(InstallError):
            install(self.target, SOURCE_ROOT)

    def test_installed_verification_runner_and_trust_gate_work_outside_cwd(self) -> None:
        install(self.target, SOURCE_ROOT)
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
        config = json.loads((SOURCE_ROOT / "template/.opencode/opencode.json").read_text())
        rules = [rule for rule in config["permissions"] if rule["action"] == "shell"]
        builder = (SOURCE_ROOT / "template/.opencode/agents/builder.md").read_text(encoding="utf-8")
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
            result = "allow"  # OpenCode's base policy; ordered project and agent rules refine it.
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

    def test_trust_prompt_requires_profile_and_file_context(self) -> None:
        factory = (SOURCE_ROOT / "template/.opencode/agents/factory.md").read_text(encoding="utf-8")
        builder = (SOURCE_ROOT / "template/.opencode/agents/builder.md").read_text(encoding="utf-8")
        self.assertIn("profile name and description", factory)
        self.assertIn("profile_path", factory)
        self.assertIn("every hashed script/helper path", factory)
        self.assertIn("review those files before trust", factory)
        self.assertIn("description, profile_path, files, command, hash, and reason", builder)

    def test_only_dedicated_temp_area_has_external_read_write_exemption(self) -> None:
        config = json.loads((SOURCE_ROOT / "template/.opencode/opencode.json").read_text())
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

    def test_all_templates_have_content_and_config_is_json(self) -> None:
        config = json.loads((SOURCE_ROOT / "template/.opencode/opencode.json").read_text())
        self.assertEqual(config["default_agent"], "factory")
        for name in ("factory", "planner", "builder", "reviewer"):
            content = (SOURCE_ROOT / f"template/.opencode/agents/{name}.md").read_text()
            self.assertTrue(content.startswith("---\n"))
            self.assertIn("model: ollama/", content)
            self.assertNotIn("maxSteps:", content)
        for name in ("new", "approve", "verification", "revise", "resume", "status"):
            content = (SOURCE_ROOT / f"template/.opencode/commands/factory/{name}.md").read_text()
            self.assertIn("agent: factory", content)

    def test_model_references_agree_across_agents_config_and_readme(self) -> None:
        def agent_model(name: str) -> str:
            content = (SOURCE_ROOT / f"template/.opencode/agents/{name}.md").read_text(encoding="utf-8")
            match = re.search(r"^model: (ollama/\S+)$", content, re.MULTILINE)
            self.assertIsNotNone(match, name)
            return match.group(1)

        readme = (SOURCE_ROOT / "README.md").read_text(encoding="utf-8")
        for name in ("factory", "planner", "builder", "reviewer"):
            self.assertRegex(readme, rf"(?m)^\| `{name}` \| `{re.escape(agent_model(name))}` \|", name)
        config = json.loads((SOURCE_ROOT / "template/.opencode/opencode.json").read_text())
        # The root model cannot carry a variant, so it follows the default primary agent's model without one.
        self.assertEqual(config["default_agent"], "factory")
        self.assertEqual(config["model"], agent_model("factory").split("#")[0])


if __name__ == "__main__":
    unittest.main()
