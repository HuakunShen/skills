# Throughput: finish verified work, not keep agents busy

The goal is the most **verified** user-visible work per week, per quota and per owner minute. Busy agents, commit counts and lane counts are not the goal.

## 1. The concurrency rule

Owner decision 2026-12-06, replacing both the 2026-11-16 "concurrency is a ceiling" wording and the later "never leave anything idle, run as much in parallel as possible" instruction, which contradicted each other:

> **Every slice that is ready and has acceptance criteria starts now, all of them in parallel, limited only by devices and quota. When nothing is ready, advance planning, decisions or review instead. Never invent a task to fill capacity.**

So: no idle capacity while ready work exists, and no filler work when it does not. Device and quota limits remain ceilings; there is no minimum number of running slices.

Owner decision 2026-12-10: there is no fixed cap on concurrent workers. Run as many ready slices as devices, memory and quota allow (fifteen to twenty at once is acceptable). The waste to avoid is idle polling, filler tasks and cold restarts that reread the same code, not the number of workers.

History: a lane-count floor once made the orchestrator invent low-value tasks, rebuild the ready queue again and again (30 queue files in five days in one project), and a Stop hook pushed for more lanes after the real queue was empty. The opposite reading ("concurrency is a ceiling") then left ready work waiting. The rule above keeps what each got right.

A slice is ready when all of these hold:

- written acceptance criteria, and no hard-stop decision it is `blocked_by` (soft decisions never block; work continues on the recommendation);
- a write set that does not overlap a running lane;
- sufficient memory headroom on the target machine if it builds (never hardcode "only 1 build per machine" — evaluate dynamically from total RAM, available memory/swap, and estimated build peak; serialize only on a shared writable build directory or when RAM headroom is tight; see section 1a);
- review capacity for its result, and quota left after the reserve (section 6).

Start all of them. When none qualifies, do the next useful planning step (baseline, design, decisions for the next feature) or a pending review, and say so in one line. Never create a task to fill a slot, and never start a read-only audit only to refill a queue: rebuild the queue at most once per day, by updating one file, not by writing a new one. `devloop.py feature status` lists `ready_slices` per feature.

### 1a. Dynamic memory-based build concurrency (no fixed 1-build cap)

Do not hardcode "only 1 heavy build per machine". Different machines have different memory budgets, and available RAM fluctuates with active editors, agents, simulators, and parallel builds.

