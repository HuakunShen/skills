# Docs layout: by kind at the top, features as one kind

```
<docs-root>/
  README.md                 rules: what goes where, reading order, who writes (each area has a short README too)
  00-START-HERE.md          generated: one line on the project, three must-read files, features in progress, recent decisions
  10-Requirements/          PRD.md, reqs/, stories/, changes/CR-*.md, TRACEABILITY.md (generated)
  20-Decisions/             DEC-*.md (one per file), ADR-*.md, INDEX.md (generated)
  30-Architecture/          OVERVIEW.md (one page) plus one page per subsystem
  40-Research/              research not owned by one feature: topics, competitors, reference repositories, external packs
  50-Features/F-<date>-<slug>-<rand>/   00-brief.md, events/, research/, baseline.md, design.md, reviews/, plan.md, devlog/, report/
  60-Reports/               cross-feature daily or weekly reports, audits
  80-Inbox/                 unsorted; the patrol sorts it
  90-Archive/               superseded or historical; moved, never deleted
```

`devloop.py init-docs` creates this, with a README in every area, seeds for `PRD.md` and `OVERVIEW.md`, and `TASKS.md` when the tracker is a file. It never overwrites. The README templates are in `templates/docs-root/`.

## Why by kind, not by feature

The test for any file: **will someone read it as the current truth after the feature is finished?**

- Yes: it goes in its kind's area (requirements, decisions, architecture). These are long-lived and read across features; spreading them over feature folders means nobody can list "all decisions about token revocation".
- No: process, evidence and logs go in the feature folder (brief, research for that feature, design, plan, devlogs, report). They are read while the feature is active and as history afterwards.

Organizing everything by feature makes the current state unreadable without opening every folder. Organizing everything by kind scatters one feature's process across eight folders. The mix keeps both cheap.

A design is in the feature folder because it is process; what it decides is promoted: decisions to `20-Decisions/`, changes to how the system works to `30-Architecture/`, requirement changes to `10-Requirements/changes/`.

## Where research goes

- Done to answer one feature's question: `50-Features/F-…/research/`.
- Existed before any feature, or serves several: `40-Research/`; feature folders link to it rather than copying.
- After the feature, research stays research. It never becomes authority by age.

## Three must-read files

Any agent understands the project from `00-START-HERE.md`, `30-Architecture/OVERVIEW.md` and the table of contents in `10-Requirements/PRD.md`. They are the product-and-architecture equivalent of a code wiki: the wiki explains code structure, these explain the system and what it is for. Update `OVERVIEW.md` only when the architecture actually changes, to keep it from drifting.

## README rules

- The root README states the placement test, the reading order, and who writes what.
- Each area README is a few lines: what belongs, the file naming, generated files, who writes.
- READMEs are generic; project-specific notes go in `PRD.md`, `OVERVIEW.md` or the config, not in the READMEs.

## Existing projects

A project with v1 folders (`docs/decisions`, `docs/plans`, `docs/research`, `docs/adr`) keeps working. New material goes into the v2 areas; old material moves in batches with a manifest ([migration](migration.md)). Active folders are not moved while features in flight still write to them.
