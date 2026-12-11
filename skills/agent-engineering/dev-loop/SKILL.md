---
name: dev-loop
description: One-sentence-to-delivery development pipeline run by one coordinating agent. "Use dev-loop to build X" (an idea, a design pack, a reference repo, a bug) goes through intake, research, requirements, a baseline of earlier decisions, design, review, decisions, parallel slices, real verification, merge, report and close-out, entering at any step. Requirements and user stories are the main line; one file per decision (who decided, where, why); a docs store in a repo, git, synced drive or bucket; devlog per slice, final report with screenshots; questions asked without stopping work. Tool-agnostic adapters, layered config with agent memory on top. Use when setting up or running a project workflow or docs layout, or when the user mentions dev loop, requirements, PRD, user stories, decision log, ADR, baseline, devlog, report, slices, lanes or patrol. 中文：开发流程、一句话开发、需求、用户故事、决定记录、设计评审、切片并行、开发日志、最终报告、文档目录、复刻参考软件。
---

# Dev loop v2

The owner says what they want; the coordinating agent turns it into verified, merged work and keeps the record. The process is the point, not the tools: any tracker, agent CLI, reviewer or storage the user can reach will do, including plain files in the repo.

## Start in one sentence

> "Use dev-loop to build X." X can be an idea, a link to an external design pack, a reference repository, or a bug.

1. **Read your own memory first.** Search your memory and personal instruction files (for example a memory index, `CLAUDE.md`, `AGENTS.md` in your home directory) for entries about dev-loop. They are the highest persistent layer: apply them above every config file. Settings that fit the config schema go in a fenced code block tagged `dev-loop` (JSON) in that file so the script sees them too.
2. Resolve the configuration: `python3 <skill>/scripts/devloop.py resolve --project <root> --memory <each memory file>`. Read `origins` (which layer each key came from), `conflicts`, and `memory.sources[].free_text_mentions` (lines about dev-loop that only you can apply). Any disagreement between layers, including a free-text memory line that contradicts a config value: ask the user once and write the answer into the layer they choose.
3. No docs store yet: `devloop.py init-docs --project <root>` (never overwrites).
4. `devloop.py feature new --project <root> --title "X" --words "<owner's words>" --ref "<what>=<exact location>"`, then follow `next` from `devloop.py feature status --project <root> <id>` until a stop or the end. On a host that is not the feature's `writer` (or the store's `coordinator` when `writer` is unset), `feature status` and `baseline` only read (`cache_written: false` / `written: false`).

Without a scheduler the pipeline runs in this session up to the next hard stop; `feature status` always prints the next step, and "continue" resumes. The script needs Python 3.9+ and nothing else; exit codes are 0 ok, 1 a check failed, 2 a configuration or input error (JSON on stderr).

## Stages

| # | Stage (id) | Produces | Exit gate |
|---|---|---|---|
| P0 | intake | `00-brief.md`: owner's words, every reference with its exact location; tracker entry | Brief complete (`feature status` shows no `brief_problems`) |
| P1 | research (only when needed) | `research/` notes: this repo, reference repo (license first), external packs | Every point of the brief has evidence |
| P2 | baseline | `baseline.md`: requirements, decisions, designs this work must answer | Generated |
| P3 | requirements | `changes/CR-*.md` for new or changed REQ/US | CRs written; behavior changes asked (non-blocking) |
| P4 | design | `design.md` with a *Conflicts and supersessions* table | `baseline check` passes |
| P5 | design_review | Independent review(s) | No open P1 |
| P6 | decide | One `DEC-*.md` per decision | Hard stops answered or their slices parked |
| P7 | plan | `plan.md` slice table: write set, deps, blocking DEC, acceptance command | Every slice has an acceptance command |
| P8 | implement | Commits; one devlog per slice | Slice tests pass, negative control shown |
| P9 | verify | Real runs and screenshots right after the feature works | Status level stated |
| P10 | code_review | Review of a coherent batch | No open P0/P1 or round limit |
| P11 | merge | Local merge | Tests green after merge |
| P12 | report | `report/report.md` with screenshots (HTML optional) | Report linked to the owner |
| P13 | close_out | Trace, decision index, START-HERE regenerated; tracker closed; worktrees cleaned | Records current |

**North star: save tokens, cut unnecessary ceremony, and ship verified work faster.** Choose the lightest track that matches the task's **difficulty, risk, ambiguity, and context** — do not force every task through all 14 stages:

- **Tier 0 (Fast path — bugs, small UI/wiring/copy, isolated fixes):** `intake (tracker/item) -> implement + gates -> verify (screenshots for UI) -> merge`. No design doc, no separate review worker, no extra worktree.
- **Tier 1 (Standard feature — new behavior or release polish within existing architecture & contracts):** `brief/item -> short slice/acceptance plan (when needed) -> implement + gates -> real verify (screenshots for UI) -> merge`. Skip heavy P1–P6 ceremonies unless there is genuine ambiguity or an existing-behavior conflict; batch-review only if interacting changes warrant one.
- **Tier 2 (Full pipeline P0–P13 — new architecture/protocol, cross-module refactor, unfamiliar reference repo, or trust/security boundary):** Full baseline, `design.md`, `DEC-*.md`, focused independent review, parallel slices, verification, report and close-out. Promote a Tier 0/1 task to Tier 2 immediately if it unexpectedly touches a protected/trust boundary.

