# Migrating existing docs into the v2 layout

Old projects have research, plans, decisions and ADRs scattered over the repo and drives, mostly without headers. Move them in batches, each with a manifest, so nothing is lost and nothing becomes false authority. Stage id: `migrate`.

## Preconditions

Before moving anything into a synced store:

1. The single-writer rules and atomic writes are in place ([storage](storage.md)).
2. `store check` is clean on the coordinator and on every machine that will read the store.
3. The coordinator writes `SYNC-CANARY.json` regularly.

## Batches

Order by how much the baseline needs them:

1. Decisions and ADRs (every one; they drive conflict detection).
2. Requirements and accepted designs.
3. Plans.
4. Research: index only at first; move later, or never.

**Do not move active folders**: anything a feature in flight still writes to stays until that feature closes.

## Manifest

Each batch writes `90-Archive/migration/<YYYYMMDD>-<batch>/manifest.jsonl` before any move, one line per file:

```json
{"source": "docs/adr/0231-token-revocation.md", "target": "20-Decisions/ADR-0231-token-revocation.md", "type": "adr", "id": "ADR-0231", "area": ["security"], "status": "accepted", "status_source": "ai", "evidence": "header says Accepted 2026-03-02", "action": "move"}
```

- `action`: `move`, `copy`, `index-only`, `archive`, `skip`.
- `status_source: ai` on every status a model inferred. The baseline treats AI-judged statuses as reference, never must-answer, until a person or an accepted decision confirms them.
- `evidence`: why that status (header text, superseding document, date).
- The owner spot-checks the manifest (a sample of each type plus every `final`/`accepted` guess in a protected area) before the batch runs. A batch is a soft stop unless it deletes anything.

Cheap models can draft manifests: give them only titles, headers and the first lines of each file. A stronger model reviews the protected-area rows.

## Executing a batch

1. Copy each file to its target and add or complete its header (`type`, `id`, `status`, `area`, `status_source`, `source`, plus `migrated_from: <source path>`).
2. Rows marked `index-only` go to `legacy-index.jsonl` at the store root (`path`, `id`, `type`, `area`, `status`, `status_source`, `summary`); the baseline reads it as a second source.
3. Fix relative links inside moved files; leave a pointer file or an index at the old location so references from code comments do not break (ADR numbers stay stable).
4. **Do not delete a source until the target is readable on every machine that uses the store** (check with `store check` on each; the canary shows they are current). Then delete in the repo with a local commit; never push without the owner.
5. Run `decision index`, `req trace`, `start-here`.
6. Write the batch's result into the manifest folder: counts per action, failures, what is left.

## After migration

Old IDs keep working: DEC files record `migrated_from` and the old number; the decision index lists both. Renumbering is not needed.
