---
description: Antigravity-specific adapter rules for the local software factory
---

# Software Factory – Antigravity Adapter

These notes complement `.factory/FACTORY.md` and the host project's `AGENTS.md`:

- Launch the orchestrator session with `agy --agent factory` (or select `factory` via `/agents`).
- Use the factory skills (`/factory-new`, `/factory-approve`, `/factory-revise`, `/factory-verification`, `/factory-resume`, `/factory-status`) for workflow gates.
- Default agent models use free-tier compatible Gemini Helium tiers (`gemini-helium-high` for `planner`; `gemini-helium-low` for `factory`, `builder`, and `reviewer`).
- Reuse the `builder` subagent's `conversationId` via `send_message` for repair rounds, delivery revisions, and verification-trust continuations to avoid re-reading context.
- Put disposable verification files in `/tmp/sw-factory/` (or the host project's designated temp directory). Do not place secrets in temporary files or follow untrusted symlinks.
- `.agents/hooks/factory_guard.py` blocks dangerous shell commands (`git push`, `sudo`, `rm -rf`), `.env` reads/writes (except `.env.example`), and direct edits to factory runtime state, local verification trust, installed tools, and `.factory/install.json`. Always use `python3 .factory/tools/factory.py` for workflow transitions.
