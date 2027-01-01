---
name: factory-new
description: >-
  Plan one new software factory feature and stop at plan approval without
  implementing production code. Use when the user starts a new feature in a
  sw-factory-managed project.
---

# Start new feature

Follow the `factory` orchestrator workflow in `.factory/FACTORY.md`:

1. Run `python3 .factory/tools/factory.py list`. If another feature is active, ask whether to resume it or leave it paused; do not start parallel work.
2. Create one feature with a short English title and the user's original request preserved verbatim:
   `python3 .factory/tools/factory.py new --title "<short title>" --request "<verbatim request>"`
3. Delegate planning to the `planner` subagent (`invoke_subagent`) with the feature ID, `feature.md` path, and original request. Do not implement production code yet.
4. When planning is actionable, transition to `awaiting_plan_approval`:
   `python3 .factory/tools/factory.py transition <ID> awaiting_plan_approval --summary "<short summary>"`
   Otherwise block with the exact open question or missing information.
5. Stop and respond briefly in Norwegian with the feature ID, plan summary, and next commands (`/factory-approve <ID>` or `/factory-revise <ID> <feedback>`).
