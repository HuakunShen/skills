# Feature event format

A feature's state is never edited in place. Each change is one new JSON file in `50-Features/<F-id>/events/`, named `<YYYYMMDDTHHMMSSffffffZ>-<host>-<rand>.json`, written once and never modified. `devloop.py feature status <F-id>` replays the files in name order and rewrites `feature.json`, a cache that only the coordinator writes. Because no two writers ever touch the same file, synced folders and git merges do not produce conflicting copies.

Write events with `devloop.py feature event`, not by hand. Every event carries `type`, `at` (UTC, ISO 8601) and `by` (host).

| type | Fields | Effect |
|---|---|---|
| created | id, title, kind (feature / bug / patch), source, area, reqs | Stage becomes `intake`. Written by `feature new`. |
| stage | stage (v2 id or alias) | Current stage. Leaving `intake` requires a complete `00-brief.md`. |
| slice | slice, status (planned / ready / running / merged / dropped), blocked_by | Updates one slice. Ready and unblocked slices are listed as `ready_slices`. |
| blocked / unblocked | blocked_by | Feature-level blockers (rare; prefer slice-level). |
| decision | decision (DEC ids) | Links decisions. |
| metric | numeric fields such as tokens, minutes | Summed into `metrics`. |
| note | note | Kept (last five). |
| paused / resumed / abandoned / done | note | Lifecycle. Abandoning also means: cancel subtasks, clean worktrees, mark delegated DECs `revoked` by new DEC files. |

Example:

```json
{
  "type": "slice",
  "slice": "s2",
  "status": "ready",
  "blocked_by": ["DEC-20261206-pairing-timeout-3f9a"],
  "at": "2026-12-06T12:00:03.000000+00:00",
  "by": "laptop"
}
```

If `feature.json` on disk has a higher `seq` than the events visible on this machine, the store has not finished syncing; `feature status` refuses to overwrite it.
