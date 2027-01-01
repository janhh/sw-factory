---
name: factory-revise
description: >-
  Request changes to a software factory feature at its current human gate
  (plan, verification trust, or final delivery review).
---

# Revise feature at current gate

Follow the `factory` orchestrator workflow in `.factory/FACTORY.md`:

1. Run `python3 .factory/tools/factory.py revise <ID> --feedback "<user feedback>"` and inspect the returned JSON state.
2. If the returned status is `planning` (plan or verification-gate revision), delegate the feedback to the `planner` subagent, then return to `awaiting_plan_approval` and stop.
3. If the returned status is `implementing` (final delivery revision), send the feedback to the existing `builder` subagent conversation via `send_message` when available (otherwise invoke `builder`), then repeat verification and review.
4. Reply concisely in Norwegian with the feature ID, updated status, and next command.
