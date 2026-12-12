---
name: engineering-supervisor
description: Cross-project engineering supervisor ("吾日三省吾身") that prevents drift, runaway worker churn, abandoned worktrees, stuck approved PRs, and fake completion — without turning into busywork or bureaucracy. Anchors every project to a single machine-readable `00-NORTH-STAR.md`, pairs a zero-token Orca `--precheck` watchdog (exit 1 when healthy = 0 LLM tokens; exit 0 only on red-line anomalies) with a <=10-line daily retrospective and a 3-piece real-completion auditor. Works both on an automated schedule AND when invoked manually on demand for instant drift analysis. Use when the user says "run engineering-supervisor", "/engineering-supervisor", "吾日三省", "吾日三省吾身", "check project drift", "supervise", "retrospective", "audit worktrees", "stuck PRs", "north star", "anti-drift", "anti-slacking", or when setting up low-noise cross-project supervision and Orca `--precheck` automations.
---

# Engineering Supervisor ("吾日三省吾身")

Keep projects shipping real, installable, North-Star deliverables. Prevent two symmetric failures:

1. **Drift & Churn**: burning dozens of workers on low-ROI side quests, frozen streams, brittle micro-gates, or unmerged branches while P0 deliverables stall.
2. **Slacking & Fake Completion**: declaring work "done" from in-memory mocks, leaking worktrees across hosts, or skipping real entrypoint verification.

**Core rule:** Never imitate "blindly force N workers busy every 30 minutes." Measure **North-Star alignment, deliverable velocity, and zero noise** — not worker count.

---

## North-Star Anchor (`00-NORTH-STAR.md`)

Every monitored project has **one** North-Star Anchor file (`00-NORTH-STAR.md` in its project Drive root, e.g. `projects/<Project>/00-NORTH-STAR.md`, or repo docs root) created from [templates/00-NORTH-STAR.md](templates/00-NORTH-STAR.md).

Required YAML frontmatter:

```yaml
---
type: north-star
id: NS-my-project
project: "My Project"
bot: "My Project Dev"
repo: "owner/repo"
main_branch: "main"
updated_at: "2026-12-12"
p0_items: [65, 326, 361]
frozen_streams:
  - "overdefense-micro-tweaks"
thresholds:
  approved_unmerged_hours: 24
  max_dispatches_per_item: 8
  max_review_rounds: 3
  max_abandoned_worktrees: 5
  zero_deliverable_hours: 48
  max_sidequest_worker_ratio: 0.4
---
```

Optional frontmatter fields: `local_repo_path`, `environments` (paired Orca hosts such as `["local", "ufo", "MBP"]`), `composition_root_guards` (frozen monolith diff checks), and extra threshold overrides (`stalled_worker_hours`, `stalled_in_progress_hours`, `max_needs_you_pileup`, `max_needs_you_age_hours`, `min_live_workers_for_ratio`).

---

## When Invoked Manually (Instant On-Demand Analysis)

When the user invokes this skill directly (e.g. `"run engineering-supervisor"`, `"/engineering-supervisor"`, `"吾日三省"`, `"check project drift"`, `"supervise"`, `"retrospective"`):

1. **Locate `00-NORTH-STAR.md`**:
   - Check explicit path(s) given by the user first.
   - Otherwise look in the current project root (`./00-NORTH-STAR.md`, `./docs/00-NORTH-STAR.md`) and the user's configured project docs / Google Drive folder (e.g. `projects/<Project>/00-NORTH-STAR.md`).
   - If no `00-NORTH-STAR.md` exists for the target project, report that clearly and offer to scaffold one from [templates/00-NORTH-STAR.md](templates/00-NORTH-STAR.md) — do not invent thresholds silently.
2. **Run one command for a complete live audit**:
   ```bash
   # Single project — structured Markdown report (exits 0 on completed analysis)
   python3 <skill>/scripts/precheck.py --analyze "/path/to/00-NORTH-STAR.md"

   # Multiple projects or a projects directory
   python3 <skill>/scripts/precheck.py --report --scan-dir "/path/to/projects"

   # Machine-readable JSON output
   python3 <skill>/scripts/precheck.py --analyze "/path/to/00-NORTH-STAR.md" --json
   ```
   `--analyze` and `--report` are aliases. Both run read-only `orca`, `gh`, and (when configured) `git` queries, gracefully mark unreachable or missing sources as `UNKNOWN` instead of crashing or false-alarming, and compare live state against `00-NORTH-STAR.md`.
