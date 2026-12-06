# Project docs

This folder is the project's docs store, laid out by the dev-loop skill. Top-level folders are kinds of document; features are one of those kinds. The test for where a file goes: **will someone read it as the current truth after the feature is finished?** Yes: it goes in its kind's folder. No (process, evidence, logs): it goes in the feature's folder.

## Read these three first

1. `00-START-HERE.md`: generated entry point (features in progress, recent decisions, where things are).
2. `30-Architecture/OVERVIEW.md`: what the system is now, in one page.
3. `10-Requirements/PRD.md`: the product in one page and the requirements table of contents.

Then: the relevant requirements and stories, accepted decisions, final designs and architecture pages. Read research only when you need evidence. Research is evidence, never authority: only `final` designs and `accepted` decisions constrain implementation.

## Folders

| Folder | Holds | Who writes |
|---|---|---|
| `10-Requirements/` | One file per requirement (`reqs/`) and story (`stories/`), change requests (`changes/`), the PRD overview, generated `TRACEABILITY.md` | Coordinator; features only add `changes/CR-*.md` |
| `20-Decisions/` | One file per decision (`DEC-*.md`), ADRs, generated `INDEX.md` | Anyone may add a proposed DEC; the coordinator accepts; nobody edits an accepted one |
| `30-Architecture/` | A few pages on how the system is now: `OVERVIEW.md` plus one page per subsystem | Coordinator, when the architecture actually changes |
| `40-Research/` | Research not owned by one feature: topic studies, competitor and reference-repository notes, external design packs | Anyone |
| `50-Features/F-*/` | One feature's whole process: brief, research, baseline, design, plan, devlogs, report, events | Coordinator; workers write their own devlog and slice events |
| `60-Reports/` | Cross-feature daily or weekly reports and audits | Coordinator |
| `80-Inbox/` | Unsorted material dropped in from anywhere; sorted by the patrol | Anyone |
| `90-Archive/` | Superseded or historical material; moved here, never deleted | Coordinator, with a manifest |

## Rules

- Every document starts with a front-matter header (`type`, `id`, `status`, `area`, `feature`, `reqs`, `decisions`, `supersedes`, `source`, `source_url`). Documents without one are invisible to `devloop.py baseline`.
- IDs are `<PREFIX>-<YYYYMMDD>-<slug>-<4 hex>`; never take max+1.
- One fact, one file. Files named `INDEX.md`, `TRACEABILITY.md`, `00-START-HERE.md`, `baseline.md` and `feature.json` are generated: do not edit them.
- Link between documents with relative paths.
- A file name with ` (1)`, `conflicted copy` or `sync-conflict` is a sync conflict: `devloop.py store check` lists them; resolve them before trusting the folder.
