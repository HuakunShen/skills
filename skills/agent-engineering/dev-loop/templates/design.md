---
type: design
id: {{id}}-design
status: draft            # draft -> reviewed -> final
feature: {{id}}
area: []
reqs: []
decisions: []
supersedes: []
source: local-ai         # owner | external-chat | local-ai | reference-repo
source_url:
reviewed_by: []
---

# Design: {{title}}

## Goal and non-goals

## Requirements served

REQ and US ids, and any requirement change this design needs (write a CR file for it).

## Mechanism

## Data and wire shapes

## Failure modes

## Limits, with numbers

## Conflicts and supersessions

Answer every ID in `baseline.md` under "Must answer", one row each. Disposition is `keep`, `extend`, or `supersede`. A supersede names the new decision (DEC id; use `DEC-PENDING-<slug>` in P4 and backfill in P6) or requirement change (CR id) that replaces it. `devloop.py baseline check <feature>` fails if a row is missing, has no disposition, or supersedes without a new DEC/CR.

| ID | Disposition | Reason |
|---|---|---|
| | | |

## Decisions this design makes

| Question | Stop (hard / soft / delegated) | Recommendation | DEC id |
|---|---|---|---|

## Slices

See `plan.md`. List the slice names and the order constraints here.

## Test plan

Tests first; negative controls for safeguards; what needs a real device.

## Where this design is weakest
