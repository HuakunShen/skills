---
type: plan
id: {{id}}-plan
status: draft
feature: {{id}}
reqs: []
---

# Plan: {{title}}

Every ready slice with acceptance criteria starts in parallel, up to device and quota limits. A slice blocked by a decision waits; the others do not.

| Slice | Write set (exact paths) | Depends on | Blocked by (DEC) | Executor / model | Machine | Acceptance command | REQ / US | Status |
|---|---|---|---|---|---|---|---|---|
| s1 | | - | - | | | | | planned |

Slice status: planned -> ready -> running -> merged | dropped. Record changes with `devloop.py feature event <id> --type slice --slice s1 --status ready`.

## Integration check

One command run on the integrated branch after the slices merge.

## Device verification

What is verified on a real device right after the feature is complete, and what needs the owner present (schedule only those).
