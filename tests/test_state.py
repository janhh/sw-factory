from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from sw_factory.state import FeatureStore, StateError


class FeatureStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = FeatureStore(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def create(self, title: str = "Add CSV export") -> dict:
        return self.store.create(title, "Legg til eksport som CSV")

    def reach_review(self, feature_id: str) -> None:
        self.store.transition(feature_id, "awaiting_plan_approval")
        self.store.approve(feature_id)
        self.store.transition(feature_id, "verifying", test_summary="unittest: 3 passed")
        self.store.transition(feature_id, "reviewing")

    def test_full_workflow_and_artifacts(self) -> None:
        created = self.create()
        feature_id = created["id"]
        self.assertEqual(feature_id, "F001")
        self.assertEqual(created["status"], "planning")
        self.reach_review(feature_id)
        self.store.transition(
            feature_id, "awaiting_final_approval", review_summary="PASS: criteria covered"
        )
        done = self.store.approve(feature_id, "Looks good")

        self.assertEqual(done["status"], "done")
        self.assertIsNone(done["current_role"])
        self.assertEqual(done["test_summary"], "unittest: 3 passed")
        artifacts = self.store.artifacts(feature_id)
        self.assertIn("Legg til eksport som CSV", artifacts["feature"])
        self.assertIn("Plan approved.", artifacts["report"])
        self.assertIn("Final delivery approved. Looks good", artifacts["report"])
        self.assertEqual(self.store.snapshot()["features"][0]["id"], feature_id)

    def test_plan_and_final_revisions_return_to_the_right_role(self) -> None:
        feature_id = self.create()["id"]
        self.store.transition(feature_id, "awaiting_plan_approval")
        plan_revision = self.store.revise(feature_id, "Reduce scope")
        self.assertEqual(plan_revision["status"], "planning")
        self.assertEqual(plan_revision["current_role"], "planner")
        self.assertEqual(plan_revision["last_feedback"], "Reduce scope")

        self.store.transition(feature_id, "awaiting_plan_approval")
        self.store.approve(feature_id)
        self.store.transition(feature_id, "verifying", test_summary="No automated tests; syntax checked")
        self.store.transition(feature_id, "reviewing")
        self.store.transition(feature_id, "awaiting_final_approval", review_summary="PASS")
        final_revision = self.store.revise(feature_id, "Handle empty input")
        self.assertEqual(final_revision["status"], "implementing")
        self.assertEqual(final_revision["current_role"], "builder")
        self.assertEqual(final_revision["revision_count"], 2)
        self.assertEqual(final_revision["repair_count"], 0)

    def test_invalid_transition_and_empty_feedback_fail(self) -> None:
        feature_id = self.create()["id"]
        with self.assertRaises(StateError):
            self.store.transition(feature_id, "done")
        with self.assertRaises(StateError):
            self.store.revise(feature_id, "Cannot revise while planning")
        with self.assertRaises(StateError):
            self.store.approve(feature_id)
        self.assertEqual(self.store.get(feature_id)["status"], "planning")

    def test_two_repairs_are_allowed_before_blocking(self) -> None:
        feature_id = self.create()["id"]
        self.reach_review(feature_id)
        first = self.store.repair(feature_id, "Fix first finding", "FAIL: first")
        self.assertEqual(first["repair_count"], 1)
        self.assertEqual(first["status"], "implementing")
        self.store.transition(feature_id, "verifying", test_summary="Tests pass")
        self.store.transition(feature_id, "reviewing")
        second = self.store.repair(feature_id, "Fix second finding")
        self.assertEqual(second["repair_count"], 2)
        self.store.transition(feature_id, "verifying", test_summary="Tests pass")
        self.store.transition(feature_id, "reviewing")
        blocked = self.store.repair(feature_id, "A third finding remains", "FAIL: third")
        self.assertEqual(blocked["status"], "blocked")
        self.assertIn("Repair limit reached (2)", blocked["blocker"])
        self.assertEqual(blocked["review_summary"], "FAIL: third")

    def test_block_and_resume_preserve_waiting_gate(self) -> None:
        feature_id = self.create()["id"]
        self.store.transition(feature_id, "awaiting_plan_approval")
        blocked = self.store.block(feature_id, "Need product decision")
        self.assertEqual(blocked["resume_status"], "awaiting_plan_approval")
        resumed = self.store.resume(feature_id)
        self.assertEqual(resumed["status"], "awaiting_plan_approval")
        self.assertIsNone(resumed["current_role"])
        self.assertIsNone(resumed["blocker"])

    def test_ids_increment_and_snapshot_reports_bad_json(self) -> None:
        first = self.create()
        second = self.create("Add search")
        self.assertEqual(second["id"], "F002")
        state_path = self.root / first["feature_path"]
        state_path = state_path.with_name("state.json")
        state_path.write_text("not json", encoding="utf-8")
        snapshot = self.store.snapshot()
        self.assertEqual([item["id"] for item in snapshot["features"]], ["F002"])
        self.assertEqual(len(snapshot["errors"]), 1)
        with self.assertRaises(StateError):
            self.store.get(first["id"])

    def test_events_are_json_lines(self) -> None:
        state = self.create()
        self.store.transition(state["id"], "awaiting_plan_approval")
        directory = self.store.directory_for(state["id"])
        events = [json.loads(line) for line in (directory / "events.jsonl").read_text().splitlines()]
        self.assertEqual([event["event"] for event in events], ["created", "transition"])
        self.assertEqual(events[-1]["to"], "awaiting_plan_approval")


if __name__ == "__main__":
    unittest.main()
