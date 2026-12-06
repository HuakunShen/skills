# Worker runtime: Orca vs hc (herdr-core)

> Host adapter example. Read this only if your environment has this tool; the generic contract is in [trackers](../trackers.md).

Choose the worker and background-process runtime from the environment you are running in. Never mix runtimes.

## 1. Detect the runtime environment first

You are **inside Orca** when any of these hold:

- Orca session environment variables are present: `ORCA_CLI_COMMAND`, `ORCA_AGENT_SESSION_ID`, `ORCA_TERMINAL_HANDLE`, `ORCA_STRUCTURED_SESSION`, or `ORCA_APP_VERSION`.
- The project workspace is managed by Orca and `orca status --json` (or `orca worktree current --json`) succeeds.

Resolve the executable per the `orca-cli` skill: use `ORCA_CLI_COMMAND` when set, else `orca-dev` when `ORCA_DEV_REPO_ROOT` is set, `orca-ide` on Linux outside Orca terminals, otherwise `orca`.

You are **outside Orca** only when running inside a standalone harness (plain terminal / standalone Claude Code, Codex, or OpenCode session) with no Orca runtime managing the workspace.

## 2. Inside Orca: use Orca native mechanisms (forbid `hc`)

**Hard rule:** When running inside Orca, **do NOT start new `hc` (`herdr-core`) workers, terminals, or servers** (`hc run`, `hc send`, `hc ls`, etc.). Orca natively tracks worktrees, agent chats/terminals, transcripts, supervision, and remote hosts; spawning `hc` inside Orca hides workers from Orca's UI, lifecycle, and memory accounting.

Load the version-matched Orca guides before issuing Orca orchestration or CLI commands:

```sh
orca skills get orca-cli
orca skills get orchestration
```

Pick the Orca primitive that matches the job:

| Need | Orca native command | Notes |
|---|---|---|
| One-way handoff in an isolated worktree (only when write sets conflict or offloading builds) | `orca worktree create --name <name> --no-parent --agent <agent> --prompt "<brief>" --json` | Prefer `orca agent launch` / shared project worktrees for related or low-coupling tasks to avoid one-worktree-per-task churn; place new worktrees on external/data volumes per host disk policy. |
| Supervised parallel workers, task DAGs, ask/reply, or remote host offloading | `orca orchestration worker-start` (`run-create`, `task-create`, `worker-list`, `worker-read`, `send`, `worker-stop`, `worker-release`) | Use `--environment local` for this machine, or `--on <server>` after `orca host list --json` to offload heavy work (e.g. to an idle large-RAM host). |
| Background shell / build / test command + blocking wait | `orca terminal create --worktree active --title "<label>" --command "<cmd>" --json` + `orca terminal wait --terminal <handle> --for exit --timeout-ms <ms> --json` | Use `orca terminal list` / `read` / `send` / `close`; pass `--for tui-idle` for TUI prompts. |
| Memory snapshot of Orca + managed terminals | `orca diagnostics memory --json` | Combine with OS memory/swap checks before concurrent heavy builds ([throughput](../throughput.md)). |

Rules inside Orca:

- Never write `until` / `sleep` polling loops; use `orca orchestration` wakeup/events or `orca terminal wait --for exit|tui-idle`.
- In `reflect` ([reflect](../reflect.md)), inspect live lanes via `orca orchestration worker-list`, `orca agent list --json`, `orca worktree ps`, and `orca terminal list --json` rather than `hc`.
- Never run `hc` to "double-wrap" a command or agent inside an Orca terminal.
- Avoid spawning one worktree per small task: batch related or low-coupling work onto a shared project branch/worktree and verify together to keep build caches warm; reserve fresh isolated worktrees for truly conflicting parallel write sets or remote host builds (`--on <server>`).

## 3. Outside Orca: use `hc` (`herdr-core`)

Only in standalone harnesses **without** Orca, use `hc` for persistent named background workers and blocking `hc wait` instead of `nohup ... &` or `sleep` loops. See [hc runtime](hc-runtime.md) for the exact `hc` workflow, `--label` isolation, and cleanup rules.
