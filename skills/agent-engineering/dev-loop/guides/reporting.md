# Reporting: devlog per slice, report per feature, daily summary

Three records, each a formal output of a stage. None of them repeats the journal (what was considered and why it lost), which stays where the project keeps it.

## Devlog (stage `implement`, one per slice)

Template: `templates/devlog.md`. Path: `50-Features/<F-id>/devlog/<slice>.md` (on the zero-dependency path, workers write `artifacts/<slice>/devlog.md` and the coordinator copies it in; see [storage](storage.md)).

The header must cite:

- the feature's `00-brief.md`;
- every reference this slice used, with its exact location (from the brief, plus any found during the work);
- base commit, branch or worktree, executor and model, machine.

The body records: changed files and commits; each command with exit code, counts and the commit it ran on; the negative control; deviations from design or plan and who agreed; what was not verified; what is left and why; cost (task token delta, minutes, review rounds).

Before writing a devlog into a shared store, scan it for secrets (tokens, keys, cookies, private URLs with credentials). Many agents and chats read the store.

A worker writes its own devlog and its own slice events (`feature event --type slice|note|metric|blocked`), and may create proposed DEC or CR files. It never writes stage events, caches or generated files, and never accepts a decision ([storage](storage.md), single writer).

## Final report (stage `report`, one per feature)

Template: `templates/report.md`. Path: `50-Features/<F-id>/report/report.md`, screenshots in `report/screenshots/` (or in `artifacts/` with relative links when the store is git). Markdown is the default; an HTML page is optional, through the Publisher.

It contains:

- goal and the REQ/US it serves;
- what was built and **the status level reached**: implemented, unit-verified, integration-verified, device-verified, release-ready;
- an evidence table: each screenshot or recording with the machine, app version or commit, time and the user story it shows. A screenshot without these is not evidence of device verification;
- decisions taken (DEC ids, decided by owner or agent, stop level);
- tests: commands, exit codes, counts on the final commit;
- not done, risks, follow-ups;
- cost per stage;
- links to brief, design, plan, devlogs and tracker item.

Send the link to the owner through the Publisher.

Device verification happens right after the feature works, not in a weekly batch. Tests that need the owner present are scheduled; the report says which ones are pending and the level reached without them.

## Daily plan review & reflection (for multi-day / day-by-day plans)

When running a day-by-day or release-convergence plan, schedule one daily review (e.g., end of day) and save it under `50-Features/<F-id>/daily-reviews/YYYY-MM-DD.md` (with a short summary on the tracker item):

- **On-time check:** which planned tasks finished on schedule (with commit SHA, test counts, or screenshots) and which slipped;
- **Real increment:** what actually became more reliable in the foundation or usable in the candidate build today;
- **Honest root cause:** why any task slipped (environment, branch drift, missing access, wrong approach, or scope creep) — never excuses;
- **Discipline check:** whether any capacity leaked into parked/deferred items, unnecessary review rounds, or stale wait locks;
- **Next-day plan:** the 3–5 highest-leverage slices for tomorrow, plus any genuine hard stops needing the owner.

## Daily summary

Path: `60-Reports/YYYY-MM-DD-daily.md`, written by the patrol from the day's devlogs and events. Contents:

- features that moved, and their stage and level;
- **decisions taken on a recommendation today** (soft stops), one line each, so the owner can overturn any of them in one sentence;
- questions still waiting (hard stops) and which slices wait on them;
- verification done and verification scheduled with the owner;
- conflict copies or stale canary found by `store check`.

## Cost

Record per feature: tokens (session deltas for the task, not session totals), wall-clock minutes per stage, review rounds. Use `feature event --type metric`. The report sums them; [throughput](throughput.md) section 9 explains how to use the numbers.

## Daily evidence report (HTML, Google Drive)

Carried over from the pre-v2 local dev-loop edit, because the daily summary above is text only. At each milestone (implementation or real-device verification with populated screenshots or recordings, review `GO`, local merge, or a blocker), record an atomic entry in the synced Google Drive `Daily-Reports/YYYY-MM-DD/` HTML report and copy the media assets next to it (for example with `daily-evidence-report` `record_entry.py`; layout: [sample daily evidence report](../references/sample-daily-evidence-report.html), an interactive carousel with `ArrowLeft`/`ArrowRight` navigation). Never commit these reports, screenshots or recordings to a Git repository. The text daily summary in `60-Reports/` stays the record of decisions; this report is the visual evidence.
