# Configuration, persistence and recurring runs

This is an agent workflow, not a bundled crawler daemon or scheduler. It can operate with any host that provides research tools and an approved durable storage location. A scheduler invokes the skill using the user's chosen agent/runtime. The skill does not silently install tools, enable automation, send messages, create public pages, or purchase APIs.

## Setup and inputs

Use a user-selected config file or equivalent workspace settings. See [demand.config.json](../examples/demand.config.json). Explicit invocation overrides project config; project config overrides documented defaults. Resolve paths within the authorized workspace, and allow a user-selected external location only when authorized. Secrets stay in environment/secret managers or connector authentication; never include keys, cookies or tokens in config, command logs, query terms or reports.

A scope includes product description or docs, goal, audience, competitors, preferred languages, optional allowed/blocked sources, time window, exploration share, limits, research store and notification destination. Accept a sparse config. If product information is incomplete, discover publicly available positioning or use stated assumptions; if no target can be inferred, record a blocker instead of making one up. Never publish private context to the web. Default report language follows the user's preference.

## Persistence contract

For a file-based implementation, use a project-private directory such as the configured output root. Equivalent transactional database tables are fine.

```
config.json                  # user settings; no credentials
evidence.jsonl               # stable evidence records
opportunities.json           # stable theme IDs, evidence IDs, status/history
state.json                   # per-source/query cursors and last success
runs/<run-id>.json            # plan, actual counts, coverage, errors, artifacts
reports/YYYY-MM-DD.md        # daily delta / periodic synthesis
```

Keep evidence and opportunities separate. Save original URLs, timestamps, checked state, short snippets, and provenance; avoid wholesale archiving. The history should allow an auditor to reproduce the report from cited records, not imply full site coverage. Preserve prior evidence when unavailable; label stale.

For a local store, acquire a per-project exclusive lock or use a transaction; refuse overlapping writers. Stage and validate writes in the same filesystem, then atomically rename or commit. A durable run manifest records which record updates and cursor checkpoints committed. If the storage backend cannot guarantee a multi-file transaction, commit evidence first and cursor last; a crash must cause safe replay, not lost observations. Use stable IDs to make replay idempotent. Never advance a source/query cursor if pagination is incomplete, data was not durably saved, or a source failed. For partial batches save verified records, leave cursor at the last completed boundary, and retry with overlap. Never erase prior records just because a source returns fewer items. Honor retention/deletion obligations; keep reports free of secret URLs and private data.

## Unattended loop

At each invocation:
1. Resolve config and prior state; preflight available tools, storage permission and budget. In unattended mode use existing authorized sources only, no interactive onboarding.
2. Plan query rotation, incremental windows and exploration. Watch each source independently. Default overlap 72h; high-priority historical threads get a separate revisitation schedule. Set a hard query, record, time and spend budget (no paid calls by default unless configured and authorized).
3. Collect/verify; normalize; merge evidence. Detect duplicate runs and lock conflicts. Save evidence, update cluster histories and status, then advance only successful cursors.
4. Write a daily delta. Summarize newly seen independent reporters, changed requests/competitor fixes, shifts in ranking, counterevidence, coverage and suggested experiments. For weekly runs include rolling synthesis. Keep stable opportunity IDs through renaming and link splits/merges.
5. Commit run manifest and report; deliver via the user-approved sink (chat, file, private workspace, email/webhook only if configured and authorized). If delivery fails, retain the report and report the failure; retry delivery using the same run ID rather than redoing research.

A zero-new-evidence run still reports coverage and failures. A skipped/blocked source never implies no demand. An empty store is not market absence. Keep citations even when reporting only a delta. Do not modify a production backlog or contact prospects unless separately requested.

## Scheduling

Configure the host's scheduler (cron, systemd timer, CI, or built-in recurring agent tasks) only when the user requests activation. Choose an agent invocation that supports noninteractive execution and the needed tools; inspect its current help/docs before writing a command. Run a one-shot smoke test with the same tool access, filesystem, and credential scopes. Set concurrency to one per project, maximum duration, budget caps, failure alerts and retry/backoff. Report the actual schedule/time zone, stored config path, delivery sink, and first successful run evidence. If the host cannot schedule, provide a precise setup recipe without claiming it is active.

Example scheduled instruction (give to the configured agent runner):

> Load mining-product-demand. Run watch mode using the project's demand.config.json. Read prior state, use the authorized tools, collect new public feedback with overlap, revisit top unresolved needs, merge evidence idempotently, produce a dated delta report and deliver to the configured sink. Do not ask routine questions, install new providers, modify the roadmap or publish externally. Report coverage, failures and next queries.

A daily watch and a weekly synthesis can share the same store, but must never run concurrently as writers. Test with two identical runs, a duplicated crosspost, a closed-but-unreleased issue, an inaccessible source, a partial page, and a failure between evidence and cursor commits. See [evaluation scenarios](../evals/scenarios.md).