Enter at any stage when inputs already exist (an owner-approved design starts at P4/P5; a ready slice plan starts at P7). Old v1 stage ids still work as aliases (`intent`, `record` -> intake, `slice` -> plan, `reflect` -> patrol). Full tracks & gates: [pipeline](guides/pipeline.md).

## Stops: ask without stopping

- **Hard stop (rare; waits for the owner):** overturning an accepted owner decision, security/permission/pairing/trust-model changes, licensing, spending money, sending data out, push/publish/release, destructive migration, and protected-area changes as defined in [baseline](guides/baseline.md#protected-areas) (`protected_areas` / `protected_paths`). Only the slices that depend on it wait.
- **Soft stop (ask now, keep working):** everything else worth the owner's view, including changes to existing product behavior. Ask immediately in the configured place (multiple choice with a recommendation), continue on the recommendation, record a DEC with `decided_by: agent`, `basis: recommendation`. The owner may overturn it any time.
- **Delegated:** implementation choices. Record a DEC; do not ask.

New requirements that do not change existing behavior are not asked: write a CR. Device verification happens right after each feature; only tests that need the owner present are scheduled. Details: [decisions](guides/decisions.md).

## Reading order (for every agent)

`00-START-HERE.md` -> `30-Architecture/OVERVIEW.md` -> `10-Requirements/PRD.md` -> the relevant REQ/US -> accepted decisions -> final designs -> research only for evidence. Research is never authority; only `final` designs and `accepted` decisions constrain implementation.

## Configuration: where it comes from

Highest first: **this turn's instruction > agent memory > user config (`~/.config/dev-loop/config.json`) > project config (`.dev-loop/config.json`, shared through git) > defaults.** Agent memory and personal instruction files are read by the agent itself (step 1); their schema-shaped settings also go in a fenced code block tagged `dev-loop`, passed with `--memory`. Configuration holds locations and preferences, never credentials. Details: [customization](guides/customization.md).

The defaults need nothing installed: docs in the repo's `docs/`, git as the store, `TASKS.md` as the tracker, the host's subagents as executors, questions in chat, Markdown reports. A synced drive, a tracker such as GitHub Issues or Orca, a scheduler and a web-chat reviewer are adapters ([trackers](guides/trackers.md), [storage](guides/storage.md)); `examples/profiles/` has a zero-dependency profile and a drive-plus-orchestrator profile.

## Always

- **Capture before acting.** Every request goes into the tracker and, if significant, a brief, before work starts ([intake](guides/intake.md)).
- **Look before you design.** The baseline is a hard gate; supersession is a decision ([baseline](guides/baseline.md)).
- **Run every ready slice.** All slices that are ready and have acceptance criteria start in parallel, up to device and quota limits; with none ready, advance planning or review, but never invent work ([throughput](guides/throughput.md)).
- **Tests first; negative control for safeguards; green tests are not "it works".**
- **One fact, one file; one writer per file; IDs with a random tail** ([storage](guides/storage.md)).
- **Devlog per slice, report per feature** ([reporting](guides/reporting.md)).
- **End every reply with what happens next.** Continuing, finished, blocked on what, or a choice with a recommendation.

## Guides

| Guide | For |
|---|---|
| [pipeline](guides/pipeline.md) | Stages, entry points, gates, fast path, abandon and retry |
| [intake](guides/intake.md) | Capture-before-acting, brief, tracker, board check |
| [requirements](guides/requirements.md) | REQ/US/CR rules, trace, drift check |
| [baseline](guides/baseline.md) | Baseline pack, conflict table, mechanical check |
| [decisions](guides/decisions.md) | Hard/soft/delegated, DEC files, asking without stopping |
| [docs-layout](guides/docs-layout.md) | Folder structure and README rules; kind vs feature |
| [storage](guides/storage.md) | Store, front matter, IDs, single writer, conflict copies, SYNC-CANARY |
| [trackers](guides/trackers.md) | Tracker, Executor, Scheduler, Asker, Publisher, Reviewer contracts |
| [reporting](guides/reporting.md) | Devlog, final report, daily summary |
| [review](guides/review.md) | Review config, reviewer adapters (web-chat, CLI, subagent) |
| [reference-repo](guides/reference-repo.md) | Rebuilding features from a reference project: license, clean-room, feature map |
| [migration](guides/migration.md) | Moving old docs in batches with a manifest |
| [loop](guides/loop.md) | Implementation-stage rules (v1 loop, still valid) |
| [throughput](guides/throughput.md), [token budget](guides/token-budget.md) | Concurrency, cost |
| [roles and briefs](guides/roles-and-briefs.md), [tooling](guides/tooling.md), [customization](guides/customization.md) | Who does what, user tools, config |
| [reflect](guides/reflect.md) | The patrol: cheap preflight, then act |
| [adapters](guides/adapters/README.md) | Host-specific examples (Orca, hc, Codex, Antigravity): read only if you use that tool |
| [project layout](guides/project-layout.md) | v1 repo layout (decisions, plans, register) for existing projects |
| [diagrams](guides/diagrams.md), [failure modes](guides/failure-modes.md) | Pictures; problems already seen |

Templates are in `templates/` (brief, design, plan, devlog, report, DEC, CR, REQ, US, feature events, TASKS, `docs-root/`).
