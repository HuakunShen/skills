# Linux Desktop Testing (X11 vs Wayland)

- Do not use `container` runtime to claim desktop OS, GUI, or permission verification; always use `--kind vm --runtime qemu`.
- Test X11 and Wayland in separate sessions/VMs; X11 results never prove Wayland compatibility (portal/RemoteDesktop consent and compositor behavior differ).
- Verify actual distro, glibc, PipeWire/PulseAudio, DBus session, and window manager before running Kunkun/Xross GUI probes.
