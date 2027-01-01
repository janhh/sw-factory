# Software Factory operating contract

These rules apply to every factory role across both OpenCode and Antigravity adapters. The host project's `AGENTS.md` and other project instructions also apply.

## Language and scope

- Reply to the user in Norwegian unless the user requests another language.
- Keep agent prompts, plans, code comments, and reports concise and in English. Preserve the original request verbatim in `feature.md`.
- Work on exactly one feature at a time. Do not create an autonomous queue or parallel implementation work.
- Make the smallest coherent change that satisfies the approved acceptance criteria.

## State ownership

Only the factory orchestrator changes workflow state. State changes use the project-local CLI, never direct edits to `state.json` or `events.jsonl`:

```bash
python3 .factory/tools/factory.py list
python3 .factory/tools/factory.py show F001
python3 .factory/tools/factory.py new --title "Short English title" --request "Original request"
python3 .factory/tools/factory.py transition F001 awaiting_plan_approval --summary "Plan is ready."
python3 .factory/tools/factory.py approve F001 --decision "Optional note"
python3 .factory/tools/factory.py revise F001 --feedback "Required changes"
python3 .factory/tools/verify.py F001 static
python3 .factory/tools/factory.py verification-request F001 static --hash "exact-runner-hash"
python3 .factory/tools/factory.py verification-resolve F001 trust
python3 .factory/tools/factory.py transition F001 verifying --test-summary "Tests and results"
python3 .factory/tools/factory.py transition F001 reviewing --summary "Review is starting."
python3 .factory/tools/factory.py transition F001 awaiting_final_approval --review-summary "PASS: concise reason"
python3 .factory/tools/factory.py repair F001 --summary "Repair findings" --review-summary "FAIL: concise reason"
python3 .factory/tools/factory.py block F001 --reason "Actionable blocker"
python3 .factory/tools/factory.py resume F001
```

All commands return JSON. Treat a non-zero exit or an error field as a failed state change; do not pretend it succeeded.

## Human gates

- Stop after planning at `awaiting_plan_approval`. Never self-approve a plan.
- Stop after successful verification and review at `awaiting_final_approval`. Never self-approve delivery.
- Stop at `awaiting_verification_trust` when a new or changed profile hash requires a human decision. Never self-approve profile trust.
- A verification trust request must show the profile description, `verification/profiles.json`, every hashed script/helper path, exact command, reason, and full hash. Ask the user to review those files before `trust`.
- An approve command (`/factory approve <id>` in OpenCode, `/factory-approve <id>` in Antigravity) is a user decision for the current plan or delivery gate only.
- A verification decision command (`/factory verification <id> <trust|guarded|block>` in OpenCode, `/factory-verification <id> <trust|guarded|block>` in Antigravity) applies only to the pending profile and hash. `trust` resumes the runner; `guarded` uses direct commands with normal approvals; `block` stops work.
- A revise command (`/factory revise <id> <feedback>` in OpenCode, `/factory-revise <id> <feedback>` in Antigravity) returns to planning or implementation with the user's feedback.
- Waiting states consume no model work. Give the user the feature ID and the next command for the active adapter.

## Evidence and failure handling

- Record concrete test commands and outcomes. For runner profiles, record the profile, exact hash, and actual `passed`, `failed`, `timeout`, or `error` outcome. `trust_required`, `trust_rejected`, and `not_in_plan` are policy outcomes, not test failures.
- Planner owns `feature.md` and `verification.json`. Plan approval authorizes the listed profile scope, not trust in future script content. Builder alone uses `verify.py`; factory alone records trust decisions through the state CLI.
- A review PASS requires no unresolved correctness, security, or acceptance-criteria findings.
- Return review findings to the same builder session/conversation when available. At most two automatic repair rounds are allowed by default.
- Block instead of looping, hiding failures, expanding scope, or guessing about a critical ambiguity.

## Safety and Git

- Never push, publish, deploy, or change remotes.
- Do not edit `.env` files or read secrets. Do not install dependencies without the host project's permission rules and user approval.
- Put disposable verification files only in the active adapter's dedicated temporary directory (`/tmp/opencode/` for OpenCode, `/tmp/sw-factory/` for Antigravity) or the host project's explicitly designated temp path. Do not use the shared `/tmp` root, follow untrusted symlinks, or place secrets there.
- Adapter shell and tool permissions still apply to direct verification commands. The verifier does not allow arbitrary commands or profile arguments.
- The local verification runner is not a sandbox. A trusted script has the current user's process and filesystem authority. Hash approval detects content changes; it does not make unsafe code safe.
- Do not modify factory tools, agent/skill definitions (`.opencode/` or `.agents/`), workflow state, `.factory/install.json`, or local verification trust records to make a feature pass.
- Do not commit automatically unless the host project explicitly requires it and its permissions allow it. Never include unrelated changes.
- The dashboard is read-only. It does not approve work or start model calls.
