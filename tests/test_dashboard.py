from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sw_factory.dashboard import DashboardServer
from sw_factory.state import FeatureStore


class DashboardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.store = FeatureStore(Path(self.temporary.name))
        self.feature = self.store.create("Dashboard feature", "Show status")
        self.server = DashboardServer(("127.0.0.1", 0), self.store)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.temporary.cleanup()

    def get_json(self, path: str) -> dict:
        with urllib.request.urlopen(self.base + path, timeout=5) as response:
            self.assertEqual(response.status, 200)
            return json.load(response)

    def test_health_snapshot_static_files_and_artifacts(self) -> None:
        self.assertTrue(self.get_json("/api/health")["ok"])
        snapshot = self.get_json("/api/features")
        self.assertEqual(snapshot["target"], "opencode")
        self.assertEqual(snapshot["features"][0]["title"], "Dashboard feature")
        self.assertEqual(snapshot["errors"], [])

        manifest_path = Path(self.temporary.name) / ".factory/install.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps({"target": "antigravity", "files": []}), encoding="utf-8")
        self.assertEqual(self.get_json("/api/features")["target"], "antigravity")
        artifacts = self.get_json("/api/features/F001/artifacts")
        self.assertIn("Show status", artifacts["feature"])
        self.assertIn("Delivery report", artifacts["report"])
        with urllib.request.urlopen(self.base + "/", timeout=5) as response:
            page = response.read().decode("utf-8")
            self.assertIn("Software Factory", page)
            self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])

    def test_mutations_and_unknown_routes_are_rejected(self) -> None:
        request = urllib.request.Request(self.base + "/api/features", method="POST", data=b"{}")
        with self.assertRaises(urllib.error.HTTPError) as context:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(context.exception.code, 405)
        self.assertEqual(context.exception.headers["Allow"], "GET")
        with self.assertRaises(urllib.error.HTTPError) as context:
            urllib.request.urlopen(self.base + "/api/features/F001/artifacts/..", timeout=5)
        self.assertEqual(context.exception.code, 404)
        self.assertEqual(self.store.get("F001")["status"], "planning")

    def test_verification_trust_is_a_needs_you_gate_with_separate_commands(self) -> None:
        source_root = Path(__file__).resolve().parents[1]
        script = (source_root / "sw_factory/static/dashboard.js").read_text(encoding="utf-8")
        page = (source_root / "sw_factory/static/index.html").read_text(encoding="utf-8")
        self.assertIn('awaiting_verification_trust: "Verifisering venter på tillit"', script)
        self.assertIn('`/factory verification ${id} trust`', script)
        self.assertIn('`/factory verification ${id} guarded`', script)
        self.assertIn('`/factory-verification ${id} trust`', script)
        self.assertIn('`/factory-verification ${id} guarded`', script)
        self.assertIn('groups.needs.includes(feature.status)', script)
        self.assertIn("pendingVerification.profile_path", script)
        self.assertIn("Hashede script- og helper-filer:", script)
        self.assertIn("...files.map((file)", script)
        self.assertIn("detail-verification-profile", page)
        self.assertIn("detail-verification-context", page)
        self.assertIn('id="approval-heading"', page)

    def read_event(self, response) -> tuple[str | None, dict]:
        event_name = None
        for _ in range(20):
            line = response.fp.readline().decode("utf-8").strip()
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            if line.startswith("data:"):
                return event_name, json.loads(line.split(":", 1)[1].strip())
        self.fail("SSE event did not arrive")

    def open_events(self) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        connection.request("GET", "/api/events")
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertTrue(response.headers["Content-Type"].startswith("text/event-stream"))
        return connection, response

    def test_event_stream_sends_an_initial_snapshot(self) -> None:
        connection, response = self.open_events()
        event_name, payload = self.read_event(response)
        connection.close()
        self.assertEqual(event_name, "features")
        self.assertEqual(payload["features"][0]["id"], "F001")

    def test_open_event_stream_receives_a_real_state_update(self) -> None:
        connection, response = self.open_events()
        _, initial = self.read_event(response)
        self.assertEqual(initial["features"][0]["status"], "planning")
        self.store.transition("F001", "awaiting_plan_approval", summary="Plan ready")
        _, updated = self.read_event(response)
        connection.close()
        self.assertEqual(updated["features"][0]["status"], "awaiting_plan_approval")
        self.assertEqual(updated["features"][0]["summary"], "Plan ready")


if __name__ == "__main__":
    unittest.main()