3. **Deliver a concise, evidence-backed reflection**:
   - **Verdict**: `HEALTHY` or `RED-LINE (<count> triggers)` + data source status (`OK` vs `UNKNOWN`).
   - **Triggered Red Lines**: exact item/PR/worktree numbers and measured values vs threshold.
   - **P0 Alignment vs Drift**: active P0 workers vs side-quest / frozen-stream workers, recent merged PRs.
   - **Top 3 Concrete Actions**: what to **merge**, **cut/freeze**, or **unblock** right now — without editing business code or creating worktrees.

---

## Two-Layer Automated Architecture

### Layer 1: Zero-Token Scripted Watchdog (`orca automations create --precheck`)

Run via the cross-project coordinator (`bot:KK`) every 1–2 hours. The LLM only wakes when a deterministic red line trips.

```bash
orca automations create \
  --name "Cross-project engineering supervisor watchdog" \
  --bot "KK" \
  --trigger "0 */2 * * *" \
  --precheck "python3 /path/to/skills/agent-engineering/engineering-supervisor/scripts/precheck.py --precheck --scan-dir '/path/to/projects' --out /tmp/engineering-supervisor-anomalies.json" \
  --precheck-timeout 45 \
  --prompt "Read /tmp/engineering-supervisor-anomalies.json. For each project with triggered red-line anomalies, send one crisp quantitative advisory alert to its Project Bot citing exact item/PR/worktree IDs and the 00-NORTH-STAR.md threshold violated. Do NOT edit code, create worktrees, or send Needs you unless a hard stop is hit."
```

#### Orca `--precheck` Exit-Code Contract

| Mode | Condition | Exit Code | Orca Behavior |
|---|---|---:|---|
| `--precheck` (default) | All monitored projects healthy (0 triggers) | **`1`** | `skipped_precheck` — **0 LLM tokens** |
| `--precheck` (default) | One or more red-line anomalies triggered | **`0`** | Prints JSON anomaly report & wakes `bot:KK` |
| `--precheck` or `--analyze` | Invalid CLI args, missing/malformed anchor | **`2`** | Structured JSON error on stderr (Orca skips LLM) |
| `--analyze` / `--report` | Analysis completed (healthy or anomalous) | **`0`** | Prints Markdown (default) or JSON report |

#### The 6 Red-Line Triggers

1. **`approved_unmerged_pr`** (`approved_unmerged_hours`, default `24h`): open non-draft PR already approved (via GitHub `reviewDecision == APPROVED`, unblocked `APPROVED` review, or Orca linked PR status) sitting unmerged past threshold.
2. **`runaway_item_churn`** (`max_dispatches_per_item`, default `8`; `max_review_rounds`, default `3`): single open item accumulating excessive worker dispatches or review rounds — stop and reset scope/boundaries.
3. **`abandoned_worktrees`** (`max_abandoned_worktrees`, default `5`): non-main, non-archived worktrees belonging to already-`done`/`canceled` items or already-`merged` PRs (checked across local + configured/discovered paired Orca hosts when reachable).
4. **`zero_deliverable_or_sidequest_drift`** (`zero_deliverable_hours`, default `48h`; `max_sidequest_worker_ratio`, default `0.4`):
   - No merged PR or completed P0 item within `zero_deliverable_hours` while workers are actively churning;
   - Live side-quest workers exceeding `max_sidequest_worker_ratio` (once at least `min_live_workers_for_ratio`, default `2`, workers are live);
   - **`frozen_stream_violation`**: any live worker matching a `frozen_streams` entry triggers immediately.
5. **`stalled_or_quota_workers`** (`stalled_worker_hours`, default `6h`; `stalled_in_progress_hours`, default `24h`; `max_needs_you_pileup`, default `5`; `max_needs_you_age_hours`, default `72h`): workers in `stalled`/`quota_blocked`/`rate_limited`/`error`, long-stuck `working` sessions, stale `in_progress` items with 0 live workers, or unacknowledged `needs_you` pileups.
6. **`composition_root_bloat`** (optional, only when `local_repo_path` + `composition_root_guards` are configured): warns if new action handlers / registrations are added to a frozen monolith instead of declarative modules.

