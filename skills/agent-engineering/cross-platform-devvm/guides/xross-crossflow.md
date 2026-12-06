# Xross & Kunkun Unattended Testing (`xs shell`, `CrossFlow`, Border Drag)

## 1. Controlling a VM's Shell with `xs` (SSH vs Cross Shell)

- **Host-level automation** does **not** need `xrossd` inside the VM: use `tart exec` (macOS) or `cua sb exec` (UFO Linux/Windows).
- **Testing Xross's own shell/peer channel** inside a VM supports both modes:
  1. **Cross Shell skipping SSH (`xs shell <DEVICE_ID>` / `xs exec <DEVICE_ID>`)**:
     - Requires **no open port 22 and no `sshd`**.
     - Prerequisites inside the VM: `xrossd` running (use isolated `--instance` or `--state-dir`), paired/trusted (`xs join` / `xs fleet`), `xs shell-policy` allowing peer shell access, and reachable networking (`--net-bridged=en0` on Mac mini Tart; `pasta` on UFO QEMU).
     - Always run `xs leave` before deleting an ephemeral VM so test nodes do not pollute the owner's device list.
  2. **SSH over Xross (`xs ssh <DEVICE_ID>` / `xs ssh-proxy`)**:
     - Forwards traffic through Xross to `127.0.0.1:22` inside the VM; requires **both** paired `xrossd` **and** local `sshd` running inside the VM.

## 2. Testing `CrossFlow` and Cross-Border Drag in VMs

### What CAN run 100% unattended in VM ↔ VM (Mac Tart ↔ UFO Linux/Windows)
- **Topology & border geometry**: screen arrangement registration, edge adjacency, active-screen state transitions.
- **Control-plane & synthetic input**:
  - Mac Tart Guest: pre-seed `kTCCServiceAccessibility`, `kTCCServicePostEvent`, `kTCCServiceScreenCapture` in Guest `TCC.db` (`SIP disabled`), then inject edge-hit cursor moves and verify remote input delivery.
  - UFO Linux QEMU (`DISPLAY=:1`): inject synthetic X11 pointer/drag events and capture `cua sb screenshot`.
  - UFO Windows QEMU: inject desktop-session pointer/drag events and capture `cua sb screenshot`.
- **Cross-border file drag data plane**: simulate selecting a fixture file in source VM → dragging to the configured screen border → triggering Xross transfer → verifying the file arrives on the target VM disk + screenshot evidence.

### What CANNOT be 100% replaced by headless VMs (Final Real-Desktop Gate)
1. **Linux Wayland (`libei` / Mutter RemoteDesktop Portal)**: UFO `cua` Linux VMs run X11 (`DISPLAY=:1`), which does not prove GNOME Wayland `libei` / Portal consent behavior.
2. **macOS physical multi-monitor & WindowServer cursor warp**: headless Tart framebuffers (`1024x768`) differ from physical multi-display hotplug and hardware cursor lock/hide edge cases.
3. **OS-native file manager D&D**: Finder (`NSDraggingSession`) and Windows Explorer (`CF_HDROP` / OLE `IDropTarget`) seamless border handoff still require a final real-desktop pass (`rog16-native` + idle Mac mini / UFO physical desktop) whenever touching native D&D layers.

## 3. Two-Tier Workflow
1. **Every code change / regression**: run unattended in **VM ↔ VM** (`Tart` + `Cua QEMU`).
2. **Only when touching Wayland `libei`, WindowServer pointer warp, or Finder/Explorer native D&D**: run a bounded final check on `rog16-native` + real Mac/UFO desktop.
