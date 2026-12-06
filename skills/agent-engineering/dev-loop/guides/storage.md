# Storage: one store, many machines, no conflicting copies

The skill works with logical **areas**; where they physically live is configuration. The same rules keep a plain repo folder, a git repository, a synced drive (Google Drive, Dropbox, OneDrive, iCloud, Syncthing, a NAS mount) or a script-backed bucket consistent when several agents and machines write at once.

## Areas

| Area | Default folder | Holds |
|---|---|---|
| `requirements` | `10-Requirements` | REQ, US, CR, PRD overview, trace |
| `decisions` | `20-Decisions` | DEC, ADR, index |
| `architecture` | `30-Architecture` | How the system is now |
| `research` | `40-Research` | Shared research and external packs |
| `features` | `50-Features` | One folder per feature |
| `reports` | `60-Reports` | Cross-feature reports |
| `inbox` | `80-Inbox` | Unsorted drops |
| `archive` | `90-Archive` | Moved, never deleted |

`docs-layout.md` explains the structure; `devloop.py init-docs` creates it.

## The store: one local path plus two hooks

```json
"store": {
  "root": "docs",
  "paths_by_host": {"<host>": "<absolute path on that machine>"},
  "host_aliases": {"<hostname -s>": "<host>"},
  "areas": {"research": "<override, relative to root or absolute>"},
  "sync": {"pull": null, "push": null, "by": "script"},
  "canary_max_age_minutes": 15
}
```

- `root`: relative paths resolve against the project root. Default `docs`.
- `paths_by_host`: the same synced folder mounts at different paths on different machines. The host is `DEV_LOOP_HOST` if set, else `hostname` up to the first dot, lower-cased, then mapped through `host_aliases`. Write Windows paths with forward slashes.
- `sync.pull` / `sync.push`: argv lists, never shell strings. `devloop.py store pull|push` runs them in the store root. Examples:

| Store | pull | push | by |
|---|---|---|---|
| Repo `docs/` (default) or a synced drive | null | null | script |
| Separate docs git repo | `["git","pull","--ff-only"]` | `["git","commit","-am","docs: sync"]`, then the owner pushes | script |
| Bucket | `["aws","s3","sync","s3://<bucket>/<prefix>","."]` | `["aws","s3","sync",".","s3://<bucket>/<prefix>"]` | script |
| Notion, Google Docs, other connector | - | - | agent: scripts report `sync_required`; the agent syncs with its connector and reports the result |

Scripts read and write only the local working copy. A failed sync is reported, never assumed. Configuration holds locations, never credentials.

## Document header

Every document the pipeline reads starts with front matter (a small YAML subset: `key: value`, `key: [a, b]`, block lists, `# comments`):

```yaml
---
type: requirement | story | change-request | decision | adr | research | brief | design | plan | devlog | report | architecture
id: DEC-20261206-pairing-timeout-3f9a
status: draft | reviewed | final | accepted | proposed | proposed-default | superseded | revoked | archived
feature: F-20261206-lan-pairing-91be
area: [pairing, security]
reqs: [REQ-PAIR-001]
decisions: [DEC-20261128-qr-pairing-4c1d]
supersedes: []
source: owner | external-chat | local-ai | reference-repo
source_url: https://...        # the chat session, page or issue it came from
status_source: ai              # only when a model guessed the status (migration)
---
```

A document without `type` is invisible to `baseline`, `req trace` and the decision index.

## IDs

`<PREFIX>-<YYYYMMDD>-<slug>-<4 hex>`: `F-` features, `DEC-` decisions, `CR-` change requests. No sequence numbers: two machines taking "max + 1" in the same minute collide, and a sync merge has no point where the collision can be fixed. The slug keeps it readable; the random tail keeps it unique. REQ and US numbers are sequential per domain because only the coordinator creates them.

## Single writer, atomic writes

| File | Writer |
|---|---|
| A feature's `events/*.json`: `slice`, `note`, `metric`, `blocked` events | Any executor, for its own slice; each event a new file, written once |
| A feature's `stage`, `paused`, `resumed`, `abandoned`, `done` events | The feature's `writer` (from `00-brief.md` `writer:` or `feature new --writer`), or the store `coordinator` when `writer` is unset |
| `feature.json`, `baseline.md` | That feature's `writer` only (falling back to store `coordinator` if unset; override with `--force`). Two machines can write different features simultaneously |
| `INDEX.md`, `TRACEABILITY.md`, `PRD.md` table of contents, `00-START-HERE.md`, `SYNC-CANARY.json` | The store-level `coordinator` only. With `coordinator: "<host>"` in the config, the script refuses on other hosts (override with `--force` when the coordinator moved) |
| `DEC-*.md` with `status: proposed` or `proposed-default`, `CR-*.md` with `status: proposed` | Any executor may create one (exclusive create) |
| Accepting a DEC or CR (filling in the owner's answer, `status: accepted`), briefs | The coordinator; accepted ones are never edited again |
| A slice's devlog | That slice's worker, in its own file |
| REQ/US files, PRD prose, architecture pages | The coordinator |

This is the one writer rule; every other page follows it. Event order comes from file names, which start with a UTC timestamp, so it depends on machine clocks: keep clocks synced (NTP), and remember that only the coordinator writes stage events, so the order that matters has one clock.

Every script write goes to a temporary file in the same folder, then a rename. `feature status` refuses to overwrite a `feature.json` whose `seq` is higher than the number of events visible on this machine: the other machine's events have not arrived yet.

## Conflict copies

`devloop.py store check` lists files whose names show a sync conflict (` (1).md`, `conflicted copy`, `.sync-conflict-`, `(Conflict`), and leftover temporary files. Resolve them before trusting the folder: compare, keep both facts as separate files where possible, delete the copy. The patrol runs `store check` once a day.

## SYNC-CANARY

For synced stores, the coordinator runs `devloop.py store check --write-canary` on each patrol; it writes `SYNC-CANARY.json` (`host`, `time`) at the store root. Any other machine runs `store check` before relying on the store: a canary older than `canary_max_age_minutes` means this machine is behind. Do not treat the store as authority there until it catches up; report it instead.

## Default zero-dependency path: four rules

When the store is the repo's own `docs/` and git is the sync:

1. **Text in git, binaries outside.** Screenshots, recordings, HTML reports, external packs and other large or private files go to the untracked `artifacts/` (or `references/`) folders; docs hold Markdown with relative links to them.
2. **Docs are written on the integration branch by the coordinator.** Workers on slice branches write their devlog to `artifacts/<slice>/devlog.md` (or in their own file under `devlog/` when the slice branch merges cleanly); the coordinator copies or merges it. One fact per file keeps merges trivial.
3. **No scheduler means synchronous progress.** The session advances to the next hard stop; `feature status` prints the next step; "continue" resumes.
4. **One tracker file.** `TASKS.md` replaces the v1 intake log and work register for new projects: one line per request or feature, slices indented. Projects already using `INTAKE.md` and `WORK-REGISTER.md` keep them.

## Private material

Personal paths, chat session URLs and private references stay in the docs store when it is private, or in an untracked folder when the docs store is a public repo. A public repo gets pointers, not the private content.
