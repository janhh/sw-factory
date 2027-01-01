---
name: factory-verification
description: >-
  Record the user's explicit trust, guarded, or block decision for a pending
  verification profile hash on a software factory feature.
---

# Resolve verification trust gate

Apply only the user's explicit decision (`trust`, `guarded`, or `block`) to the pending profile and hash of the named feature:

1. Inspect state with `python3 .factory/tools/factory.py show <ID>` and verify `status` is `awaiting_verification_trust`.
2. Run `python3 .factory/tools/factory.py verification-resolve <ID> <trust|guarded|block>` and inspect the returned state.
3. For `trust` or `guarded`, send the decision to the existing `builder` subagent conversation via `send_message` (otherwise invoke `builder`) and continue the delivery workflow. `trust` reruns `verify.py`; `guarded` uses direct commands with normal approvals.
4. For `block`, stop without launching any model work and summarize the blocker briefly in Norwegian.

Never apply a trust decision to a different profile or hash, and never self-approve without the user's explicit command.