1. **Check the target machine's RAM, available memory, and Swap first:**
   - Hosts span multiple memory tiers (**16 GB / 24 GB / 48 GB / 64 GB+**). Never apply a 16 GB ceiling to a 48 GB or 64 GB machine, and never assume a 16 GB machine can absorb multiple link steps without checking.
   - Inspect live headroom before launching a build:
     - **macOS:** `sysctl -n hw.memsize`, `memory_pressure`, `vm_stat`, `sysctl vm.swapusage` (plus the host's own memory diagnostics, if it has any; see [adapters](adapters/README.md)).
     - **Linux:** `free -h` or `/proc/meminfo` (`MemTotal`, `MemAvailable`, `SwapTotal` / `SwapFree`).
2. **Estimate peak memory of the target build:**
   - **Heavy Rust workspace / `ld` or `lld` linking:** typically **~4–10 GB** peak (higher with full debuginfo, LTO, or uncapped `CARGO_BUILD_JOBS`).
   - **Swift / Xcode / SwiftPM build:** typically **~2–4 GB** peak (higher with large module graphs or many parallel driver jobs).
   - **JS/TS/Python lint/typecheck/tests:** usually **<1–2 GB**, though large monorepo `tsc`/bundler runs still count on 16 GB hosts.
3. **Decide whether to run concurrently, serialize, or offload:**
   - **Ample headroom & batching:** Batch related or low-coupling tasks inside a shared project worktree with one combined build/test pass to preserve caches and avoid one-worktree-per-task churn. When truly disjoint parallel lanes exist and free/reclaimable RAM (minus OS reserve and already-running builds/agents) comfortably covers peak build memory with low swap pressure, **run builds concurrently** in isolated worktrees/build directories.
   - **Tight headroom or rising swap:** On smaller machines (e.g. 16 GB / 24 GB) or under active memory pressure, **serialize** heavy builds on that host (or bound per-build jobs such as `CARGO_BUILD_JOBS`), **or offload** the build lane to an idle large-memory machine through the configured Executor's remote placement ([adapters](adapters/README.md) has examples).
   - **Shared writable build directory:** Regardless of RAM, avoid concurrent writes into the exact same Cargo `target/` or Swift `.build` / `DerivedData` directory (isolate per-build target dirs on external/data storage when running in parallel, or serialize builds sharing one writable build dir).

### 1b. Release focus & Parking Lot (do not dilute capacity)

When a project enters a stabilization or release sprint with an explicit priority scope (for example, hardening the foundation or shipping a release candidate):

- Only ready slices **inside the active release scope** qualify for parallel dispatch.
- Record out-of-scope, dormant, or lower-priority items in a single parking-lot file (e.g., `02-deferred-parking-lot.md`) with their current status and restart conditions.
- Parked items **never** auto-steal concurrency slots or get resumed by patrols — even if their slices are technically ready — until the active milestone ships or the owner explicitly unparks them.

## 2. Close before you open

When a lane finishes, the order is: verify, integrate, record. Starting the next lane comes after that. Near an integration point or a milestone, start fewer new lanes and spend the capacity on verification, installed-app checks and closing gates. Work that is written but not verified is a liability, not progress.

## 3. Keep the orchestrator thin

- At session start and after a compaction read one digest of at most about 5 KB (areas, honest status, next step, running lanes, owner decisions). Read a full status, backlog or focus file only for the task you are about to touch, and only the section you need.
- The orchestrator reads diffs, test summaries and result files. It does not read source broadly, run long suites itself, or keep worker logs in its context.
- Keep the digest short: one line per open area. Open areas are not capped; when the digest outgrows about 5 KB, park the least active areas in the queue file.

## 4. One worker per role per item, resumed

- Each item keeps one worker per role: design, implementation, review. Rework, a missed case, and a re-review after fixes go to that same worker with `send` (or resume by session id), not to a fresh worker. A new worker is for a changed model, a changed machine, or a stuck worker, and the item says why.
- Fresh workers are also for an independent review whose independence matters (complex design, security, trust boundaries), for unrelated work, and for a worker past its context budget (it writes a hand-off file first). A reviewer that checked a change keeps the same session for re-review after fixes ([session reuse](../../model-routing/guides/session-reuse.md)).
- Plan, implementation and review may use different models: hand off through files (plan, review report, decision entry), never by switching the model of a running session, which throws away its cache.
- Flat orchestration: the coordinator dispatches each role worker directly. An expensive worker does not spawn cheaper subagents as its own team, because they stay on that machine and quota pool and their results inflate the parent's context. A cheap subagent for one bounded lookup inside a worker is fine.
- Stage handoff instead of compaction: coordinators cannot compact a worker from outside. When a task closes and the next one is unrelated, or the worker's context has grown large, the worker writes a stage summary (changed files, commits, checks run, open items) and the next task starts with a fresh worker that reads that summary.

## 5. Briefs and results

A brief carries: task id, base commit, write set, files and symbols to read first, acceptance checks with exact commands, what is out of scope, and when to stop. A result returns at most about 10 lines:

- commit or "uncommitted", changed files;
- the commit the tests ran on, each command with its exit code and counts;
- findings and blockers;
- what was not verified;
- path to the full log (never the log itself).

## 6. Stop loops early, keep a reserve

- Same error fingerprint twice with no new evidence: stop, write down the current hypothesis, and change it or escalate (stronger model, the owner, a different approach). Do not re-run the same command hoping for a different result.
- Review rounds follow the project's tiering; if a review keeps finding new low-severity items, the gate needs an exit rule, not a more expensive reviewer.
- Keep about 20% of each subscription's quota for independent reviews, hard debugging and release gates. Look at each provider's own remaining quota; do not compare percentages across providers.

## 7. Batch the expensive checks

- Per patch: typecheck plus focused tests of the touched area, early.
- Per batch of 3 to 5 related tasks: one integration run at a fixed commit (callers, contracts, failure paths), owned by one integration owner.
- Per merge or release: the full suite once on frozen sources. Never rerun a full suite per lane. Security, permission, protocol and data-loss negative tests are never deferred to the batch.
- Cache build helpers by a source fingerprint instead of skipping them unconditionally; a skip flag that hides a stale helper is a false green.

## 8. Status has five levels

Record each feature as implemented, unit-verified, integration-verified, device or installed-app verified, release-ready. "Done" in a report names the level. Source-only work stays source-only until a higher level is shown. Verify on a real device right after a feature works; schedule only the checks that need the owner present, and let the feature merge before those with the level stated.

## 9. Measure without a long experiment

No week-long A/B is required. For each verified task record: model and effort, token delta for that task (session delta, not session totals), review and fix rounds, wall-clock minutes, and the status level reached. Review the numbers when choosing routes (`model-routing`); change a rule when two or three comparable tasks point the same way.
