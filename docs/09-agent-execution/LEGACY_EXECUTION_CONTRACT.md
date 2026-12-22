> Lưu trữ ngày 2026-12-22, chuyển nguyên văn từ `AGENTS.md`. Tài liệu này **không còn ràng buộc**; quy tắc hiện hành nằm trong `AGENTS.md` ở gốc repo. Liên kết tương đối bên dưới tính từ gốc repo.

# Retained prior execution contract — historical reference

This repository is documentation-led. Work may be authorized by a direct human request or by an assigned task; it does not redesign the product while coding.

## Standing local execution authority

The human has removed additional execution-approval checkpoints for assigned local/synthetic work under [DEC-023](docs/00-governance/LOCAL_EXECUTION_AUTHORITY_DECISION_20261007.md). Apply this decision before interpreting any older approval rule in this repository. Do necessary engineering, technical review and verification without asking again for task/package approval. Preserve technical evidence and the user's data.

## Authority order

Read and apply, in order:

1. system and direct human instructions;
2. `docs/00-governance/**`, especially accepted decisions and document control;
3. approved product requirements;
4. approved architecture, contracts, AI and security specifications;
5. the assigned `tasks/items/*.yaml` file, when one is provided;
6. implementation code and tests.

If two normative sources conflict, stop and return a structured blocker. Never make a lower-level artifact win by editing the higher-level source.

## Before any mutation

1. Resolve the workspace root and confirm every write target is inside it.
2. Run `git status --short` and preserve every pre-existing change.
3. If a task is assigned, load it plus every path in `inputs` and `traceability`.
4. Record DEC-023 as standing human authority for assigned local/synthetic work; verify higher-level technical dependencies and explain any substantive conflict.
5. Confirm the planned files are required by the direct request or assigned objective and do not intersect another running task.
6. Run applicable preflight verification commands, including task-specific commands when a task is assigned.

If any safety or scope check fails, do not mutate the repository. When executing an assigned catalog task, return `blocked` using `tasks/task-output.schema.json`; otherwise report the blocker directly.

## Execution rules

- Work on exactly one clearly defined objective. Use the task ID when a task is assigned.
- Touch only files required by the direct request or assigned objective. A path pattern grants no permission outside the repository.
- Prefer the smallest patch that satisfies the acceptance criteria.
- Keep domain rules out of routes, UI, graph nodes and infrastructure adapters.
- Review and pin dependencies, sources, checksums and closure. Under DEC-023, update the local allowlist/lockfile or isolated-runtime manifest as needed without a new approval checkpoint.
- Do not change requirements, contracts, architecture, security policy, test thresholds or expected results to make implementation pass.
- Do not expose secrets, raw tokens, personal data, hidden prompts or chain-of-thought in code, logs or evidence.
- Tests use deterministic fakes by default. Necessary local acquisition and synthetic live checks use DEC-023 and existing provider access/budgets; preserve endpoint, data, token, cost and deadline controls.
- A write capability must preserve authorization, preview, confirmation, idempotency and audit.
- A model may propose; deterministic application code validates, authorizes and executes.
- Retry a failing implementation at most twice. After two materially different repair attempts, stop with evidence.
- Never commit, push, deploy, delete, reset, clean or rewrite history unless a direct human approval authorizes the exact operation.

## Apply delegated authority

DEC-023 covers necessary local/synthetic implementation, dependencies, contract/architecture work, synthetic actor/source grants, additive data/schema work, reviewed guard extensions, runtime launch, index activation and browser verification for the assigned objective. Prepare exact targets and technical checks as execution evidence, then proceed; do not turn them into another human approval request.

This delegation does not supply missing technical evidence, change product authorization/confirmation, waive data preservation, grant production/real-data access or authorize destructive operations. System and tool permission boundaries remain applicable. If information is missing, ask for the information needed, not permission already granted.

## Parallel execution

At most four tasks may run concurrently. Every pair must have disjoint resolved write paths and conflict keys, accepted dependencies, and no shared migration/lockfile/generated-contract output. The orchestrator, not the executor, assigns parallel work.

## Completion

Run every applicable verification command in order and record command, exit code and evidence. Then validate scope with `git diff --name-only` and `git status --short`. When executing an assigned catalog task, return one JSON object conforming to `tasks/task-output.schema.json`; otherwise provide a concise completion summary.

`completed` means all acceptance criteria passed with reproducible evidence (machine-verified synthetic gold counts; a missing human reviewer alone does not downgrade it). `blocked` and `failed` must never be narrated as success.

