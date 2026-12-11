# Pipeline: from one sentence to delivery

One coordinating session drives each feature through these stages. A feature's current stage lives in its event files (`50-Features/<F-id>/events/`); `devloop.py feature status <id>` replays them and prints `next`. Any stage can be the entry point when its inputs already exist.

## Stage table

| # | id | Enter when | Do | Exit gate |
|---|---|---|---|---|
| P0 | `intake` | A request arrives | Tracker line first. For a significant request (a feature, a plugin, rebuilding a reference project): `feature new` and fill `00-brief.md` with the owner's words and every reference with its exact location | `brief_problems` is empty |
| P1 | `research` | The input is a reference repository or external design pack, or the brief says the current state is unknown | Parallel research: this repository, the reference ([reference-repo](reference-repo.md)), imported packs (copied into `research/` unchanged), web when needed | Every point of the brief has evidence or is marked unknown |
| P2 | `baseline` | Always before a design | `devloop.py baseline <id>` ([baseline](baseline.md)) | `baseline.md` exists; protected areas noted |
| P3 | `requirements` | The feature adds or changes requirements | Write `changes/CR-*.md` ([requirements](requirements.md)). Not changing existing behavior: apply without asking. Changing it: ask (soft stop) and continue on the recommendation | CRs written; questions asked |
| P4 | `design` | Baseline exists | `design.md` from the template: goal, non-goals, mechanism, data and wire shapes, failure modes, limits with numbers, conflicts and supersessions (use `DEC-PENDING-<slug>` placeholders for new decisions), decisions, slices, test plan, weakest point | `devloop.py baseline check <id>` passes |
| P5 | `design_review` | Design written | Independent review ([review](review.md)); protected areas get a second reviewer of a different kind. At most the configured rounds (default 3) | No open P1 |
| P6 | `decide` | Review settled | Every decision becomes a DEC file ([decisions](decisions.md)) via `decision add`, and `DEC-PENDING-<slug>` placeholders in `design.md` (and `CR-*.md`) are backfilled with the generated `DEC-<date>-<slug>-<4 hex>` IDs. (Rationale: avoids creating and revoking orphaned `DEC-*.md` files in `20-Decisions/` if P5 revises the design.) Hard stops go to the owner; soft ones are asked and work continues | Hard stops answered, or the slices that need them marked `blocked_by` |
| P7 | `plan` | Decisions recorded | `plan.md` slice table: exact write set, dependencies, blocking DEC, executor, machine, acceptance command, REQ/US. Register slices with `feature event --type slice` | Each slice has an acceptance command; overlapping write sets ordered |
| P8 | `implement` | Slices ready | Start **every** ready, unblocked slice in parallel up to device and quota limits ([throughput](throughput.md)). Tests first, negative control for safeguards. One devlog per slice ([reporting](reporting.md)) | Slice acceptance passes; devlog written |
| P9 | `verify` | The feature works in tests | Right away, run it for real: the installed app, real clicks, a real device. Schedule only what needs the owner present. State the level reached | Level stated; owner-only checks scheduled |
| P10 | `code_review` | A coherent batch is verified | Independent review; security-related always ([review](review.md)) | No open P0/P1, or round limit reached with residuals recorded |
| P11 | `merge` | Reviewed | Local merge into the integration branch; re-run tests. Push or release only if allowed | Tests green after merge |
| P12 | `report` | Merged | `report/report.md` with screenshots and evidence table; HTML optional | Report link sent to the owner |
| P13 | `close_out` | Report sent | `req trace`, `decision index`, `start-here`; architecture pages only if the architecture changed; tracker closed; worktrees and scratch cleaned; `feature event --type done` | Records current |

Two more ids exist for work outside a single feature: `patrol` (the periodic check, [reflect](reflect.md)) and `migrate` ([migration](migration.md)). `deploy` keeps its v1 meaning between merge and report when the project deploys.

Record each transition: `devloop.py feature event <id> --type stage --stage <next>`. Leaving `intake` with an incomplete brief is refused (pass `--force` only when the owner said so).

## Entry points

| The owner gives | Start at | First action |
|---|---|---|
| An idea in one sentence | P0 | Brief, then baseline; research only if the current state is unclear |
| An external design pack (chat export, document) | P0 then P1 | Copy the pack into `research/` unchanged, record its location in the brief |
| A reference repository | P0 then P1 | License check first ([reference-repo](reference-repo.md)) |
| A design they approved | P2 | Baseline, then treat the design as P4 output and run `baseline check` |
| A plan with slices | P7 | Check every slice has an acceptance command |
| A bug | P0 (kind `bug`) | Fast path |

## Adaptive tracks (choose by difficulty, risk, and context)

Do not force routine work through all 14 stages. Pick the lightest track that fits the actual difficulty, risk, ambiguity, and blast radius — and promote mid-flight if unexpected complexity or a security/trust boundary appears:

| Track | When to use | Path | Review & docs |
|---|---|---|---|
| **Tier 0 — Fast path** | Bugs, small patches, UI/copy tweaks, straightforward wiring, tests/fixtures inside one area | `intake (tracker item) -> baseline (only touched decisions if any) -> implement + gates -> verify (screenshots for UI) -> merge` | Executor self-checks gates; no design doc, no separate review worker, no extra worktree |
| **Tier 1 — Standard** | Routine features, platform/UI polish, SDK wrappers, or release close-out **within existing architecture & contracts** | `intake (item + short brief/spec) -> slice/acceptance check -> implement + gates -> real verify (screenshots for UI) -> merge -> short summary` | Skip P1–P6 unless ambiguous or changing existing user behavior; batch-review only when multiple interacting changes warrant one; no independent review for non-security wiring |
| **Tier 2 — Full (P0–P13)** | New architecture or wire protocol, cross-module refactor, unfamiliar reference-repo port, or **trust/security/permission/crypto/deletion/capture boundaries** | Full P0–P13 as needed (enter at any stage whose inputs already exist) | Full baseline check, `design.md`, `DEC-*.md`, focused independent review (reuse same reviewer for diff-only re-check), report and close-out |

`feature new --kind bug` (or `patch`) defaults to Tier 0. Promote any Tier 0/1 task to Tier 2 as soon as it touches a protected area, changes a wire/trust contract, or hits an unresolved design conflict.

## Without a scheduler

The default configuration has no cron or automation. The pipeline then advances synchronously in the current session until the next hard stop, or until the session ends. `feature status` lists each feature's `next`; the user says "continue" to resume. With a scheduler, one patrol per project (not per feature) runs `preflight` first and wakes the model only when a gate can move.

## Pause, abandon, retry

- `feature event --type paused --note <why>` when waiting on quota, a machine or the owner for longer than a session. `resumed` to continue.
- `abandoned` when the owner drops it: cancel the feature's tasks, remove its worktrees, and revoke its agent decisions by writing one new DEC per decision with `supersedes:` and the reason.
- A worker failing twice with the same error and no new evidence stops; record the hypothesis in the devlog and change approach or escalate ([throughput](throughput.md) section 6).
- Record cost as you go: `feature event --type metric --metric tokens=... --metric minutes=...`.

## Several features at once

Each feature has its own folder and events. Slices from different features run in parallel when their write sets do not overlap; `baseline check` warns when two active features supersede the same decision. Features that share architecture use one shared design ([loop](loop.md), planning scope).
