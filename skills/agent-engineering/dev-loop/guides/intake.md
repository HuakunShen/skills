# Intake: never lose a request

The owner talks to the coordinator all day: a new feature, a bug, a small tweak. Each must be recorded the moment it is said. The failure to prevent: the coordinator dives into the newest request and forgets what was already in flight.

## 1. Capture before acting (hard rule)

When a message contains a request, **the first action of that turn is a tracker entry**: in the default tracker, a line in `TASKS.md` with the owner's words (short), kind (`feature | bug | patch | question`) and status. Projects still on the v1 files append a `W-###` row to `INTAKE.md` instead. One message with three requests is three entries. A request that exists only in chat is lost at the next compaction.

Capture also mid-task, mid-review and during long runs. It takes seconds and is never skipped for urgency.

## 2. Significant requests get a brief

A feature, a plugin, rebuilding a reference project, anything that will need a design: run `devloop.py feature new --title ... --words "<owner's words>" --ref "<what>=<exact location>"`. It creates `50-Features/F-…/00-brief.md` with:

- **Owner's words**, verbatim or excerpted, in order; later messages about the same request are appended with their date;
- **Inputs and references**, each with its exact location: URL, repository at a commit, local path, synced-drive path, chat or session URL. "Somewhere in the drive" is not a location;
- **Outputs and tracking**: tracker item, where the design, plan and report will be.

The intake exit gate is `brief_problems` empty in `feature status`: words recorded, and every reference has a location. Leaving intake with an incomplete brief is refused unless forced. Every devlog later cites this brief and the references it used ([reporting](reporting.md)).

## 3. Triage by size

| Size | Test | Where it lives | Closing it |
|---|---|---|---|
| **patch** | Small fix, one area, obvious cause, low risk | Tracker line; `feature new --kind patch` only if it needs a record beyond the commit | Batch several into one worker brief; mark done with the commit |
| **bug** | A defect needing investigation | `feature new --kind bug`: fast path | Merge, one devlog |
| **feature** | Needs design, several areas, risky, long | `feature new`: full pipeline | Report and close-out |
| **question** | Information or a decision | Answer; record a DEC if it decides something | Done with the answer |

Promote a patch when it grows, conflicts with another, or the owner says it matters.

## 4. The coordinator coordinates; it does not dive

- A new request never pulls the coordinator into doing it alone while other work waits. Capture, triage, delegate, and say what is still running.
- If a task truly needs the coordinator's hands (a one-line fix), do it after the board check and write the result back.
- Start independent new work in parallel with what is running; do not pause other slices unless the owner asked.

## 5. Board check on every interruption

Before starting a new request, and again when finishing it:

1. Read the tracker's open entries and `devloop.py feature status` (all features, their `next` and ready slices).
2. Say in one line what is running and where each stands.
3. Confirm the new entry has a status beyond "captured".

When the coordinator itself switches tasks, note "now X, interrupted from Y" in the tracker and pop it when done.

## 6. The patrol closes the loop

The patrol ([reflect](reflect.md)) lists open tracker entries and features with no recent events. Entries still "captured" after one interval are process bugs: triage them. Entries pointing at no live work are lost work: restart them.

## 7. Reply with the board

After capturing: "Logged F-…-lan-pairing (feature, brief written) and a patch for the login typo. Still running: s1 and s2 of the export feature. Next: baseline for LAN pairing."

## Mirroring

If the tracker is an external system, the feature's events remain the record; mirror stage and slice changes to the tracker at the granularity the user wants.
