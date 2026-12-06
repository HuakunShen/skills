# macOS Multi-Worktree TCC Permission Provisioning

## Problem
Different worktrees produce builds with different paths, bundle versions, or ad-hoc signatures, triggering repeated macOS TCC prompts.

## Workflow
1. Build from the target worktree and inspect actual execution identity:
   - `codesign -dv --verbose=4 <app-or-bin>`
   - `codesign -dr - <app-or-bin>`
   - `codesign -d --entitlements :- <app-or-bin>`
2. Identify the actual helper/daemon/plugin-host process that calls TCC-gated APIs.
3. Prefer a stable development Bundle ID + signing identity.
4. Inside an isolated **Permissive (SIP-off) Guest** only, pre-seed allowlisted services (`Accessibility`, `Input Monitoring`, `Screen Recording`, `Microphone`) using pinned `tcc-grant` (after source review), restart the target process, and run real API probes (never trust exit code alone).
5. Verify two independent worktree builds pass the same probes without manual clicks.
6. Test permission-denied/revoked flows separately in a **Clean (SIP-on)** clone.
