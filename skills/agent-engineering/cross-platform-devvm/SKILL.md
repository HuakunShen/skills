---
name: cross-platform-devvm
description: Unattended cross-platform VM and native test-desktop orchestration for macOS (Tart primary, Lume IPSW fallback + TCC permission provisioning), Linux (Cua + QEMU/KVM), and Windows (Cua/QEMU Server 2022 + native Windows 11 cua-driver). Covers zero-human-intervention coding/testing/debugging, `xs shell`/`xs ssh` in VMs, and Xross CrossFlow / border-drag VM simulation vs real-desktop acceptance.
---

# Cross-Platform DevVM (`devvm`)

Use this skill whenever building, deploying, debugging, or verifying **Xross**, **Kunkun**, or desktop apps across macOS, Linux, and Windows **without human intervention**.

## Core Rules (Unattended First)

1. **Prefer VMs over the owner's live desktop.** Run automated builds, tests, GUI probes, and TCC/permission checks inside disposable VMs (**Tart** on Mac mini / MBP; **Cua QEMU/KVM** on UFO) or isolated `rog16-native` (`Session 1` `cua-driver`) rather than interrupting the owner's desktop or asking for manual clicks.
2. **Design code to be agent-testable.** Every feature must expose non-interactive verification hooks: CLI probes, `--instance` / `--state-dir` isolation, synthetic fixtures, deterministic JSON/exit-code output, and structured logs. Never require manual UI setup to reach a testable state.
3. **CLI/SSH/Virtio-exec first; GUI driver only for GUI state.** Use `tart exec` (macOS), `cua sb exec` (Linux/Windows QEMU), `xs shell` / `xs exec` (Xross peers), or SSH/PowerShell whenever a shell probe can verify the behavior; capture screenshots (`screencapture -x` / `cua sb screenshot`) as evidence for visual/GUI checks.
4. **Real artifacts, real probes.** Never mark a check `PASS` without an actual run, exit code, and saved screenshot/log evidence.
5. **Never weaken Host security.** Host SIP, Gatekeeper, FileVault, UAC, firewall, and real user TCC stay intact. Any SIP-off or `TCC.db` pre-seeding happens **only inside disposable Guest VMs** (`tart-tahoe-clean` already has SIP disabled).
6. **One VM at a time on 16 GiB Macs.** Mac mini has 16 GiB RAM: run Tart VMs sequentially (`--cpu 4 --memory 6144`) and always `tart stop` / `tart delete` ephemeral clones immediately after a run.
7. **Strict failure classification.** Classify every non-pass into `ENVIRONMENT`, `BUILD`, `APP`, `PERMISSION`, `DRIVER`, `NETWORK`, `RESOURCE`, or `LICENSE`.

## Platform Matrix (Verified 2026-12-06)

| Platform | Primary Runtime | Status & Key Notes |
|---|---|---|
| **macOS (Mac mini & MBP)** | **Tart (`2.42.0`)** | Primary unattended macOS runtime. Base `tart-tahoe-clean` (`macOS 26.6.2 / 25G83`, `SIP disabled`, `admin` passwordless `sudo`). APFS clone `~0.04s`, boot to `tart exec` `~28–34s`. Use `--net-bridged=en0` on Mac mini if host `bridge100` NAT lacks DHCP. |
| **macOS (IPSW fallback)** | **Lume (`0.9.0`)** | `lume create --unattended tahoe` fails 120s IP health check on cold IPSW first boot; use only for manual VNC Setup Assistant baselines. |
| **Linux (UFO)** | **Cua (`0.31.16`) + QEMU `8.2.2` KVM** | Requires `passt` + `kernel.apparmor_restrict_unprivileged_userns=0` and `seabios/*` + `efi-virtio.rom` symlinks in `~/.cua/qemu/usr/share/qemu/`. Supports `exec`, `screenshot -o`, `checkpoint` (`~9.5s`), `fork` (`~0.6s`). Runs X11 (`DISPLAY=:1`). |
| **Windows VM (UFO)** | **Cua + QEMU `8.2.2` KVM** | Default `cua sb create windows` boots Windows Server 2022 (`10.0.20348.587`) for smoke/CLI/service tests. Formal Win11 VM on UFO needs a licensed Win11 ISO (`--iso`). |
| **Windows 11 Native** | **`rog16-native` (`cua-driver 0.73.0`)** | Formal Windows 11 desktop acceptance (`Session 1` autostart `cua-driver serve`). Do not disturb active `cargo`/`xross`/`kunkun` builds. |

## Unified `devvm` CLI

`scripts/devvm.py` (symlinked to `~/.local/bin/devvm`) wraps Tart, Lume, Cua/QEMU, and native SSH/PowerShell targets:

- `devvm inventory [--host all|macmini|macbook|ufo|windows]`
- `devvm doctor --target <target>`
- `devvm acquire --project <name> --run-id <id> --target <target> [--worktree <path>] [--commit <sha>]`
- `devvm deploy --lease <lease-id> --artifact <path> [--manifest <path>]`
- `devvm exec --lease <lease-id> -- <command...>`
- `devvm ui --lease <lease-id>`
- `devvm screenshot --lease <lease-id> --output <path.png>`
- `devvm test --lease <lease-id> --suite <suite>`
- `devvm collect --lease <lease-id> --output <dir>`
- `devvm release --lease <lease-id>`
- `devvm reset --target <target> --confirm-owned-run <run-id>`

## References

- [tart.md](guides/tart.md) — **Primary macOS VM workflow**: `tart-tahoe-clean`, `tart exec`, `--net-bridged=en0`, `TCC.db` automation, cleanup
- [lume.md](guides/lume.md) — Lume macOS Guest lifecycle, IPSW storage, and `--unattended` caveat
- [cua.md](guides/cua.md) — Cua CLI + QEMU/KVM on UFO (`pasta`/userns, `seabios`/`efi-virtio.rom` symlinks, checkpoints/forks)
- [xross-crossflow.md](guides/xross-crossflow.md) — **Xross & Kunkun automation**: `xs shell` (skipping SSH) vs `xs ssh` in VMs, and **CrossFlow / border-drag** VM simulation vs real-desktop boundaries
- [permissions.md](guides/permissions.md) — Multi-worktree TCC identity, `codesign` inspection, `TCC.db` pre-seeding in disposable Guests
- [windows.md](guides/windows.md) — Windows 11 native (`rog16-native`) vs QEMU Windows Server 2022 / Win11 VM
- [linux.md](guides/linux.md) — Linux X11 vs Wayland (`libei`), PipeWire/DBus, KVM verification
