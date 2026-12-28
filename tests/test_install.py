from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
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

        actions = install(self.target, SOURCE_ROOT, upgrade=True)
        self.assertIn(".factory/config.json", actions["preserved"])
        self.assertEqual(config.read_text(encoding="utf-8"), custom_config)
        self.assertEqual(feature_path.read_text(encoding="utf-8"), "Customized plan\n")
        self.assertEqual(store.get(feature["id"])["title"], "Keep this feature")
        self.assertEqual(agents.read_text(encoding="utf-8"), "Host rules\n")

    def test_reinstall_requires_upgrade(self) -> None:
        install(self.target, SOURCE_ROOT)
        with self.assertRaises(InstallError):
            install(self.target, SOURCE_ROOT)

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
        for name in ("new", "approve", "revise", "resume", "status"):
            content = (SOURCE_ROOT / f"template/.opencode/commands/factory/{name}.md").read_text()
            self.assertIn("agent: factory", content)


if __name__ == "__main__":
    unittest.main()
