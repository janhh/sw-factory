---
name: factory-status
description: >-
  Report software factory feature status without launching subagents or
  consuming extra workflow work.
---

# Show factory status

1. Run `python3 .factory/tools/factory.py list` (or `python3 .factory/tools/factory.py show <ID>` when a specific feature ID is given).
2. Summarize feature IDs, titles, statuses, active roles, and next human commands concisely in Norwegian.
3. Do not launch subagents or modify any state.
4. Mention `python3 .factory/tools/factory.py dashboard` if a live read-only overview would help.
