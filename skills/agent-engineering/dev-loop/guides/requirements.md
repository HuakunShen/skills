# Requirements and user stories: the main line

Requirements (REQ) say what effect or experience the owner wants, not how to build it. User stories (US) are examples of them with observable acceptance. Every feature, design and decision should trace back to them.

## Files

| Kind | Where | ID | Header fields |
|---|---|---|---|
| Requirement | `10-Requirements/reqs/` | `REQ-<DOMAIN>-<NNN>` | `type: requirement`, `status`, `priority: must/should/later`, `area`, `stories`, `source`, `source_url` |
| User story | `10-Requirements/stories/` | `US-<NNN>` | `type: story`, `status`, `reqs`, `area` |
| Change request | `10-Requirements/changes/` | `CR-<YYYYMMDD>-<slug>-<rand>` | `type: change-request`, `adds`, `changes`, `removes`, `behavior_change`, `feature` |
| Overview | `10-Requirements/PRD.md` | - | Purpose, users, goals, non-goals, domains; generated table of contents |
| Trace | `10-Requirements/TRACEABILITY.md` | - | Generated |

Templates: `templates/REQ.md`, `US.md`, `CR.md`.

One requirement per file. A single large PRD that every feature edits is a write hotspot: two features in the requirements stage on two machines produce conflicting copies. REQ and US numbers are sequential within a domain because only the coordinator creates them; features never create REQ files directly, they write a CR.

## Changing requirements

1. A feature that needs a new or changed requirement writes `changes/CR-*.md` with the owner's words and the before/after table.
2. `behavior_change: no` (new behavior, or a clarification that keeps what exists): the coordinator applies it to `reqs/` and `stories/` without asking.
3. `behavior_change: yes`: ask the owner (soft stop, [decisions](decisions.md)), continue on the recommendation, record a DEC that names the CR. If the change touches a protected area it is a hard stop for the slices that depend on it.
4. The coordinator applies accepted CRs at close-out or in the patrol, then runs `devloop.py req trace`.

Whether a change alters existing behavior is a judgment; when unsure, treat it as `yes` and ask without stopping.

## Trace and drift check

`devloop.py req trace` (coordinator only):

- writes `TRACEABILITY.md`: each REQ with its stories, features (from `reqs:` in a feature's brief, design or plan, or its created event) and decisions;
- lists gaps: must-priority requirements with no feature, features with no requirement basis (possible drift), stories with no requirement, references to unknown IDs;
- refreshes the table between `<!-- dev-loop:toc:start -->` and `<!-- dev-loop:toc:end -->` in `PRD.md`;
- keeps `.trace-manifest.json` (path -> sha256) and returns `changed`: the documents new or changed since the last run.

The drift check is incremental: give a model only the `changed` documents to judge (design contradicts a requirement? feature without basis?), append findings with their evidence to the patrol report, and run a full re-check at most monthly. A model re-reading everything daily costs more and gives unstable answers.

## Pending owner confirmation

A requirement the owner has not confirmed stays `status: draft`. Features may build on drafts; the report says so. Do not stop a feature because a draft requirement it touches is unconfirmed: ask (soft stop) and continue.