**Graceful Degradation (`UNKNOWN`):** If `orca`, `gh`, `git`, or a paired host is unreachable, times out, or rejects a flag, `precheck.py` records that source as `UNKNOWN` with diagnostics, skips dependent threshold checks rather than false-alarming, and never crashes.

---

### Layer 2: Low-Frequency Daily Retro (<=10 Lines) + 3-Piece Real-Completion Auditor

#### Daily 22:00 Retro (Per Project Bot)

Schedule one lightweight daily reflection per Project Bot (`Kunkun Dev`, `Xross Dev`):

```bash
orca automations create \
  --name "Daily 10-line North-Star retro" \
  --bot "<Project Bot>" \
  --trigger daily --time 22:00 \
  --prompt "Run precheck.py --analyze on this project's 00-NORTH-STAR.md, then write a daily retro of AT MOST 10 lines covering ONLY: (a) today's real installable/runnable progress vs P0 North Star; (b) low-ROI drift or side-quests cut, frozen, or merged; (c) one rule, script, or CI check to harden permanently. Zero filler."
```

Strict output cap (**<=10 lines**):
```markdown
## <Project> 每日三省 (YYYY-MM-DD)
- P0 真实交付: <merged PR / installable build / real-device pass, or "None — blocked by X">
- 收敛/止损: <side-quests cut, frozen streams respected, worktrees removed, approved PRs merged>
- 永久固化: <one concrete script, CI check, or threshold update>
```

#### 3-Piece Real-Completion Auditor (Anti-Slacking Gate)

Before a Project Bot marks a feature/fix `done` (or audits a worker's completion claim), verify all three pieces where applicable:

| # | Gate | Required Evidence | What Does NOT Count |
|---|---|---|---|
| 1 | **Real cross-boundary run proof** | Real process / Host / App / VM logs across the actual IPC, network, or OS boundary | In-memory mocks or unit tests alone |
| 2 | **Artifact & environment hygiene** | `otool -L` / `ldd` linkage, RSS/footprint check (for native/packaging changes), isolated state does not touch prod config mtime, real UI screenshots for UI work, clean `orca worktree rm` | Dirty/leftover worktrees, untested bundle artifacts, or mutated host defaults |
| 3 | **Real entrypoint negative test** | Unauthorized, revoked, or malformed request rejected at the real external boundary (`401`/`403`/`denied`) | Testing an internal helper function while bypassing the real entrypoint |

---

## Strict Anti-Bureaucracy Rules

The supervisor is **read-only & advisory**. Violation of these rules is itself a supervisor bug:

1. **NEVER edit business code** or push commits to monitored repositories.
2. **NEVER create worktrees** or spawn implementation workers on a Project Bot's behalf.
3. **NEVER invent new security micro-gates** or extra review ceremonies beyond `00-NORTH-STAR.md`.
4. **NEVER send `Needs you` to the owner** unless a true hard stop is hit: security/permissions/trust-model change, breaking wire protocol, licensing, money/spending, data egress, push/publish/release, destructive migration, or overturning an owner decision.
5. **Audit your own noise rate**: if an alert causes unhelpful churn or gets dismissed repeatedly without action, tighten the threshold or refine the check in `00-NORTH-STAR.md` — do not repeat noisy alerts.

---

## CLI Quick Reference

```bash
# Zero-token Orca precheck (exit 1 = healthy, exit 0 = anomaly, exit 2 = error)
python3 scripts/precheck.py --precheck /path/to/00-NORTH-STAR.md

# Scan a directory of projects (finds */00-NORTH-STAR.md)
python3 scripts/precheck.py --precheck --scan-dir /path/to/projects --out /tmp/anomalies.json

# Manual on-demand Markdown analysis (exit 0 = report produced)
python3 scripts/precheck.py --analyze /path/to/00-NORTH-STAR.md

# Manual on-demand JSON report (alias: --report)
python3 scripts/precheck.py --report /path/to/00-NORTH-STAR.md --json

# Offline / fixture dry-run (zero external CLI calls)
python3 scripts/precheck.py --analyze /path/to/00-NORTH-STAR.md --fixture /path/to/snapshot.json
```
