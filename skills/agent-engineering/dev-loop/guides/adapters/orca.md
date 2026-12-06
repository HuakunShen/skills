# Orca adapter

> Host adapter example. Read this only when running inside Orca; the generic contracts are in [trackers](../trackers.md). The matching profile is `examples/profiles/orca-drive.json`.

Load the version-matched Orca guides before issuing commands (`orca skills get orca-cli`, `orca skills get orchestration`); flags change between versions.

| Contract | Orca mechanism |
|---|---|
| Tracker | One Orca item per feature; its description links the feature folder. Slices are orchestration tasks created with `--parent` / `--deps`. A hard stop is a decision gate (`orchestration gate-create`) that blocks only the dependent tasks. |
| Executor | `orca orchestration worker-start` for supervised slices; `--environment local` or `--on <server>` after `orca host list --json` for heavy builds. `worker-start --item` cannot be combined with `--on`: link remote workers to the item afterwards. Use `orca worktree create` only when write sets conflict. Never start `hc` inside Orca ([worker runtime](worker-runtime.md)). |
| Waiting | `orca terminal create ... --json` plus `orca terminal wait --for exit` or `--for tui-idle`; orchestration wakeups. No sleep loops. |
| Listing (patrol) | `orca orchestration worker-list`, `orca agent list --json`, `orca worktree ps`, `orca terminal list --json`. |
| Memory before builds | `orca diagnostics memory --json`, together with the OS checks in [throughput](../throughput.md). |
| Scheduler | One Orca automation per project running `devloop.py preflight` and `store check --write-canary`; wake the model only when a gate can move. |
| Asker | The item's needs-you list: multiple choice with a recommendation; keep working on the recommendation. |
| Publisher | Report in the feature folder, plus a shared page link if the owner wants one. |
