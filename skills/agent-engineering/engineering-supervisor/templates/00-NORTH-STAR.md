---
type: north-star
id: NS-<project-slug>
project: "<Project Name>"
bot: "<Orca Project Bot Name>"
repo: "<owner>/<repo>"
main_branch: "main"
updated_at: "YYYY-MM-DD"
p0_items: []
frozen_streams:
  - "<frozen-stream-or-item-slug>"
thresholds:
  approved_unmerged_hours: 24
  max_dispatches_per_item: 8
  max_review_rounds: 3
  max_abandoned_worktrees: 5
  zero_deliverable_hours: 48
  max_sidequest_worker_ratio: 0.4
# Optional fine-tuning & local repo guards (uncomment when needed):
#   stalled_worker_hours: 6
#   stalled_in_progress_hours: 24
#   max_needs_you_pileup: 5
#   max_needs_you_age_hours: 72
#   min_live_workers_for_ratio: 2
# local_repo_path: "/abs/path/to/local/repo"
# environments:
#   - "local"
#   - "ufo"
# composition_root_guards:
#   - path: "src/app/composition_root.ts"
#     base_ref: "origin/main"
#     pattern: "(registerAction|addHandler|ipcMain\\.handle)"
#     max_added_matches: 0
---

# <Project Name> — North Star & Anti-Drift Anchor (北极星参照物)

> Single source of truth for the Project Bot, cross-project supervisor (`engineering-supervisor` / `bot:KK`), and manual reflections (`吾日三省`). Every dispatch, review, and daily retro checks against this file. When live work drifts from P0 or hits a red line below, stop and converge before dispatching more workers.

---

## 1. Product Direction & Core Moat (80/20 Principle)

1. **Product positioning**: <One sentence describing what this product is and what makes it distinctly better.>
2. **Core moat (only invest in high-value, user-visible invariants)**:
   - <Invariant 1>
   - <Invariant 2>
   - <Invariant 3>

---

## 2. Current Phase P0 Mainline & Scope Fence

### P0 Mainline (All primary compute serves these deliverables)
1. **`Item <N>` / `PR #<M>` — <Deliverable Title>**: <What real installable/runnable outcome ships to the user.>
2. **`Item <N>` — <Deliverable Title>**: <What unlocks downstream verification or release.>

### Frozen / Deferred Streams (Do NOT burn mainline compute here)
- **Frozen `<stream-or-item>`**: <Minimal path kept; what micro-tweaks or over-engineering are explicitly frozen.>
- **Review gate scope**: Reserve heavy/security reviews for trust boundaries, auth/sandbox, wire protocol changes, and release packaging. Routine UI/copy/bug fixes do not run multi-round security gates.

---

## 3. Historical Drift Lessons (Anti-Regression Iron Laws)

| Observed Drift | Root Cause | Iron Law |
|---|---|---|
| Approved branch sat unmerged for days | Attention pulled into long-tail fixes without staleness alerts | **Approved non-draft PR > `approved_unmerged_hours` triggers red alert** |
| Single item churned dozens of workers / PRs | Treating worker busyness as progress; brittle snapshots/ratchets | **Exceeding `max_dispatches_per_item` or `max_review_rounds` forces scope reset** |
| Abandoned worktrees accumulated across hosts | No cleanup loop on PR merge or item completion | **Remove worktree in the same turn as PR merge / item close** |
| Side-quest or frozen work outnumbered P0 | Missing North-Star filter during dispatch | **Paused items move to `Planned`; side-quest workers stay below `max_sidequest_worker_ratio`** |

---

## 4. 3-Piece Real-Completion Standard (Anti-Slacking Gate)

Before marking a non-trivial deliverable `done`, attach evidence for all applicable pieces:

1. **Real cross-boundary run proof**: Real processes, hosts, VM, or installed app logs across the actual boundary (never declare done from in-memory mocks alone).
2. **Artifact & environment hygiene**: Linkage/footprint check (`otool -L` / `ldd`, RSS where relevant), clean isolated state that never mutates production config/mtime, real UI screenshots for UI changes, and clean worktree removal.
3. **Real entrypoint negative test**: At least one unauthorized, revoked, or invalid request rejected at the real external entrypoint (e.g. `401`/`403`/`denied`), not only an internal helper test.
