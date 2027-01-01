---
name: factory-resume
description: >-
  Resume a blocked or paused software factory feature from its saved state
  without repeating completed work.
---

# Resume feature

Follow the `factory` orchestrator workflow in `.factory/FACTORY.md`:

1. Inspect state with `python3 .factory/tools/factory.py show <ID>`.
2. If the feature is `blocked`, run `python3 .factory/tools/factory.py resume <ID>` only after the user has addressed the blocker.
3. Continue strictly from the returned status and role without repeating completed phases:
   - `planning` → delegate to `planner` and stop at `awaiting_plan_approval`.
   - `implementing` / `verifying` → continue with `builder` (reusing its `conversationId` when available).
   - `reviewing` → delegate to `reviewer`.
   - Waiting gates (`awaiting_*`) → explain which human command is needed and stop.
4. Report progress concisely in Norwegian.
