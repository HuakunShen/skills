# Decisions: ask without stopping, record everything

Every decision is one file in `20-Decisions/`, created with `devloop.py decision add`. Later you can list every decision about a topic, see who made it and on what basis, and overturn it with a new file.

## Three levels

| Stop | When | What happens | DEC fields |
|---|---|---|---|
| **hard** | Overturning an accepted owner decision, security/permission/pairing/trust-model changes, licensing, spending money, sending data out, push/publish/release, destructive migration, and protected-area changes as defined in [baseline](baseline.md#protected-areas) (`stops.hard`, `protected_areas`, `protected_paths`) | Ask, then **only the slices that depend on it wait** (`blocked_by: [DEC-…]` in the plan). Everything else continues. | `stop: hard`, `status: proposed`, `answered_by: pending` until answered (`decision add` rejects `answered_by: agent` on proposed hard stops), then a new DEC or the same file filled by the feature writer/coordinator with `decided_by: owner`, `answered_by: owner`, `status: accepted` |
| **soft** | Anything else the owner would want to see: product behavior changes, defaults, thresholds, user-facing copy, scope choices | Ask now, in the configured place, and **continue on the recommendation**. If the owner later answers differently, rework. | `stop: soft`, `decided_by: agent`, `basis: recommendation`, `status: proposed-default` |
| **delegated** | Implementation choices | Decide, record; do not ask | `stop: delegated`, `decided_by: agent`, `status: accepted` |

Protected-area rules are defined in [baseline](baseline.md#protected-areas); `devloop.py baseline` reports `protected_hit`.

In P4 (`design`), use placeholder IDs (`DEC-PENDING-<slug>`) in `design.md` so `20-Decisions/` does not accumulate orphaned files if P5 (`design_review`) revises or drops decisions; in P6 (`decide`), run `decision add` and backfill the generated `DEC-<YYYYMMDD>-<slug>-<4 hex>` IDs into `design.md` and any `CR-*.md`.

New requirements that do not change existing behavior are not questions; write a CR ([requirements](requirements.md)).

## Asking

Use the configured Asker ([trackers](trackers.md)). Default: in chat, immediately. Each question:

- one sentence;
- at most three options, multiple choice, the recommendation marked;
- what happens with no answer ("continuing on the recommendation" for soft, "slices s2 and s3 wait" for hard);
- which REQ/US and DEC it touches;
- a link to the DEC file.

Ask as soon as the question exists, but never stop unrelated work while waiting. When the owner answers, write the answer into the DEC the same turn (a new DEC with `supersedes:` if the answer differs from what was done), then rework what the answer changes.

## DEC file

Template: `templates/DEC.md`. Fields:

| Field | Meaning |
|---|---|
| `id` | `DEC-<YYYYMMDD>-<slug>-<4 hex>` |
| `status` | `proposed`, `proposed-default`, `accepted`, `superseded`, `revoked` |
| `decided_by` | `owner` or `agent` |
| `stop` | `hard`, `soft`, `delegated` |
| `basis` | owner answer, recommendation, policy, measurement |
| `area`, `feature`, `reqs` | What it is about and for whom |
| `supersedes` | Older DEC ids it replaces |
| `review_by` | Optional date to look again |
| `asked_where`, `asked_by`, `answered_by` | Where the question was asked (tracker item, chat session, issue URL), by whom, answered by whom |
| `source_url` | The conversation or page the decision came from |
| `adr` | ADR number if one was published |

Body sections: question, options, recommendation, decision (the owner's words when the owner decided), rationale and impact.

Rules:

- **Never edit an accepted decision to change it.** Write a new DEC with `supersedes:`. `decision index` derives `superseded` and flags an item superseded by two decisions, or a `supersedes` pointing at an unknown id. Only an **accepted** superseder retires the old decision; a proposed or proposed-default one is listed as *pending supersession*, and one that would overturn an owner decision without a hard stop is flagged.
- **Write the DEC in the same turn** the owner answers. Memory is not a record.
- **Decisions first, ADRs second.** An ADR, when a project publishes them, is the public projection of an architecture DEC; the DEC records `adr:`, the ADR records the DEC id. Where ADRs live is project config.
- An agent decision that turns out wrong is superseded like any other; nothing is deleted.

## Index and review

`devloop.py decision index` (coordinator only) rewrites `INDEX.md`: waiting on the owner, acting on a recommendation, due for review (`review_by` passed), superseded chains, problems, all decisions, by area. The daily summary ([reporting](reporting.md)) lists the soft decisions taken that day so the owner can overturn them in one line.
