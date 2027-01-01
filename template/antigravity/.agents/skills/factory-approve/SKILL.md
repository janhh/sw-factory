---
name: factory-approve
description: >-
  Approve the current human gate (plan approval or final delivery approval)
  for a software factory feature. Never use this for verification trust gates.
---

# Approve current human gate

Follow the `factory` orchestrator workflow in `.factory/FACTORY.md`:

1. Run `python3 .factory/tools/factory.py approve <ID> --decision "<optional note>"` and inspect the returned JSON state.
2. If the returned status is `implementing`, execute the delivery workflow:
   - Delegate to the `builder` subagent (saving its `conversationId` for reuse via `send_message`).
   - Stop at `awaiting_verification_trust` if `builder` reports `trust_required`.
   - Record concise evidence in `report.md`, transition `implementing` → `verifying` → `reviewing`.
   - Delegate to the read-only `reviewer` subagent.
   - Record the review outcome; on `PASS`, transition to `awaiting_final_approval` and stop. On `FAIL`, call `repair` and send only the findings to the existing `builder` conversation.
3. If the returned status is `done`, stop with a concise Norwegian completion summary. Do not start additional work.
