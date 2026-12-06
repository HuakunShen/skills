# Host adapters

The generic guides describe contracts: Tracker, Executor, Scheduler, Asker, Publisher, Reviewer ([trackers](../trackers.md)). The pages here are examples for specific tools. Read one only when your environment has that tool; ignore the rest.

| Page | Use when |
|---|---|
| [orca](orca.md) | Running inside the Orca IDE: items, orchestration, automations, remote hosts |
| [worker-runtime](worker-runtime.md) | Deciding between Orca's native runtime and a standalone terminal runtime |
| [hc-runtime](hc-runtime.md) | Standalone harness with `hc` (herdr-core) for named background workers |
| [codex](codex.md) | Workers or reviewers run with the Codex CLI |
| [agy](agy.md) | Workers run with Antigravity |

Rules that hold for every host: workers are listable and waited on with a blocking wait (never backgrounded in a shell, never sleep-polled); never start a second worker runtime inside a host that already manages workers; count only your own project's workers; kill only what you started.
