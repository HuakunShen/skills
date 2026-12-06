# Baseline: look before you design

A new design must not silently contradict earlier requirements, decisions or designs, especially on security and architecture. The baseline makes that mechanical.

## Generate

```sh
python3 <skill>/scripts/devloop.py baseline <F-id> [--area extra] [--keyword word] [--limit 15]
```

It reads every document with a front-matter header in requirements, decisions, architecture, research and other features, plus `legacy-index.jsonl` rows from a migration, and writes `50-Features/<F-id>/baseline.md` in three tiers:

| Tier | What | Rule |
|---|---|---|
| **Must answer** | Accepted or final requirements, stories, decisions, ADRs, designs and architecture pages that share an area with the feature, or decisions recorded for this feature, **plus any non-retired item explicitly named in the brief's `reqs`/`decisions` (even if `draft`/`proposed`)** | Capped at `baseline.must_limit` (default 15); explicitly named items first, then decisions/ADRs, requirements, stories, designs, architecture |
| **Over the limit** | Must-answer items past the cap | Triage: promote into the design table or say why not |
| **Reference** | Drafts, research, AI-tagged legacy entries, keyword matches (not explicitly named in brief) | Read when useful; not authority |

Superseded (by an `accepted` decision's `supersedes:`), revoked and archived documents are left out, as are new superseding decisions created within this same feature. Legacy entries tagged by a model (`status_source: ai`) are never must-answer unless explicitly named in the brief.

Areas come from the brief's `area:` list. Write it with the same vocabulary the project's documents use.

## Protected areas

`protected_areas` (a closed list of area names) and `protected_paths` (path globs) in the config are the single source of truth for protected-area hard stops:

- `devloop.py baseline` checks the brief's `area:` list against `protected_areas` and reports `protected_hit`.
- **Rule:** Superseding an accepted owner decision, or any `supersede` / breaking change in a protected area, is a **hard stop** (only the dependent slices wait), unless project config (`protected_areas`, `stops.hard`, or an `instruction_sources` rule) explicitly narrows the scope (for example, additive-only wire fields).
- Other guides (`SKILL.md`, `decisions.md`) defer to this section; do not duplicate conflicting protected-area rules elsewhere.

## Answer it in the design

The design's **Conflicts and supersessions** section (`templates/design.md`; the heading may also be `冲突与取代`) has one table row per must-answer ID:

| ID | Disposition | Reason |
|---|---|---|
| DEC-20261128-qr-pairing-4c1d | keep | Still pairs by QR; LAN discovery only finds the peer |
| REQ-PAIR-001 | extend | Adds LAN as a second path |
| DEC-20261102-relay-only-77aa | supersede by DEC-20261206-lan-direct-91be | Direct LAN is faster; relay stays as fallback |

Disposition is `keep`, `extend` or `supersede`. A supersede must name the new DEC (or CR for a requirement) in the same row; in P4 (`design`), you may use a placeholder ID such as `DEC-PENDING-<slug>` and backfill the real `DEC-<date>-<slug>-<4 hex>` ID in P6 (`decide`). See [Protected areas](#protected-areas) for when a supersede is a hard stop.

## Check it

```sh
python3 <skill>/scripts/devloop.py baseline check <F-id>    # exit 1 if not ok
```

Fails when the section is missing, **the `must` list is empty (0 items) without `no_baseline: true` in `00-brief.md`**, a must-answer ID has no row, a row has no disposition, or a supersede names no DEC/CR. Warns when another active feature's design supersedes the same item, so the two can be ordered or merged. A design that fails does not go to review.

The script checks coverage, not truth. The reviewer's first checklist item is whether rows marked `keep` really keep what they say ([review](review.md)).

Negative control when adopting this in a project: delete one row from a passing design and confirm `baseline check` exits 1 and names the missing ID.

## Old material without headers

Documents with no header are invisible to the baseline. A migration batch ([migration](migration.md)) adds headers or records them in `legacy-index.jsonl` (`path`, `id`, `type`, `area`, `status`, `status_source: ai`, `summary`). Start with decisions and ADRs; they matter most to conflicts.
