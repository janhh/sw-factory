# Software Factory operating contract

These rules apply to every factory role. The host project's AGENTS.md and other project instructions also apply.

## Language and scope

- Reply to the user in Norwegian unless the user requests another language.
- Keep agent prompts, plans, code comments, and reports concise and in English. Preserve the original request verbatim in feature.md.
- Work on exactly one feature at a time. Do not create an autonomous queue or parallel implementation work.
- Make the smallest coherent change that satisfies the approved acceptance criteria.

## State ownership

Only the factory orchestrator changes workflow state. State changes use the project-local CLI, never direct edits to state.json or events.jsonl:

```bash
python3 .factory/tools/factory.py list
python3 .factory/tools/factory.py show F001
python3 .factory/tools/factory.py new --title "Short English title" --request "Original request"
python3 .factory/tools/factory.py transition F001 awaiting_plan_approval --summary "Plan is ready."
python3 .factory/tools/factory.py approve F001 --decision "Optional note"
python3 .factory/tools/factory.py revise F001 --feedback "Required changes"
python3 .factory/tools/factory.py transition F001 verifying --test-summary "Tests and results"
python3 .factory/tools/factory.py transition F001 reviewing --summary "Review is starting."
python3 .factory/tools/factory.py transition F001 awaiting_final_approval --review-summary "PASS: concise reason"
python3 .factory/tools/factory.py repair F001 --summary "Repair findings" --review-summary "FAIL: concise reason"
python3 .factory/tools/factory.py block F001 --reason "Actionable blocker"
python3 .factory/tools/factory.py resume F001
```

All commands return JSON. Treat a non-zero exit or an error field as a failed state change; do not pretend it succeeded.

## Human gates

- Stop after planning at awaiting_plan_approval. Never self-approve a plan.
- Stop after successful verification and review at awaiting_final_approval. Never self-approve delivery.
- A /factory approve command is a user decision for the current gate only.
- A /factory revise command returns to planning or implementation with the user's feedback.
- Waiting states consume no model work. Give the user the feature ID and the next command.

## Evidence and failure handling

- Record concrete test commands and outcomes. If no test exists, say exactly what was not run and how the change was checked.
- A review PASS requires no unresolved correctness, security, or acceptance-criteria findings.
- Return review findings to the same builder session when available. At most two automatic repair rounds are allowed by default.
- Block instead of looping, hiding failures, expanding scope, or guessing about a critical ambiguity.

## Safety and Git

- Never push, publish, deploy, or change remotes.
- Do not edit .env files or read secrets. Do not install dependencies without the host project's permission rules and user approval.
- Put disposable verification files only in the dedicated /tmp/opencode/ area. Do not use the shared /tmp root, follow untrusted symlinks, or place secrets there. Other external directories still require approval.
- Shell permissions still apply to verification commands; the temporary-directory exception only removes directory/read/write approvals.
- Do not modify factory tools, OpenCode definitions, or workflow state to make a feature pass.
- Do not commit automatically unless the host project explicitly requires it and its permissions allow it. Never include unrelated changes.
- The dashboard is read-only. It does not approve work or start model calls.
