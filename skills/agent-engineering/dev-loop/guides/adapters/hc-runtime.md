# Visible background workers with hc (herdr-core, non-Orca only)

> Host adapter example. Read this only if your environment has this tool; the generic contract is in [trackers](../trackers.md).

> **Environment boundary (hard rule):** Use `hc` **only** in standalone harnesses outside Orca. If running **inside Orca** (`ORCA_CLI_COMMAND`, `ORCA_AGENT_SESSION_ID`, `ORCA_TERMINAL_HANDLE`, `ORCA_STRUCTURED_SESSION`, or an Orca-managed workspace), **do NOT start new `hc` workers or `hc run` sessions** — use Orca native mechanisms (`orca worktree create`, `orca orchestration`, `orca terminal`) per [worker runtime](worker-runtime.md).

Use this when running outside Orca, the user's config names `hc` as the worker runtime, or workers started with `opencode`, `codex` or `claude` in the background cannot be listed. `hc` keeps each worker in a persistent terminal the user can list, read, attach to and stop. It is not herdr (the pane multiplexer); `hc --skill` prints its own manual. Checked against hc 0.1.17; run `hc --help` if a flag below is missing.

## Why this exists

A harness only lists background jobs it launched itself. A worker started with `nohup ... &`, or one whose wait is a `until ...; sleep` loop, shows nothing and burns the orchestrator's turn polling. With hc, the worker is a named terminal and the wait is one blocking command.

## Start

```sh
hc run --bg --name lane-a --label lane=lane-a --label task=<task-id> --cwd <worktree> opencode
```

- One terminal per lane, a unique `--name` (`a-z 0-9 - _`, up to 32). Run agents **interactively**, never in a one-shot print mode, so they stay readable and steerable.
- Always `--label task=<task id>` when the lane has one, so any task tool that observes hc can link runs to tasks.
- Put the first task in the launch when using a template (`hc run reviewer "<task>"`). For a plain agent, `hc wait lane-a` until it is idle, then `hc send lane-a "<brief>"`; a send to a booting agent can be dropped. If a launch reports `first_message.sent` false, read the screen before resending.
- Codex must be started with `--no-daemon`, or its commands run outside hc.
- Set the closing report path in the brief; the worker can also send a short message back with `hc send $HC_TERMINAL_ID "<result>"` when it was started from an hc terminal.

## Wait without polling

| Goal | Command |
|---|---|
| Block until a program exits or an agent finishes its turn | `hc wait lane-a --timeout 86400` |
| Block until a server prints a marker | `hc wait web --output ready` |
| Send a task and block for that turn | `hc send --wait lane-a "<task>"` |
| Next news from any helper (needs an hc parent) | `hc wait --children any` |

Facts checked on this machine:

- `hc wait` returns when the target ends or changes status. The result is JSON (`ended`, `exit_code`, `reason`, `status`).
- `--timeout` defaults to 180 s. On expiry it returns `reason: "timeout"` and the worker keeps running; it is a check-in, not a failure. `--timeout 0` returns immediately and is **not** "wait forever"; use a large number.
- A harness foreground shell call usually ends at about 10 minutes. Run the wait as the harness's **background** job, one per worker, so each worker has a visible entry and the orchestrator is notified when it ends:

```sh
# run_in_background: true
hc wait lane-a --timeout 86400; hc get lane-a
```

- **Always give the background `hc wait` a Bash `description`**, e.g. `lane-a · <what it builds> (<model>)`. The harness task list shows the description, and shows the raw command (`hc wait lane-a --timeout 86400 | head -c 60`) when it is missing, so five lanes look identical and the owner cannot tell what is running. Name the lane, the task and the model. To rename an unnamed wait: stop that wait task (not the lane) and start it again with a description.

- `--children` needs the caller to be an hc terminal. A harness shell is not, and terminals it starts have `parent: null`. Wait on names there, or run the orchestrator itself under `hc run`.
- A coding-agent TUI does not exit after a turn. `wait` ends on idle, done, blocked or error, not on process exit.

## Shared terminals: count only your own

`hc ls` lists every session on the machine (other projects, other orchestrators). Counting it unfiltered gives a wrong idle/busy picture, and killing by guess can stop someone else's worker.

- Start every lane with `--label project=<project>` (plus `task=` and `lane=`). Count and list only `hc ls --label project=<project>`; keep a tiny script for it (for example `scripts/my-lanes.sh`).
- Never `hc kill`, `hc rm` or `hc interrupt` a terminal you did not start. Another session's busy lanes say nothing about your queue.
- Never use `nohup`, `setsid` or a bare `&` for a worker, and never write an `until`/`sleep` wait loop: the harness cannot list them, so the user sees one task where there are five. A read-only one-shot such as `codex exec` may run as a normal harness background job because the harness lists it.

## When to start another lane

Follow the concurrency rule in [throughput](../throughput.md) section 1 (owner decisions 2026-12-06 and 2026-12-10): every ready slice with acceptance criteria runs, all in parallel up to device, memory and quota limits, with no fixed cap on workers; with nothing ready, advance planning or review; never invent filler work. Whenever a wait returns: verify and integrate that result first, then start every slice that now meets the bar (acceptance criteria, disjoint write set, memory headroom for any build, review capacity, quota above the reserve). "Blocked" is still judged per task (owner decision, lab, device, host), never per project, so one blocked area does not stop independent ready work. Keep the ready queue as one file (rows blocked on nothing) and pop from it; do not write a new queue file to refill slots.

## See and manage

```sh
hc ls                     # live workers (add --all for finished)
hc get lane-a             # state, status, cwd, labels, exit code
hc read lane-a --lines 80 # screen plus history
hc attach lane-a          # take over; Ctrl+\ detaches
hc events --label lane=lane-a   # follow changes, one JSON line each
hc interrupt lane-a       # stop the current turn, keep the process
hc kill lane-a; hc rm lane-a    # when the result is accepted
```

- `blocked` means a permission dialog or question needs a person. Read the screen and ask the user; `hc send` refuses unless `--force`, and `--force` is not a way around a permission decision.
- Kill and remove only terminals you started. `hc ls` includes the user's other work.
- Never run `hc server stop` or restart the core unless asked; it affects every terminal.
- `hc rm` deletes the record. Capture the exit code and the report before removing.

## What hc does not do

- It does not tell which tools an agent called or which files it changed. Use the agent CLI's own session log and `git diff`.
- It keeps no history after `rm`. Durable records stay in the register, the intake log and the decision log.
- It has no task concept. Task state stays in the configured Tracker: a worker's exit code or idle status is not a task result. Only a verified outcome moves a task.
- It does not choose models or concurrency. Keep using `model-routing` and the user's limits.

## Orchestrator routine

1. Start each independent lane with a name, `task=` label and brief ([roles and briefs](../roles-and-briefs.md)).
2. For each lane, start one background `hc wait` job. Do not write `until` loops.
3. State the board to the user from `hc ls`: lane, worker, status, last change.
4. On a wait result: read the report and the diff, run the scripted check, decide, then update records. A `blocked` or `error` lane goes to the user or a retry per the brief; do not mark the task done or failed from hc state alone.
5. After acceptance: `hc kill` and `hc rm` the lane's terminal.
6. In reflect ([reflect](../reflect.md)), `hc ls` and `hc events` replace guessing which agents are still running; flag a `working` lane with no change for over an hour.
