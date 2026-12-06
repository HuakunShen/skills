# Adapters: tracker, executor, scheduler, asker, publisher, reviewer

The pipeline needs six kinds of help. Each is a contract; any tool that honors it works. Configure each with `{"kind": "...", ...}` in the config. Agents use their own connectors or CLIs; the skill ships no Python adapters.

## Tracker

- **Holds:** one entry per feature or request, child entries per slice, the questions waiting for the owner.
- **In:** feature id, title, stage, status, slice list with status, links to the feature folder.
- **Out:** the entry's id or URL, recorded in `00-brief.md` (`tracker_item`).
- **Rules:** the tracker mirrors state; the feature's events are the record. Update it at each stage change and slice change.
- **Failure:** tracker unreachable: continue, note it in the devlog, sync on the next patrol. Never block work on the tracker.
- **Default:** `{"kind": "file", "uri": "TASKS.md"}`, one line per feature, slices indented.

## Executor

- **In:** a slice brief ([roles and briefs](roles-and-briefs.md)): goal, base commit, exact write set, acceptance command, devlog path, brief path.
- **Out:** commits on the slice branch, the devlog, a report of at most about 10 lines.
- **Rules:** isolated workspace when write sets could collide; foreground or host-tracked runs only; no polling loops.
- **Failure:** same error twice without new evidence: stop and report.
- **Default:** `{"kind": "host-subagent"}`, the host's own subagents, in the same checkout for disjoint files or a git worktree otherwise.

## Scheduler

- **Does:** one patrol per project: run `devloop.py preflight` and `store check`, wake the model only when a gate can move.
- **Rules:** never one automation per feature; never a sleep loop.
- **Failure:** missed runs are harmless; the next run catches up.
- **Default:** `{"kind": "none"}`: progress is synchronous in the session; "continue" resumes.

## Asker

- **In:** one question, up to three options, the recommendation, what happens with no answer, related REQ/DEC.
- **Out:** where it was asked (recorded in the DEC as `asked_where`), and later the answer.
- **Rules:** ask immediately; do not stop unrelated work; soft questions continue on the recommendation ([decisions](decisions.md)).
- **Failure:** cannot reach the place: ask in chat and say so.
- **Default:** `{"kind": "chat", "cadence": "immediate", "blocking": false}`.

## Publisher

- **In:** a report file and its screenshots.
- **Out:** a link or path the owner can open.
- **Rules:** private material stays private; never publish to a public place without the owner's say.
- **Failure:** publish failed: give the local path.
- **Default:** `{"kind": "local-markdown", "format": "md"}`: `report/report.md` in the feature folder.

## Reviewer

- **In:** what to judge (design path or commit range), the baseline, the settled decisions, the previous verdict.
- **Out:** a verdict (PASS / PASS WITH FIXES / FAIL) with findings, saved under `reviews/` with `source_url` when it came from a chat.
- **Kinds:** `subagent` (fresh context in the host), `cli` (`command` as an argv list: Codex, Antigravity, Claude, others), `web-chat` (a chat session in a browser the owner is logged into). Details in [review](review.md).
- **Failure:** reviewer at capacity: retry later or use the next configured reviewer; never skip a required review silently.

## Two worked mappings

| Contract | Default profile (`examples/profiles/default.json`) | Drive + orchestrator profile (`examples/profiles/orca-drive.json`) | GitHub-centered project |
|---|---|---|---|
| Store | repo `docs/`, git | a synced drive folder per host (`paths_by_host`), no hooks | repo `docs/`, git |
| Tracker | `TASKS.md` | Orca items: one per feature; slices as orchestration tasks with `--parent/--deps`; a decision gate per hard stop | GitHub Issues: one per feature, task list per slice; Projects board for stage |
| Executor | host subagents | `orca orchestration worker-start` (remote with `--on <host>`) | host subagents or `gh` + agent CLI in worktrees |
| Scheduler | none | one Orca automation per project running the patrol | a scheduled CI workflow running `preflight` |
| Asker | chat | the item's "needs you" list, multiple choice | issue comment mentioning the owner |
| Publisher | `report/report.md` | report in the drive plus a shared page link | PR comment with the report |
| Reviewer | fresh subagent | web-chat session plus a CLI reviewer for protected areas | CLI reviewer |

Inside Orca, follow [worker runtime](worker-runtime.md): Orca's own worktrees, orchestration and terminals, never a second worker runtime.
