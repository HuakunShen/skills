# Cua CLI + QEMU/KVM (Linux & Windows VMs on UFO)

## Prerequisites on Ubuntu 24.04 (UFO)
1. `/dev/kvm` R/W accessible to the worker user.
2. `passt` installed + `kernel.apparmor_restrict_unprivileged_userns=0` (or AppArmor profile granting `userns` to `/usr/bin/pasta`).
3. User-local QEMU wrapper (`~/.cua/bin/qemu-system-x86_64`) passes `-L ~/.cua/qemu/usr/share/qemu`; ensure `seabios/*` (`bios-256k.bin`, `vgabios-*.bin`) and `efi-virtio.rom` are symlinked into `~/.cua/qemu/usr/share/qemu/`:
   ```bash
   for f in ~/.cua/qemu/usr/share/seabios/*; do ln -sf "../seabios/$(basename "$f")" ~/.cua/qemu/usr/share/qemu/; done
   ln -sf ~/.cua/qemu/usr/lib/ipxe/qemu/efi-virtio.rom ~/.cua/qemu/usr/share/qemu/efi-virtio.rom
   ```

## Verified Lifecycle Commands
```bash
# Linux VM (Ubuntu X11 DISPLAY=:1)
cua sb create linux --kind vm --runtime qemu --name ai-dev-linux-smoke --cpu 4 --memory 4GB --wait desktop
cua sb cp /home/hk/.local/bin/xs ai-dev-linux-smoke:/tmp/xs
cua sb exec ai-dev-linux-smoke "chmod +x /tmp/xs && /tmp/xs --version"
cua sb screenshot ai-dev-linux-smoke -o /tmp/ufo-linux-vm.png

# Checkpoint (~9.5s) & CoW Fork (~0.59s)
cua sb checkpoint ai-dev-linux-smoke linux-clean-cp
cua sb fork linux-clean-cp ai-dev-linux-fork
cua sb exec ai-dev-linux-fork "uname -a; cat /etc/machine-id"
cua sb rm -f ai-dev-linux-fork
cua sb rm -f ai-dev-linux-smoke

# Windows Server 2022 VM smoke
cua sb create windows --kind vm --runtime qemu --name ai-dev-win-smoke --cpu 4 --memory 6GB --wait desktop
cua sb exec ai-dev-win-smoke "ver"
cua sb screenshot ai-dev-win-smoke -o /tmp/ufo-win-vm.png
cua sb rm -f ai-dev-win-smoke
```

## Checkpoints & Forks Rules
- Remove test secrets and active peer keys before `cua sb checkpoint`.
- After `cua sb fork`, regenerate Xross node identity, hostname, and SSH host keys so peers never collide.
