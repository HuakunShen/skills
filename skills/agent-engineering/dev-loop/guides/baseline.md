# Baseline: look before you design

A new design must not silently contradict earlier requirements, decisions or designs, especially on security and architecture. The baseline makes that mechanical.

## Generate

```sh
python3 <skill>/scripts/devloop.py baseline <F-id> [--area extra] [--keyword word] [--limit 15]
```

It reads every document with a front-matter header in requirements, decisions, architecture, research and other features, plus `legacy-index.jsonl` rows from a migration, and writes `50-Features/<F-id>/baseline.md` in three tiers:

| Tier | What | Rule |
|---|---|---|
| **Must answer** | Accepted or final requirements, stories, decisions, ADRs, designs and architecture pages that share an area with the feature, or that the brief names in `reqs`/`decisions`, or decisions recorded for this feature | Capped at `baseline.must_limit` (default 15); explicitly named items first, then decisions/ADRs, requirements, stories, designs, architecture |
| **Over the limit** | Must-answer items past the cap | Triage: promote into the design table or say why not |
| **Reference** | Drafts, research, AI-tagged legacy entries, keyword matches | Read when useful; not authority |

Superseded, revoked and archived documents are left out. Legacy entries tagged by a model (`status_source: ai`) are never must-answer, however confident the tag.

Areas come from the brief's `area:` list. Write it with the same vocabulary the project's documents use; `protected_areas` in the config is the closed list that decides hard stops.

## Answer it in the design

The design's **Conflicts and supersessions** section (`templates/design.md`; the heading may also be `冲突与取代`) has one table row per must-answer ID:

| ID | Disposition | Reason |
|---|---|---|
| DEC-20261128-qr-pairing-4c1d | keep | Still pairs by QR; LAN discovery only finds the peer |
| REQ-PAIR-001 | extend | Adds LAN as a second path |
| DEC-20261102-relay-only-77aa | supersede by DEC-20261206-lan-direct-91be | Direct LAN is faster; relay stays as fallback |

Disposition is `keep`, `extend` or `supersede`. A supersede must name the new DEC (or CR for a requirement) in the same row. Superseding an owner decision, or anything in a protected area, is a hard stop.

## Check it

```sh
python3 <skill>/scripts/devloop.py baseline check <F-id>    # exit 1 if not ok
```

Fails when the section is missing, a must-answer ID has no row, a row has no disposition, or a supersede names no DEC/CR. Warns when another active feature's design supersedes the same item, so the two can be ordered or merged. A design that fails does not go to review.

The script checks coverage, not truth. The reviewer's first checklist item is whether rows marked `keep` really keep what they say ([review](review.md)).

Negative control when adopting this in a project: delete one row from a passing design and confirm `baseline check` exits 1 and names the missing ID.

## Old material without headers

Documents with no header are invisible to the baseline. A migration batch ([migration](migration.md)) adds headers or records them in `legacy-index.jsonl` (`path`, `id`, `type`, `area`, `status`, `status_source: ai`, `summary`). Start with decisions and ADRs; they matter most to conflicts.
